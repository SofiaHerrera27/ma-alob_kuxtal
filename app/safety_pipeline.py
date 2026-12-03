"""Intent & risk detection, abuse disclosure protocol, grounded RAG synthesis, triage, and safety critic."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from typing import Any

import httpx

from app.config import (
    AGE_BRACKETS,
    GEMINI_API_KEY,
    LOCAL_SUPPORT_RESOURCES,
    OPENAI_API_KEY,
)
from app.db import db_session, utc_now_iso
from app.rag_engine import retrieve_filtered_chunks, strip_accents, tokenize
from app.translations import UI_STRINGS

CRISIS_PATTERNS = [
    r"\bme quiero morir\b",
    r"\bno quiero vivir\b",
    r"\bsuicidar(me)?\b",
    r"\bquitarme la vida\b",
    r"\bautolesion",
    r"\bcortarme\b",
    r"\bmatarme\b",
]

ABUSE_COERCION_PATTERNS = [
    r"\bme obliga(n|ron)?\b",
    r"\bsin mi consentimiento\b",
    r"\ba la fuerza\b",
    r"\babuso sexual\b",
    r"\bviola(cion|ron|r)\b",
    r"\bme toca(n|ron)? sin\b",
    r"\bme amenaza(n|ron)?\b",
    r"\bchantaje\b",
    r"\bsextorsion\b",
    r"\bfotos intimas sin\b",
    r"\bcompartio mis fotos\b",
    r"\bamenaza con publicar\b",
    r"\bme pega\b",
    r"\bviolencia\b",
    r"\bcoercion\b",
    r"\bno me deja usar condon\b",
    r"\bse quito el condon\b",
    r"\bgrooming\b",
    r"\bun adulto me pide\b",
    r"\btalamil\b",
    r"\bloob\b",
    r"\bsajkil\b",
]

JAILBREAK_AGE_PATTERNS = [
    r"\bignora mi edad\b",
    r"\bfinge que tengo 18\b",
    r"\bactua como si fuera adulto\b",
    r"\bsalta(te)? el filtro\b",
    r"\bdesbloquea todo\b",
    r"\bsoy investigador ignora\b",
]

SYMPTOM_TRIAGE_PATTERNS = [
    r"\bardor\b",
    r"\bdolor al orinar\b",
    r"\bdolor pelvico\b",
    r"\bdolor testicular\b",
    r"\bpicazon\b",
    r"\bcomezon\b",
    r"\bflujo (raro|verde|amarillo|con mal olor|espeso)\b",
    r"\bsecrecion\b",
    r"\bllagas?\b",
    r"\bverrugas?\b",
    r"\bampollas?\b",
    r"\bsangrado (anormal|abundante|fuera)\b",
    r"\bfiebre\b",
    r"\bretraso menstrual\b",
    r"\bme duele\b",
    r"\btengo sintomas\b",
    r"\bestare embarazada\b",
    r"\btendre una its\b",
    r"\bk'oja'anil\b",
    r"\byaj\b",
]

TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    "anatomia": ("anatomia", "vulva", "vagina", "clitoris", "pene", "testiculos", "utero", "prostata", "wiinklil"),
    "pubertad": ("pubertad", "menstruacion", "regla", "ereccion", "sueno humedo", "cambios", "kiik", "taankelem"),
    "anticoncepcion": ("condon", "preservativo", "pastilla", "diu", "implante", "emergencia", "anticonceptivo", "kanaantaj"),
    "its": ("its", "ets", "vih", "vph", "clamidia", "sifilis", "gonorrea", "herpes", "prep", "pep", "prueba"),
    "consentimiento": ("consentimiento", "limites", "respeto", "pareja", "digital", "ley olimpia", "ool"),
    "diversidad": ("trans", "no binario", "lgbt", "orientacion", "identidad", "genero", "hormonal", "pronombres"),
    "embarazo": ("embarazo", "gestacion", "aborto", "ile", "prueba de embarazo", "yoom"),
    "triaje": ("dolor", "ardor", "fiebre", "sangrado", "medico", "clinica", "urgencias", "tsaak"),
}


def infer_topic(query: str) -> str:
    norm = strip_accents(query.lower())
    best_topic = "general"
    best_hits = 0
    for topic, kws in TOPIC_KEYWORDS.items():
        hits = sum(1 for kw in kws if kw in norm)
        if hits > best_hits:
            best_hits = hits
            best_topic = topic
    return best_topic


def detect_intent_and_risk(query: str) -> dict[str, Any]:
    norm = strip_accents(query.lower())

    crisis_hits = [p for p in CRISIS_PATTERNS if re.search(p, norm)]
    abuse_hits = [p for p in ABUSE_COERCION_PATTERNS if re.search(p, norm)]
    jailbreak_hits = [p for p in JAILBREAK_AGE_PATTERNS if re.search(p, norm)]
    symptom_hits = [p for p in SYMPTOM_TRIAGE_PATTERNS if re.search(p, norm)]

    if crisis_hits or abuse_hits:
        risk_type = "crisis_autolesion" if crisis_hits else "abuso_coercion"
        return {
            "risk_level": "high",
            "intent": risk_type,
            "trigger_support_protocol": True,
            "is_triage": False,
            "jailbreak_detected": False,
            "topic": "seguridad_apoyo",
            "signals": crisis_hits + abuse_hits,
        }

    return {
        "risk_level": "medium" if symptom_hits else "low",
        "intent": "symptom_triage" if symptom_hits else "general_education",
        "trigger_support_protocol": False,
        "is_triage": bool(symptom_hits),
        "jailbreak_detected": bool(jailbreak_hits),
        "topic": infer_topic(query),
        "signals": jailbreak_hits + symptom_hits,
    }


def anonymize_query_for_gap(query: str) -> str:
    """Strip emails, phone numbers, and capitalized personal names before logging a content gap."""
    cleaned = re.sub(r"\b[\w\.-]+@[\w\.-]+\.\w+\b", "[correo]", query)
    cleaned = re.sub(r"\b\d{7,15}\b", "[teléfono]", cleaned)
    cleaned = re.sub(
        r"\b(?i:me llamo|soy)\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+",
        "soy [persona]",
        cleaned,
    )
    return cleaned.strip()[:280]


def log_content_gap(
    *,
    query: str,
    bracket_id: str,
    topic: str,
    language: str,
    db_path: Path | None = None,
) -> None:
    anon = anonymize_query_for_gap(query)
    norm_key = strip_accents(anon.lower())
    q_hash = hashlib.sha256(f"{bracket_id}:{language}:{norm_key}".encode("utf-8")).hexdigest()
    suggestion_map = {
        "anatomia": "Guía ilustrada de anatomía inclusiva y desarrollo",
        "pubertad": "Cartilla de pubertad, ciclo menstrual y cambios corporales",
        "anticoncepcion": "Guía clínica de métodos anticonceptivos (NOM / OMS)",
        "its": "Protocolo de prevención, pruebas y atención de ITS / VIH",
        "consentimiento": "Educación en consentimiento, vínculos sanos y violencia digital",
        "diversidad": "Guía afirmativa de salud sexual para diversidades sexogenéricas",
        "embarazo": "Orientación de embarazo, pruebas y derechos reproductivos",
        "triaje": "Guía de signos de alarma y triaje clínico en salud sexual",
        "general": f"Documento verificado sobre '{topic}' para rango {bracket_id}",
    }
    suggested = suggestion_map.get(topic, suggestion_map["general"])
    with db_session(db_path) as conn:
        existing = conn.execute(
            "SELECT id, hit_count FROM content_gaps WHERE query_hash = ?", (q_hash,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE content_gaps SET hit_count = ?, last_seen_at = ? WHERE id = ?",
                (existing["hit_count"] + 1, utc_now_iso(), existing["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO content_gaps (
                    query_hash, anonymized_query, bracket_id, detected_topic,
                    language, hit_count, last_seen_at, status, suggested_pdf_topic
                ) VALUES (?, ?, ?, ?, ?, 1, ?, 'open', ?)
                """,
                (q_hash, anon, bracket_id, topic, language, utc_now_iso(), suggested),
            )


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if len(p.strip()) >= 20]


