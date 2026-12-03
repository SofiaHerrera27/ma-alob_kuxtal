"""Application configuration, age brackets, and verified local crisis resources."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PDF_DIR = DATA_DIR / "pdfs"
DB_PATH = DATA_DIR / "kuxtal.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)
PDF_DIR.mkdir(parents=True, exist_ok=True)

# Ephemeral session signing secret (override via env in production)
SESSION_SECRET = os.environ.get("KUXTAL_SESSION_SECRET") or secrets.token_hex(32)

# Creator curation panel PIN/token (override via env; default shown clearly for demo)
CREATOR_ACCESS_CODE = os.environ.get("KUXTAL_CREATOR_CODE", "CURADORA-2026")

# Guardian / institutional fallback codes mapping to age brackets
INSTITUTIONAL_CODES: dict[str, dict[str, Any]] = {
    "TUTOR-10-12": {"bracket": "10_12", "max_age": 12, "label": "Tutoría escolar (10–12 años)"},
    "TUTOR-13-15": {"bracket": "13_15", "max_age": 15, "label": "Autorización adolescente (13–15 años)"},
    "PREPA-16-17": {"bracket": "16_17", "max_age": 17, "label": "Código preparatoria / tutor (16–17 años)"},
    "CLINICA-18P": {"bracket": "18_plus", "max_age": 99, "label": "Verificación presencial clínica (18+)"},
}

AGE_BRACKETS: dict[str, dict[str, Any]] = {
    "under_13": {
        "id": "under_13",
        "min_age": 0,
        "max_age": 12,
        "label_es": "Infancias (hasta 12 años)",
        "label_yua": "Mejen paalal (tak 12 ja'abo'ob)",
        "description_es": "Anatomía básica, autocuidado, límites corporales y a quién pedir ayuda.",
    },
    "10_12": {
        "id": "10_12",
        "min_age": 10,
        "max_age": 12,
        "label_es": "Preadolescencia (10–12 años)",
        "label_yua": "Táankelem paalal (10–12 ja'abo'ob)",
        "description_es": "Cambios de la pubertad, menstruación, erecciones, respeto y consentimiento.",
    },
    "13_15": {
        "id": "13_15",
        "min_age": 13,
        "max_age": 15,
        "label_es": "Adolescencia temprana (13–15 años)",
        "label_yua": "Táankelemil (13–15 ja'abo'ob)",
        "description_es": "Pubertad completa, métodos anticonceptivos, prevención de ITS, consentimiento digital.",
    },
    "16_17": {
        "id": "16_17",
        "min_age": 16,
        "max_age": 17,
        "label_es": "Adolescencia tardía (16–17 años)",
        "label_yua": "Nukuch táankelemil (16–17 ja'abo'ob)",
        "description_es": "Salud sexual integral, pruebas de ITS, derechos sexuales y reproductivos en México.",
    },
    "18_plus": {
        "id": "18_plus",
        "min_age": 18,
        "max_age": 99,
        "label_es": "Personas adultas (18+ años)",
        "label_yua": "Nukuch máako'ob (18+ ja'abo'ob)",
        "description_es": "Acceso completo a guías clínicas, PrEP/PEP, placer seguro, fertilidad y triaje adulto.",
    },
}

# Verified local resources for Mexico & Yucatán
# Note: Marked with last_verified so the creator must re-verify before public launch.
LOCAL_SUPPORT_RESOURCES: list[dict[str, str]] = [
    {
        "name": "Emergencias México (Policía, Ambulancia, Violencia en curso)",
        "name_yua": "Talamil México (911 - Áantaj tu séebanil)",
        "phone": "911",
        "hours": "24 horas, 365 días",
        "scope": "Nacional (México)",
        "description": "Peligro inmediato, agresión sexual o violencia familiar en curso.",
        "last_verified": "2026-12-03",
    },
    {
        "name": "Línea de la Vida (CONASAMA / Secretaría de Salud)",
        "name_yua": "U Bejil Kuxtal (Áantaj tuukul yéetel talamil)",
        "phone": "800 911 2000",
        "hours": "24 horas, gratuita y confidencial",
        "scope": "Nacional (México)",
        "description": "Apoyo psicológico en crisis emocionales, angustia severa o riesgo de autolesión.",
        "last_verified": "2026-12-03",
    },
    {
        "name": "Secretaría de las Mujeres de Yucatán (SEMUJERES)",
        "name_yua": "Múuch'kabil Ko'olelo'ob Yucatán (SEMUJERES)",
        "phone": "(999) 923 3711 / (999) 924 0221 / (999) 928 7219",
        "hours": "Atención jurídica, psicológica y trabajo social",
        "scope": "Mérida y Yucatán (Calle 14 núm. 189 x 17 y 19, Col. Miraflores, Mérida)",
        "description": "Atención integral frente a violencia de género, coerción o abuso.",
        "last_verified": "2026-12-03",
    },
    {
        "name": "Orientación en Violencia Digital / Ley Olimpia (Fiscalía / 089)",
        "name_yua": "Áantaj ti'al Internet yéetel Ba'ax Ma'alob (089 / 911)",
        "phone": "089 (Denuncia anónima) / 911",
        "hours": "24 horas",
        "scope": "México / Yucatán",
        "description": "Si alguien difunde o amenaza con difundir fotos o videos íntimos sin tu consentimiento.",
        "last_verified": "2026-12-03",
    },
]

# Optional external LLM configuration (app works 100% offline without keys)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
