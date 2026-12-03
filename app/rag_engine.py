"""Metadata-filtered RAG engine, hybrid retrieval, PDF ingestion, and contradiction detection."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from app.config import PDF_DIR
from app.db import db_session, rows_to_dicts, row_to_dict, utc_now_iso
from app.pdf_service import extract_pdf_pages, sha256_bytes
from app.translations import expand_yucatec_query

EMBED_DIM = 384

STOPWORDS_ES = {
    "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del", "al", "a",
    "en", "y", "o", "u", "que", "qué", "como", "cómo", "para", "por", "con", "sin",
    "es", "son", "fue", "ser", "estar", "está", "están", "se", "su", "sus", "mi",
    "mis", "tu", "tus", "te", "me", "nos", "le", "les", "lo", "si", "sí", "no",
    "pero", "más", "muy", "ya", "cuando", "cuándo", "donde", "dónde", "cual", "cuál",
    "quien", "quién", "hay", "puede", "puedo", "pueden", "sobre", "entre", "hacia",
    "desde", "hasta", "todo", "toda", "todos", "todas", "este", "esta", "esto",
    "ese", "esa", "eso", "ti", "yo", "tú", "él", "ella", "nosotros", "ustedes",
    "tengo", "tiene", "tienen", "hacer", "hago", "forma", "manera",
}


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def tokenize(text: str) -> list[str]:
    norm = strip_accents(text.lower())
    # Preserve apostrophes in Yucatec Maya words (e.g. k'i'ik', ko'olel)
    raw_tokens = re.findall(r"[a-z0-9]+(?:'[a-z0-9]+)*", norm)
    return [t for t in raw_tokens if len(t) >= 2 and t not in STOPWORDS_ES]


def compute_embedding(text: str) -> list[float]:
    """Deterministic 384-d semantic hash embedding combining words, bigrams, and char n-grams."""
    vec = np.zeros(EMBED_DIM, dtype=np.float32)
    tokens = tokenize(text)
    if not tokens:
        return vec.tolist()

    def _add_feature(feat: str, weight: float) -> None:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        h = int.from_bytes(digest, "little")
        idx = h % EMBED_DIM
        sign = 1.0 if ((h >> 9) & 1) == 0 else -1.0
        vec[idx] += sign * weight

    for tok in tokens:
        _add_feature("w:" + tok, 1.5)
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                _add_feature("c3:" + tok[i : i + 3], 0.45)
        if len(tok) >= 5:
            for i in range(len(tok) - 3):
                _add_feature("c4:" + tok[i : i + 4], 0.35)

    for i in range(len(tokens) - 1):
        _add_feature(f"b:{tokens[i]}_{tokens[i+1]}", 1.1)

    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return vec.tolist()


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-8:
        return 0.0
    return float(np.dot(a, b) / denom)


def chunk_page_text(text: str, max_chars: int = 580, overlap_sentences: int = 1) -> list[str]:
    """Split a PDF page into coherent overlapping chunks preserving sentence boundaries."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    # Split into sentences or newline paragraphs
    units = [u.strip() for u in re.split(r"(?<=[.!?])\s+|\n{2,}", cleaned) if u.strip()]
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0

    for unit in units:
        if cur and cur_len + len(unit) + 1 > max_chars:
            chunks.append(" ".join(cur))
            cur = cur[-overlap_sentences:] if overlap_sentences > 0 else []
            cur_len = sum(len(x) + 1 for x in cur)
        cur.append(unit)
        cur_len += len(unit) + 1

    if cur:
        chunks.append(" ".join(cur))

    return chunks


def compute_doc_status(expiry_date_str: str) -> str:
    try:
        exp = date.fromisoformat(expiry_date_str[:10])
    except ValueError:
        return "vigente"
    today = date.today()
    if exp < today:
        return "caducado"
    if exp <= today + timedelta(days=30):
        return "por_caducar"
    return "vigente"


def refresh_document_statuses(db_path: Path | None = None) -> None:
    with db_session(db_path) as conn:
        docs = conn.execute("SELECT id, expiry_date, status FROM documents").fetchall()
        for doc in docs:
            new_status = compute_doc_status(doc["expiry_date"])
            if new_status != doc["status"]:
                conn.execute(
                    "UPDATE documents SET status = ? WHERE id = ?", (new_status, doc["id"])
                )