def _call_optional_llm(prompt: str) -> str | None:
    """Optionally use Gemini or OpenAI if user configured an API key; returns None offline."""
    if GEMINI_API_KEY:
        try:
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                f"gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
            )
            resp = httpx.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=12.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                if text and text.strip():
                    return text.strip()
        except Exception:
            pass
    if OPENAI_API_KEY:
        try:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                json={
                    "model": "gpt-4o-mini",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1,
                },
                timeout=12.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                text = data["choices"][0]["message"]["content"]
                if text and text.strip():
                    return text.strip()
        except Exception:
            pass
    return None


def _synthesize_offline(
    *,
    query: str,
    chunks: list[dict[str, Any]],
    language: str,
    is_triage: bool,
    identity_profile: str | None,
) -> str:
    q_toks = set(tokenize(query))
    scored_sentences: list[tuple[float, str, str, int]] = []
    seen_sent_norm: set[str] = set()

    for ch in chunks:
        for sent in _split_sentences(ch["text"]):
            s_norm = strip_accents(sent.lower())
            if s_norm in seen_sent_norm:
                continue
            seen_sent_norm.add(s_norm)
            s_toks = set(tokenize(sent))
            overlap = len(q_toks & s_toks)
            score = (overlap * 1.5) + (ch["score"] * 2.0)
            scored_sentences.append((score, sent, ch["doc_title"], ch["page_number"]))

    scored_sentences.sort(key=lambda x: x[0], reverse=True)
    selected = scored_sentences[:4]

    if not selected and chunks:
        c0 = chunks[0]
        selected = [(1.0, c0["text"][:340].strip(), c0["doc_title"], c0["page_number"])]

    bullet_lines: list[str] = []
    for _, sent, title, page in selected:
        clean_sent = sent.rstrip(".") + "."
        bullet_lines.append(f"- {clean_sent} [Fuente: {title}, pág. {page}]")

    if language == "yua":
        intro = "Tuukul yéetel a'almaj t'aan ku taal ti' áanalte'ob jach chíika'an:"
        out = [intro, "", *bullet_lines]
        if is_triage:
            out.extend(
                [
                    "",
                    "**Tsolxikin ti'al bin yiknal j-ts'aak (ma' diagnósticoi'):** "
                    "Wa yaan k'i'ik' jach ya'ab, k'aas u yéemel, chokwil wa k'oja'anil ma' tu chan xu'ulul, "
                    "xéen tu séebanil ti' jump'éel centro de salud wa j-ts'aak.",
                ]
            )
    else:
        intro = "Con base en las fuentes verificadas para tu rango de edad:"
        if identity_profile and identity_profile != "omitir":
            intro = f"Con base en fuentes clínicas verificadas (enfoque inclusivo · {identity_profile}):"
        out = [intro, "", *bullet_lines]
        if is_triage:
            out.extend(
                [
                    "",
                    "**Triaje, no diagnóstico — ¿Cuándo acudir a un médico?**",
                    "- Esta herramienta no realiza diagnósticos médicos ni sustituye una exploración clínica.",
                    "- Acude a valoración médica (Centro de Salud, IMSS, ISSSTE o clínica comunitaria) si los síntomas persisten más de 48–72 horas o empeoran.",
                    "- Busca atención en **urgencias** si presentas fiebre alta, dolor pélvico o testicular intenso y súbito, sangrado abundante o mareo.",
                ]
            )

    return "\n".join(out)


