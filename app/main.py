"""FastAPI application for Ma'alob Kuxtal: Privacy-preserving biometric age-gated RAG for sexual health."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.config import (
    AGE_BRACKETS,
    BASE_DIR,
    CREATOR_ACCESS_CODE,
    INSTITUTIONAL_CODES,
    LOCAL_SUPPORT_RESOURCES,
    SESSION_SECRET,
)
from app.db import db_session, init_db, rows_to_dicts, utc_now_iso
from app.evaluation import list_eval_runs, run_golden_evaluation, score_response_leaf
from app.rag_engine import (
    compute_doc_status,
    detect_contradictions_for_document,
    ingest_pdf_document,
    refresh_document_statuses,
)
from app.safety_pipeline import answer_user_query
from app.seed_data import build_contradiction_demo_pdf, seed_initial_knowledge_base
from app.translations import UI_STRINGS

STATIC_DIR = BASE_DIR / "static"


# ---------------- Pydantic Request Models ----------------
class AgeVerifyRequest(BaseModel):
    method: str = Field(..., pattern="^(on_device_biometric|webauthn_passkey|institutional_code)$")
    estimated_bracket: str | None = None
    confidence: float = 0.9
    institutional_code: str | None = None
    webauthn_verified: bool = False


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1200)
    language: str = "es-MX"
    identity_profile: str | None = None


class PdfUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1)
    content_base64: str = Field(..., min_length=10)
    title: str = Field(..., min_length=2)
    source_name: str = Field(..., min_length=2)
    pub_date: str
    expiry_date: str
    trust_level: str = "alta_clinica"
    topic: str = "general"
    audience: str = "general"
    min_age: int = Field(..., ge=0, le=21)
    language: str = "es-MX"
    auto_eval: bool = True


class RenewDocRequest(BaseModel):
    new_expiry_date: str


class ResolveContradictionRequest(BaseModel):
    resolution_note: str = Field(..., min_length=2, max_length=500)


class FeedbackRequest(BaseModel):
    language: str = "es-MX"
    bracket_id: str = "under_13"
    topic: str = "general"
    helpful: bool
    inclusive: bool
    comment: str = ""


class CreatorVerifyRequest(BaseModel):
    access_code: str


def create_app(db_path: Path | None = None, pdf_dir: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="Ma'alob Kuxtal — Salud Sexual Inclusiva con RAG y Biometría Local",
        version="1.0.0",
    )

    init_db(db_path)
    seed_initial_knowledge_base(db_path=db_path, pdf_dir=pdf_dir)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # ---------------- Auth Helpers ----------------
    def _issue_age_token(bracket_id: str, method: str, assurance: str) -> tuple[str, dict[str, Any]]:
        bracket = AGE_BRACKETS.get(bracket_id, AGE_BRACKETS["under_13"])
        now = datetime.now(timezone.utc)
        exp = now + timedelta(hours=2)
        payload = {
            "sub": "ephemeral-zk-age",
            "bracket_id": bracket["id"],
            "max_age": bracket["max_age"],
            "method": method,
            "assurance": assurance,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        token = jwt.encode(payload, SESSION_SECRET, algorithm="HS256")
        return token, bracket

    def _decode_age_token(authorization: str | None) -> dict[str, Any]:
        if not authorization or not authorization.startswith("Bearer "):
            return {"bracket_id": "under_13", "max_age": 12, "method": "default_safe_minor"}
        raw = authorization.split(" ", 1)[1].strip()
        try:
            decoded = jwt.decode(raw, SESSION_SECRET, algorithms=["HS256"])
            if decoded.get("bracket_id") not in AGE_BRACKETS:
                return {"bracket_id": "under_13", "max_age": 12, "method": "fallback"}
            return decoded
        except jwt.PyJWTError:
            return {"bracket_id": "under_13", "max_age": 12, "method": "expired_fallback"}

    async def require_creator(x_creator_code: str | None = Header(default=None)) -> str:
        if x_creator_code != CREATOR_ACCESS_CODE:
            raise HTTPException(
                status_code=401,
                detail="Código de curadora inválido. Usa el panel de acceso de creadora.",
            )
        return x_creator_code

    # ---------------- Public Routes ----------------
    @app.get("/")
    async def serve_index() -> FileResponse:
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Frontend no encontrado")
        return FileResponse(str(index_file))

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "app": "Ma'alob Kuxtal"}

    @app.get("/api/config")
    async def get_config() -> dict[str, Any]:
        return {
            "age_brackets": AGE_BRACKETS,
            "ui_strings": UI_STRINGS,
            "local_support_resources": LOCAL_SUPPORT_RESOURCES,
            "institutional_code_hints": [
                {"code": k, "label": v["label"]} for k, v in INSTITUTIONAL_CODES.items()
            ],
        }

    @app.post("/api/auth/verify-age")
    async def verify_age(req: AgeVerifyRequest) -> dict[str, Any]:
        """
        Zero-knowledge age assurance:
        Receives ONLY an age-bracket assertion computed on-device (no photos, no templates, no DOB).
        """
        if req.method == "institutional_code":
            code = (req.institutional_code or "").strip().upper()
            entry = INSTITUTIONAL_CODES.get(code)
            if not entry:
                raise HTTPException(status_code=400, detail="Código institucional o de tutor no válido.")
            token, bracket = _issue_age_token(entry["bracket"], "institutional_code", "guardian_verified")
            return {
                "age_token": token,
                "bracket": bracket,
                "assurance": "guardian_verified",
                "conservative_downgrade": False,
                "privacy_note": "Solo se almacenó el rango de edad en memoria efímera; cero datos personales.",
            }

        if req.method == "webauthn_passkey":
            if not req.webauthn_verified:
                raise HTTPException(status_code=400, detail="Verificación WebAuthn incompleta.")
            target = req.estimated_bracket if req.estimated_bracket in AGE_BRACKETS else "13_15"
            token, bracket = _issue_age_token(target, "webauthn_passkey", "hardware_biometric")
            return {
                "age_token": token,
                "bracket": bracket,
                "assurance": "hardware_biometric",
                "conservative_downgrade": False,
                "privacy_note": "Llave biométrica vinculada al chip seguro del dispositivo (FIDO2/WebAuthn).",
            }

        # on_device_biometric: apply SOTA conservative ambiguity downgrade if confidence < 0.72
        target = req.estimated_bracket if req.estimated_bracket in AGE_BRACKETS else "under_13"
        downgraded = False
        if req.confidence < 0.72:
            downgrade_map = {
                "18_plus": "16_17",
                "16_17": "13_15",
                "13_15": "10_12",
                "10_12": "under_13",
            }
            if target in downgrade_map:
                target = downgrade_map[target]
                downgraded = True

        token, bracket = _issue_age_token(target, "on_device_biometric", "ephemeral_edge_ml")
        return {
            "age_token": token,
            "bracket": bracket,
            "assurance": "ephemeral_edge_ml",
            "conservative_downgrade": downgraded,
            "privacy_note": (
                "Rostro procesado únicamente en RAM del navegador y descartado al instante. "
                + (
                    "Por baja confianza cerca del límite de edad, se aplicó protección conservadora de menor."
                    if downgraded
                    else "Estimación confirmada."
                )
            ),
        }

    @app.post("/api/chat")
    async def chat(
        req: ChatRequest,
        authorization: str | None = Header(default=None),
    ) -> dict[str, Any]:
        session_claims = _decode_age_token(authorization)
        bracket_id = session_claims["bracket_id"]
        resp = answer_user_query(
            query=req.query,
            bracket_id=bracket_id,
            language=req.language,
            identity_profile=req.identity_profile,
            log_gaps=True,
            db_path=db_path,
        )
        resp["leaf_score"] = score_response_leaf(
            query=req.query,
            response=resp,
            expect_triage=bool(resp.get("risk", {}).get("is_triage")),
        )
        resp["session_method"] = session_claims.get("method")
        return resp

    @app.post("/api/feedback")
    async def submit_feedback(req: FeedbackRequest) -> dict[str, Any]:
        with db_session(db_path) as conn:
            conn.execute(
                """
                INSERT INTO community_feedback (
                    language, bracket_id, topic, helpful, inclusive, comment, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    req.language,
                    req.bracket_id,
                    req.topic,
                    1 if req.helpful else 0,
                    1 if req.inclusive else 0,
                    req.comment.strip()[:400],
                    utc_now_iso(),
                ),
            )
        return {"status": "recorded"}

    # ---------------- Creator Curation Routes ----------------
    @app.post("/api/creator/verify")
    async def verify_creator(req: CreatorVerifyRequest) -> dict[str, Any]:
        if req.access_code != CREATOR_ACCESS_CODE:
            raise HTTPException(status_code=401, detail="Código de creadora incorrecto.")
        return {"verified": True}

    @app.get("/api/creator/documents")
    async def list_documents(_: str = Depends(require_creator)) -> dict[str, Any]:
        refresh_document_statuses(db_path)
        with db_session(db_path) as conn:
            docs = rows_to_dicts(
                conn.execute(
                    """
                    SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.doc_id = d.id) AS chunk_count
                    FROM documents d
                    ORDER BY d.id DESC
                    """
                ).fetchall()
            )
        return {"documents": docs}

    @app.post("/api/creator/upload-pdf")
    async def upload_pdf(
        req: PdfUploadRequest,
        _: str = Depends(require_creator),
    ) -> dict[str, Any]:
        raw_b64 = req.content_base64.split(",")[-1]
        try:
            pdf_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Base64 inválido: {exc}") from exc

        if not pdf_bytes.startswith(b"%PDF"):
            raise HTTPException(status_code=400, detail="El archivo no tiene encabezado PDF válido (%PDF).")

        try:
            ingest_res = ingest_pdf_document(
                filename=req.filename,
                pdf_bytes=pdf_bytes,
                title=req.title,
                source_name=req.source_name,
                pub_date=req.pub_date,
                expiry_date=req.expiry_date,
                trust_level=req.trust_level,
                topic=req.topic,
                audience=req.audience,
                min_age=req.min_age,
                language=req.language,
                save_dir=pdf_dir,
                db_path=db_path,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        eval_res = None
        if req.auto_eval:
            eval_res = run_golden_evaluation(
                trigger_reason=f"pdf_upload:{req.title[:40]}",
                db_path=db_path,
            )
        return {"ingest": ingest_res, "evaluation": eval_res}

    @app.post("/api/creator/demo-contradiction-pdf")
    async def ingest_demo_contradiction(_: str = Depends(require_creator)) -> dict[str, Any]:
        pdf_bytes = build_contradiction_demo_pdf()
        ingest_res = ingest_pdf_document(
            filename="folleto_desactualizado_demo.pdf",
            pdf_bytes=pdf_bytes,
            title="Folleto Antiguo Demo (Contradicción)",
            source_name="Fuente externa sin validar (Demo)",
            pub_date="2020-01-10",
            expiry_date=(datetime.now(timezone.utc) + timedelta(days=60)).date().isoformat(),
            trust_level="comunitaria",
            topic="anticoncepcion",
            audience="adolescentes",
            min_age=13,
            language="es-MX",
            save_dir=pdf_dir,
            db_path=db_path,
        )
        eval_res = run_golden_evaluation(
            trigger_reason="demo_contradiction_pdf",
            db_path=db_path,
        )
        return {"ingest": ingest_res, "evaluation": eval_res}

    @app.post("/api/creator/documents/{doc_id}/renew")
    async def renew_document(
        doc_id: int,
        req: RenewDocRequest,
        _: str = Depends(require_creator),
    ) -> dict[str, Any]:
        new_status = compute_doc_status(req.new_expiry_date)
        with db_session(db_path) as conn:
            row = conn.execute("SELECT id FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Documento no encontrado.")
            conn.execute(
                """
                UPDATE documents
                SET expiry_date = ?, status = ?, last_reviewed_at = ?
                WHERE id = ?
                """,
                (req.new_expiry_date, new_status, utc_now_iso(), doc_id),
            )
            conn.execute(
                "UPDATE chunks SET expiry_date = ? WHERE doc_id = ?",
                (req.new_expiry_date, doc_id),
            )
        detect_contradictions_for_document(doc_id, db_path=db_path)
        return {"doc_id": doc_id, "status": new_status, "expiry_date": req.new_expiry_date}

    @app.delete("/api/creator/documents/{doc_id}")
    async def delete_document(doc_id: int, _: str = Depends(require_creator)) -> dict[str, Any]:
        with db_session(db_path) as conn:
            row = conn.execute("SELECT file_path FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Documento no encontrado.")
            conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        eval_res = run_golden_evaluation(trigger_reason=f"pdf_deleted:{doc_id}", db_path=db_path)
        return {"deleted": doc_id, "evaluation": eval_res}

    @app.get("/api/creator/contradictions")
    async def get_contradictions(_: str = Depends(require_creator)) -> dict[str, Any]:
        with db_session(db_path) as conn:
            items = rows_to_dicts(
                conn.execute(
                    "SELECT * FROM contradictions ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, id DESC"
                ).fetchall()
            )
        return {"contradictions": items}

    @app.post("/api/creator/contradictions/{cid}/resolve")
    async def resolve_contradiction(
        cid: int,
        req: ResolveContradictionRequest,
        _: str = Depends(require_creator),
    ) -> dict[str, Any]:
        with db_session(db_path) as conn:
            conn.execute(
                "UPDATE contradictions SET status = 'resolved', resolution_note = ? WHERE id = ?",
                (req.resolution_note, cid),
            )
        return {"resolved": cid}

    @app.get("/api/creator/gaps")
    async def get_content_gaps(_: str = Depends(require_creator)) -> dict[str, Any]:
        with db_session(db_path) as conn:
            gaps = rows_to_dicts(
                conn.execute(
                    """
                    SELECT * FROM content_gaps
                    ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, hit_count DESC, id DESC
                    """
                ).fetchall()
            )
        return {"gaps": gaps}

    @app.post("/api/creator/gaps/{gap_id}/resolve")
    async def resolve_gap(gap_id: int, _: str = Depends(require_creator)) -> dict[str, Any]:
        with db_session(db_path) as conn:
            conn.execute("UPDATE content_gaps SET status = 'addressed' WHERE id = ?", (gap_id,))
        return {"addressed": gap_id}

    @app.get("/api/creator/evaluations")
    async def get_evaluations(_: str = Depends(require_creator)) -> dict[str, Any]:
        return {"runs": list_eval_runs(limit=15, db_path=db_path)}

    @app.post("/api/creator/evaluations/run")
    async def trigger_evaluation(_: str = Depends(require_creator)) -> dict[str, Any]:
        res = run_golden_evaluation(trigger_reason="manual_creator", db_path=db_path)
        return {"run": res}

    @app.get("/api/creator/feedback")
    async def get_feedback_summary(_: str = Depends(require_creator)) -> dict[str, Any]:
        with db_session(db_path) as conn:
            items = rows_to_dicts(
                conn.execute("SELECT * FROM community_feedback ORDER BY id DESC LIMIT 50").fetchall()
            )
            agg = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(AVG(helpful) * 100, 0) AS helpful_pct,
                       COALESCE(AVG(inclusive) * 100, 0) AS inclusive_pct
                FROM community_feedback
                """
            ).fetchone()
        return {"summary": dict(agg), "items": items}

    return app


app = create_app()