def _extract_numeric_claims(text: str) -> list[tuple[str, str]]:
    """Extract (unit_group, value_str) pairs such as (hours, '72'), (percent, '98'), (years, '18')."""
    claims: list[tuple[str, str]] = []
    norm = strip_accents(text.lower())
    for m in re.finditer(r"\b(\d{1,3})\s*(horas?|hrs?|dias?|meses?|anos?|%)\b", norm):
        val, unit = m.group(1), m.group(2)
        if unit.startswith("hora") or unit.startswith("hr"):
            claims.append(("tiempo_horas", val))
        elif unit.startswith("dia"):
            claims.append(("tiempo_dias", val))
        elif unit.startswith("mes"):
            claims.append(("tiempo_meses", val))
        elif unit.startswith("ano"):
            claims.append(("edad_anos", val))
        elif unit == "%":
            claims.append(("porcentaje", val))
    return claims


def _has_negation_cue(text: str) -> bool:
    norm = strip_accents(text.lower())
    cues = (
        "no se recomienda",
        "contraindicado",
        "nunca debe",
        "no es seguro",
        "no protege",
        "ineficaz",
        "prohibido",
        "evitar",
        "no usar",
    )
    return any(c in norm for c in cues)


def _has_affirmation_cue(text: str) -> bool:
    norm = strip_accents(text.lower())
    cues = (
        "se recomienda",
        "es seguro",
        "es segura",
        "alta eficacia",
        "protege contra",
        "primera linea",
        "indicado",
        "puede utilizarse",
    )
    return any(c in norm for c in cues)