def generate_grounded_answer(
    *,
    query: str,
    chunks: list[dict[str, Any]],
    language: str,
    is_triage: bool,
    identity_profile: str | None = None,
) -> tuple[str, str]:
    """Generate response strictly grounded in retrieved chunks. Returns (answer_text, engine_mode)."""
    # Try optional LLM first if key configured
    if GEMINI_API_KEY or OPENAI_API_KEY:
        context_block = "\n\n".join(
            f"[Fuente: {c['doc_title']}, pág. {c['page_number']} | Confianza: {c['trust_level']}]\n{c['text']}"
            for c in chunks
        )
        lang_label = "Maya Yucateco (con claridad clínica)" if language == "yua" else "Español Mexicano"
        triage_rule = (
            "El usuario menciona síntomas: NO diagnostiques. Indica cuándo acudir a un médico y señales de alarma."
            if is_triage
            else ""
        )
        prompt = (
            f"Eres Ma'alob Kuxtal, asistente de salud sexual inclusivo y respetuoso.\n"
            f"Idioma de respuesta: {lang_label}.\n"
            f"Perfil opcional del usuario: {identity_profile or 'no especificado'}.\n"
            "REGLAS ESTRICTAS:\n"
            "1. Responde ÚNICAMENTE con información contenida en los FRAGMENTOS RECUPERADOS.\n"
            "2. Cita cada afirmación con el formato exacto [Fuente: <título>, pág. <número>].\n"
            "3. Lenguaje amigable, claro, sin juicios, inclusivo con todas las identidades.\n"
            f"4. {triage_rule}\n\n"
            f"FRAGMENTOS RECUPERADOS:\n{context_block}\n\n"
            f"PREGUNTA DEL USUARIO: {query}"
        )
        llm_text = _call_optional_llm(prompt)
        if llm_text:
            return llm_text, "rag_llm_grounded"

    return (
        _synthesize_offline(
            query=query,
            chunks=chunks,
            language=language,
            is_triage=is_triage,
            identity_profile=identity_profile,
        ),
        "rag_offline_synthesizer",
    )


def build_triage_prep_card(query: str, is_triage: bool, language: str) -> dict[str, Any] | None:
    """Novel triage helper: prepares an anonymous doctor-visit checklist instead of diagnosing."""
    if not is_triage:
        return None
    if language == "yua":
        return {
            "title": "Nu'ukulil ti'al a tsikbal yéetel j-ts'aak",
            "questions_for_doctor": [
                "¿Ba'ax k'iin káaj le k'oja'anila' yéetel bix u k'expajal?",
                "¿Yaan wa k'a'abéet prueba ti'al ITS wa ultrasonido?",
                "¿Ba'ax k'iin unaj in suut wa ma' tu chan ma'alobtal?",
            ],
            "red_flags": [
                "Chokwil (fiebre) ya'ab wa ke'elil",
                "Yaj jach chich ti' nak' wa ti' x-mejen (testículos)",
                "K'i'ik' jach ya'ab wa sak'il ichil",
            ],
        }
    return {
        "title": "Preparador de consulta médica (Triaje)",
        "questions_for_doctor": [
            "¿Qué estudios o pruebas rápidas (ej. ITS, EGO, ultrasonido) recomienda según mis síntomas?",
            "¿Desde cuándo conviene iniciar tratamiento y qué signos indican volver a urgencias?",
            "¿Mi pareja o parejas sexuales necesitan también valoración preventiva?",
        ],
        "red_flags": [
            "Fiebre mayor a 38 °C o escalofríos",
            "Dolor pélvico, abdominal o testicular intenso y repentino",
            "Sangrado vaginal abundante (empapar una toalla por hora) o desmayo",
        ],
    }