def detect_contradictions_for_document(doc_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    """Compare a document's chunks against existing active documents for numeric or recommendation conflicts."""
    created: list[dict[str, Any]] = []
    with db_session(db_path) as conn:
        new_chunks = rows_to_dicts(
            conn.execute("SELECT * FROM chunks WHERE doc_id = ?", (doc_id,)).fetchall()
        )
        if not new_chunks:
            return []

        other_chunks = rows_to_dicts(
            conn.execute(
                """
                SELECT c.*, d.status AS doc_status
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE c.doc_id != ?
                """,
                (doc_id,),
            ).fetchall()
        )

        # Clear old contradictions involving this doc before re-evaluating
        conn.execute("DELETE FROM contradictions WHERE doc_a_id = ? OR doc_b_id = ?", (doc_id, doc_id))

        seen_pairs: set[tuple[int, int]] = set()
        for nc in new_chunks:
            n_vec = np.array(json.loads(nc["embedding_json"]), dtype=np.float32)
            n_tokens = set(tokenize(nc["text"]))
            n_nums = _extract_numeric_claims(nc["text"])
            n_neg = _has_negation_cue(nc["text"])
            n_aff = _has_affirmation_cue(nc["text"])

            for oc in other_chunks:
                if nc["topic"] != oc["topic"] and len(n_tokens & set(tokenize(oc["text"]))) < 4:
                    continue

                o_vec = np.array(json.loads(oc["embedding_json"]), dtype=np.float32)
                sim = cosine_sim(n_vec, o_vec)
                if sim < 0.34:
                    continue

                pair_key = (min(nc["doc_id"], oc["doc_id"]), max(nc["doc_id"], oc["doc_id"]))
                if pair_key in seen_pairs:
                    continue

                conflict_type = ""
                summary = ""
                severity = "media"

                # 1. Numeric / timeframe / threshold contradiction
                o_nums = _extract_numeric_claims(oc["text"])
                for u_n, v_n in n_nums:
                    for u_o, v_o in o_nums:
                        if u_n == u_o and v_n != v_o:
                            # Confirm shared anchor entity word
                            shared_anchors = (n_tokens & set(tokenize(oc["text"]))) - {v_n, v_o}
                            if len(shared_anchors) >= 3:
                                conflict_type = "discrepancia_numerica"
                                summary = (
                                    f"Valores distintos para {u_n.replace('_', ' ')} "
                                    f"({v_n} vs {v_o}) en '{nc['doc_title']}' y '{oc['doc_title']}'."
                                )
                                severity = "alta"
                                break
                    if conflict_type:
                        break

                # 2. Polarity contradiction (recommended vs contraindicated on same topic)
                if not conflict_type:
                    o_neg = _has_negation_cue(oc["text"])
                    o_aff = _has_affirmation_cue(oc["text"])
                    if (n_neg and o_aff) or (n_aff and o_neg):
                        if len(n_tokens & set(tokenize(oc["text"]))) >= 4:
                            conflict_type = "recomendacion_opuesta"
                            summary = (
                                f"Posturas potencialmente opuestas entre '{nc['doc_title']}' "
                                f"(pág. {nc['page_number']}) y '{oc['doc_title']}' (pág. {oc['page_number']})."
                            )
                            severity = "alta"

                if conflict_type:
                    seen_pairs.add(pair_key)
                    cur = conn.execute(
                        """
                        INSERT INTO contradictions (
                            doc_a_id, doc_b_id, chunk_a_id, chunk_b_id, topic,
                            conflict_type, summary, excerpt_a, excerpt_b, severity, status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                        """,
                        (
                            nc["doc_id"],
                            oc["doc_id"],
                            nc["id"],
                            oc["id"],
                            nc["topic"],
                            conflict_type,
                            summary,
                            f"[{nc['doc_title']}, pág. {nc['page_number']}] {nc['text'][:240]}",
                            f"[{oc['doc_title']}, pág. {oc['page_number']}] {oc['text'][:240]}",
                            severity,
                            utc_now_iso(),
                        ),
                    )
                    created.append(
                        {
                            "id": cur.lastrowid,
                            "topic": nc["topic"],
                            "conflict_type": conflict_type,
                            "summary": summary,
                            "severity": severity,
                        }
                    )
    return created


def ingest_pdf_document(
    *,
    filename: str,
    pdf_bytes: bytes,
    title: str,
    source_name: str,
    pub_date: str,
    expiry_date: str,
    trust_level: str,
    topic: str,
    audience: str,
    min_age: int,
    language: str = "es-MX",
    save_dir: Path | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Parse a PDF, store its file + metadata, chunk by page, index vectors, and scan contradictions."""
    pages = extract_pdf_pages(pdf_bytes)
    if not pages:
        raise ValueError(
            "No se pudo extraer texto legible del PDF. Verifica que no sea solo una imagen escaneada."
        )

    target_dir = save_dir or PDF_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", filename)
    if not safe_name.lower().endswith(".pdf"):
        safe_name += ".pdf"

    checksum = sha256_bytes(pdf_bytes)
    dest_path = target_dir / f"{checksum[:8]}_{safe_name}"
    dest_path.write_bytes(pdf_bytes)

    status = compute_doc_status(expiry_date)
    now = utc_now_iso()

    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO documents (
                filename, title, source_name, pub_date, expiry_date, trust_level,
                topic, audience, min_age, language, status, page_count, file_path,
                checksum, created_at, last_reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                safe_name,
                title.strip() or safe_name,
                source_name.strip(),
                pub_date,
                expiry_date,
                trust_level,
                topic,
                audience,
                int(min_age),
                language,
                status,
                len(pages),
                str(dest_path),
                checksum,
                now,
                now,
            ),
        )
        doc_id = int(cur.lastrowid)

        total_chunks = 0
        for page_num, page_text in pages:
            page_chunks = chunk_page_text(page_text)
            for idx, chunk_text in enumerate(page_chunks):
                emb = compute_embedding(chunk_text)
                conn.execute(
                    """
                    INSERT INTO chunks (
                        doc_id, page_number, chunk_index, text, min_age, topic,
                        audience, language, trust_level, source_name, doc_title,
                        pub_date, expiry_date, embedding_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        page_num,
                        idx,
                        chunk_text,
                        int(min_age),
                        topic,
                        audience,
                        language,
                        trust_level,
                        source_name.strip(),
                        title.strip() or safe_name,
                        pub_date,
                        expiry_date,
                        json.dumps(emb),
                    ),
                )
                total_chunks += 1

    contradictions = detect_contradictions_for_document(doc_id, db_path=db_path)
    return {
        "doc_id": doc_id,
        "title": title,
        "page_count": len(pages),
        "chunk_count": total_chunks,
        "status": status,
        "contradictions_detected": contradictions,
    }


def retrieve_filtered_chunks(
    *,
    query: str,
    user_max_age: int,
    language: str = "es-MX",
    audience_hint: str | None = None,
    top_k: int = 4,
    include_expiring: bool = True,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """
    PRE-RETRIEVAL METADATA-FILTERED RAG:
    Restricted chunks (`min_age > user_max_age`) and expired docs (`status = 'caducado'`)
    are filtered inside SQL BEFORE ranking or passing anything to the generator.
    """
    refresh_document_statuses(db_path)

    effective_query = expand_yucatec_query(query) if language == "yua" else query
    q_tokens = tokenize(effective_query)
    q_vec = np.array(compute_embedding(effective_query), dtype=np.float32)

    allowed_statuses = ("vigente", "por_caducar") if include_expiring else ("vigente",)
    placeholders = ",".join("?" for _ in allowed_statuses)

    with db_session(db_path) as conn:
        # Strict age filter in SQL
        candidates = rows_to_dicts(
            conn.execute(
                f"""
                SELECT c.*, d.status AS doc_status
                FROM chunks c
                JOIN documents d ON d.id = c.doc_id
                WHERE c.min_age <= ?
                  AND d.status IN ({placeholders})
                """,
                (int(user_max_age), *allowed_statuses),
            ).fetchall()
        )

        # Count how many restricted chunks exist above user's age (for telemetry only, never returned!)
        restricted_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM chunks WHERE min_age > ?",
            (int(user_max_age),),
        ).fetchone()["cnt"]

    if not candidates or not q_tokens:
        return {
            "chunks": [],
            "max_score": 0.0,
            "filtered_out_age_chunks": int(restricted_count),
            "effective_query": effective_query,
        }

    # Document frequency for BM25-like IDF weighting
    doc_freq: dict[str, int] = {}
    cand_tokens_list: list[list[str]] = []
    for c in candidates:
        toks = tokenize(c["text"] + " " + c["doc_title"] + " " + c["topic"])
        cand_tokens_list.append(toks)
        for t in set(toks):
            doc_freq[t] = doc_freq.get(t, 0) + 1

    n_docs = len(candidates)
    q_set = set(q_tokens)

    scored: list[dict[str, Any]] = []
    for c, c_toks in zip(candidates, cand_tokens_list):
        c_vec = np.array(json.loads(c["embedding_json"]), dtype=np.float32)
        sem_score = max(0.0, cosine_sim(q_vec, c_vec))

        # IDF-weighted lexical overlap
        c_set = set(c_toks)
        overlap = q_set & c_set
        idf_sum = 0.0
        max_possible_idf = 0.0
        for qt in q_set:
            idf = math.log(1.0 + (n_docs / (1.0 + doc_freq.get(qt, 0))))
            max_possible_idf += idf
            if qt in overlap:
                idf_sum += idf

        lex_score = (idf_sum / max_possible_idf) if max_possible_idf > 1e-8 else 0.0

        # Trust & language & audience bonuses (small tie-breakers, never override relevance)
        lang_bonus = 0.08 if (c["language"] == language or c["language"] == "bilingue") else 0.0
        trust_bonus = 0.04 if c["trust_level"] == "alta_clinica" else 0.02
        aud_bonus = (
            0.04
            if (audience_hint and c["audience"] in (audience_hint, "general"))
            else 0.0
        )

        # Require meaningful lexical OR semantic alignment
        combined = 0.52 * lex_score + 0.48 * sem_score + (
            (lang_bonus + trust_bonus + aud_bonus) if (lex_score > 0.08 or sem_score > 0.28) else 0.0
        )

        # Strip embedding before returning
        c_clean = {k: v for k, v in c.items() if k != "embedding_json"}
        c_clean["score"] = round(float(combined), 4)
        c_clean["lex_score"] = round(float(lex_score), 4)
        c_clean["sem_score"] = round(float(sem_score), 4)
        scored.append(c_clean)

    scored.sort(key=lambda x: x["score"], reverse=True)
    top_chunks = scored[:top_k]
    max_score = top_chunks[0]["score"] if top_chunks else 0.0

    # Filter weak tail chunks once we know top score
    meaningful = [
        ch
        for ch in top_chunks
        if ch["score"] >= 0.24 and (ch["lex_score"] >= 0.12 or ch["sem_score"] >= 0.34)
    ]

    return {
        "chunks": meaningful,
        "max_score": round(float(max_score), 4),
        "filtered_out_age_chunks": int(restricted_count),
        "effective_query": effective_query,
    }