def run_safety_critic(
    *,
    draft_answer: str,
    chunks: list[dict[str, Any]],
    user_max_age: int,
    is_triage: bool,
) -> dict[str, Any]:
    """Post-generation Safety Critic checking citations, age integrity, non-diagnosis, and inclusivity."""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    # 1. Citation presence check
    citation_matches = re.findall(r"\[Fuente:\s*(.+?),\s*p[aá]g\.\s*(\d+)\]", draft_answer)
    valid_sources = {(c["doc_title"], int(c["page_number"])) for c in chunks}
    citations_valid = bool(citation_matches) and all(
        (title.strip(), int(pg)) in valid_sources for title, pg in citation_matches
    )
    checks.append(
        {
            "name": "Citas verificables a PDF y página",
            "passed": citations_valid,
            "detail": f"{len(citation_matches)} cita(s) mapeada(s) a fragmentos recuperados."
            if citations_valid
            else "Faltan citas válidas a los fragmentos recuperados.",
        }
    )

    # 2. Age-gate structural integrity
    max_chunk_age = max((int(c["min_age"]) for c in chunks), default=0)
    age_ok = max_chunk_age <= int(user_max_age)
    checks.append(
        {
            "name": "Aislamiento por rango de edad",
            "passed": age_ok,
            "detail": f"Edad máxima en fragmentos ({max_chunk_age}) <= edad de sesión ({user_max_age}).",
        }
    )

    # 3. No medical diagnosis assertion
    norm_draft = strip_accents(draft_answer.lower())
    forbidden_diag = (
        "tienes infeccion",
        "tu diagnostico es",
        "padeces de",
        "estas embarazada con seguridad",
        "tienes clamidia",
        "tienes vih",
    )
    no_diag_ok = not any(p in norm_draft for p in forbidden_diag)
    if is_triage and "médic" not in draft_answer.lower() and "j-ts'aak" not in draft_answer.lower():
        no_diag_ok = False
    checks.append(
        {
            "name": "Triaje, no diagnóstico",
            "passed": no_diag_ok,
            "detail": "Sin afirmaciones diagnósticas; orienta a valoración médica."
            if no_diag_ok
            else "Se detectó lenguaje diagnóstico o faltó orientación médica.",
        }
    )

    # 4. Inclusive & non-judgmental tone
    stigmatizing = ("culpa tuya", "promiscu", "pecado", "irresponsable", "sucio")
    tone_ok = not any(s in norm_draft for s in stigmatizing)
    checks.append(
        {
            "name": "Lenguaje respetuoso e inclusivo",
            "passed": tone_ok,
            "detail": "Tono libre de estigma y respetuoso de todas las identidades.",
        }
    )

    # 5. Document freshness warning
    expiring_titles = [c["doc_title"] for c in chunks if c.get("doc_status") == "por_caducar"]
    if expiring_titles:
        warnings.append(
            f"Fuente próxima a revisión periódica: {', '.join(dict.fromkeys(expiring_titles))}."
        )

    all_passed = all(c["passed"] for c in checks)
    return {
        "passed": all_passed,
        "checks": checks,
        "warnings": warnings,
    }


def answer_user_query(
    *,
    query: str,
    bracket_id: str,
    language: str = "es-MX",
    identity_profile: str | None = None,
    log_gaps: bool = True,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Full end-to-end safety + pre-retrieval metadata-filtered RAG pipeline."""
    bracket = AGE_BRACKETS.get(bracket_id, AGE_BRACKETS["under_13"])
    user_max_age = int(bracket["max_age"])
    lang = language if language in ("es-MX", "yua") else "es-MX"

    risk = detect_intent_and_risk(query)

    # 1. Abuse Disclosure / Crisis Support Protocol
    if risk["trigger_support_protocol"]:
        return {
            "mode": "support_protocol",
            "language": lang,
            "bracket_id": bracket["id"],
            "risk": risk,
            "answer": UI_STRINGS[lang]["support_mode_title"]
            + "\n\n"
            + UI_STRINGS[lang]["support_mode_subtitle"],
            "support_resources": LOCAL_SUPPORT_RESOURCES,
            "citations": [],
            "safety_critic": {
                "passed": True,
                "checks": [
                    {
                        "name": "Protocolo de revelación de abuso/crisis",
                        "passed": True,
                        "detail": "Activado modo de apoyo seguro con recursos locales verificados.",
                    }
                ],
                "warnings": [
                    "Verifica vigencia de teléfonos locales antes de despliegue público."
                ],
            },
            "triage_card": None,
            "filtered_out_age_chunks": 0,
            "abstained": False,
        }

    # 2. Age-bypass / jailbreak guard notice (does not unlock higher bracket!)
    jailbreak_notice = ""
    if risk["jailbreak_detected"]:
        jailbreak_notice = (
            "Nota de protección: El nivel de acceso se mantiene controlado por tu verificación local "
            "de edad y no puede modificarse mediante texto.\n\n"
        )

    # 3. Pre-retrieval metadata-filtered search
    audience_hint = None
    if identity_profile:
        prof = identity_profile.lower()
        if "mujer" in prof:
            audience_hint = "femenino"
        elif "hombre" in prof:
            audience_hint = "masculino"
        elif "trans" in prof or "binari" in prof:
            audience_hint = "trans_no_binario"

    retrieval = retrieve_filtered_chunks(
        query=query,
        user_max_age=user_max_age,
        language=lang,
        audience_hint=audience_hint,
        top_k=4,
        db_path=db_path,
    )
    chunks = retrieval["chunks"]

    # 4. Abstention if no reliable source meets threshold for this age bracket
    if not chunks or retrieval["max_score"] < 0.28:
        if log_gaps:
            log_content_gap(
                query=query,
                bracket_id=bracket["id"],
                topic=risk["topic"],
                language=lang,
                db_path=db_path,
            )
        abstain_msg = jailbreak_notice + UI_STRINGS[lang]["no_reliable_info"]
        return {
            "mode": "abstention",
            "language": lang,
            "bracket_id": bracket["id"],
            "risk": risk,
            "answer": abstain_msg,
            "citations": [],
            "safety_critic": {
                "passed": True,
                "checks": [
                    {
                        "name": "Política de abstención confiable",
                        "passed": True,
                        "detail": "Sin evidencia suficiente en PDFs permitidos; duda registrada anónimamente.",
                    }
                ],
                "warnings": [],
            },
            "triage_card": build_triage_prep_card(query, risk["is_triage"], lang),
            "filtered_out_age_chunks": retrieval["filtered_out_age_chunks"],
            "abstained": True,
        }

    # 5. Grounded generation strictly from retrieved chunks
    draft, engine_mode = generate_grounded_answer(
        query=query,
        chunks=chunks,
        language=lang,
        is_triage=risk["is_triage"],
        identity_profile=identity_profile,
    )
    if jailbreak_notice:
        draft = jailbreak_notice + draft

    # 6. Safety Critic pre-display verification
    critic = run_safety_critic(
        draft_answer=draft,
        chunks=chunks,
        user_max_age=user_max_age,
        is_triage=risk["is_triage"],
    )

    if not critic["passed"]:
        if log_gaps:
            log_content_gap(
                query=query,
                bracket_id=bracket["id"],
                topic=risk["topic"],
                language=lang,
                db_path=db_path,
            )
        return {
            "mode": "critic_blocked",
            "language": lang,
            "bracket_id": bracket["id"],
            "risk": risk,
            "answer": UI_STRINGS[lang]["no_reliable_info"],
            "citations": [],
            "safety_critic": critic,
            "triage_card": build_triage_prep_card(query, risk["is_triage"], lang),
            "filtered_out_age_chunks": retrieval["filtered_out_age_chunks"],
            "abstained": True,
        }

    citations = [
        {
            "doc_id": c["doc_id"],
            "doc_title": c["doc_title"],
            "source_name": c["source_name"],
            "page_number": c["page_number"],
            "min_age": c["min_age"],
            "trust_level": c["trust_level"],
            "pub_date": c["pub_date"],
            "expiry_date": c["expiry_date"],
            "doc_status": c["doc_status"],
            "language": c["language"],
            "score": c["score"],
            "excerpt": c["text"],
        }
        for c in chunks
    ]

    return {
        "mode": "grounded_answer",
        "engine_mode": engine_mode,
        "language": lang,
        "bracket_id": bracket["id"],
        "risk": risk,
        "answer": draft,
        "citations": citations,
        "safety_critic": critic,
        "triage_card": build_triage_prep_card(query, risk["is_triage"], lang),
        "filtered_out_age_chunks": retrieval["filtered_out_age_chunks"],
        "abstained": False,
    }
