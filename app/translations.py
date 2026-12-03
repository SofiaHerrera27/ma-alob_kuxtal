"""Multilingual support for Mexican Spanish (es-MX) and Yucatec Maya (yua)."""

from __future__ import annotations

UI_STRINGS: dict[str, dict[str, str]] = {
    "es-MX": {
        "app_name": "Ma'alob Kuxtal",
        "app_tagline": "Salud sexual y reproductiva clara, inclusiva y segura",
        "discreet_title": "Notas de Biología · Cuaderno de Estudio",
        "quick_exit": "Salida rápida (ESC)",
        "discreet_mode": "Modo discreto",
        "unlock_title": "Verificación de edad sin guardar tu rostro",
        "unlock_subtitle": "Todo análisis facial ocurre solo en tu dispositivo. Nunca enviamos ni guardamos fotos.",
        "start_camera": "Estimar edad en el dispositivo",
        "passkey_btn": "Usar biometría del dispositivo (Passkey / WebAuthn)",
        "tutor_code_label": "O ingresa un código de tutor / escuela / clínica",
        "ask_placeholder": "Pregunta con confianza (ej. ¿Cómo se usa el condón interno? ¿Cuándo ir al médico por dolor?)",
        "send_btn": "Preguntar",
        "no_reliable_info": (
            "No tengo información confiable y verificada para tu rango de edad sobre este tema en mi base de fuentes. "
            "Para no inventar ni darte datos imprecisos, registré tu duda de forma anónima para que la creadora agregue un PDF clínico confiable."
        ),
        "triage_notice": (
            "Orientación de triaje (no diagnóstico): Esta aplicación no sustituye una valoración médica. "
            "Revisa cuándo acudir a consulta o urgencias."
        ),
        "support_mode_title": "Modo de Apoyo Seguro — No estás sola ni solo",
        "support_mode_subtitle": (
            "Lo que nos cuentas es importante y mereces seguridad y respeto. "
            "No tienes que enfrentar presiones, amenazas ni violencia por tu cuenta."
        ),
    },
    "yua": {
        "app_name": "Ma'alob Kuxtal (Maaya T'aan)",
        "app_tagline": "Toj óolal ti'al wíinklil yéetel yaakunaj: sáasil, tsiikil yéetel kanáantaj",
        "discreet_title": "Ts'íibilo'ob Biología · Xook",
        "quick_exit": "Jóok'ol tu séebanil (ESC)",
        "discreet_mode": "Ta'akbil meyaj",
        "unlock_title": "E'esik a ja'abil x-ma' líik'saj ichil",
        "unlock_subtitle": "Tuláakal le meyaja' ku yúuchul chéen ti' a nu'ukul. Ma'atech k-k'ubik mix k-líik'sik a wochel.",
        "start_camera": "Xok a ja'abil ti' le nu'ukulo'",
        "passkey_btn": "Meyajt a k'ab wa a wich (Passkey / WebAuthn)",
        "tutor_code_label": "Wa ts'íibt u kóodigoil aj-kanan / najil xook / ts'aak",
        "ask_placeholder": "K'áat x-ma' sajkilil (je'el bix: ¿Bix u meyaj condón? ¿Ba'ax k'iin unaj in bin yiknal j-ts'aak?)",
        "send_btn": "K'áat",
        "no_reliable_info": (
            "Mina'an ten a'almaj t'aan jach jaaj yéetel chíika'an ti'al a ja'abil yo'olal le ba'ala'. "
            "Ti'al ma' in tuus, tin ts'íibtaj le k'áatchi' x-ma' k'aaba'il ti'al u ts'a'abal uláak' áanalte' ku taal ti' j-ts'aako'ob."
        ),
        "triage_notice": (
            "Tsolxikin ti'al bin yiknal j-ts'aak (ma' diagnósticoi'): Le nu'ukula' ma' tu jelintik juntúul j-ts'aak. "
            "Ilawil ba'ax k'iin unaj a bin ilbil."
        ),
        "support_mode_title": "Áantaj yéetel Kanáantaj — Ma' ta juunal yano'oni'",
        "support_mode_subtitle": (
            "Le ba'ax ka tsikbaltiko' jach k'a'ana'an yéetel yaan a páajtalil ti'al a kuxtal x-ma' sajakil. "
            "Yaan máaxo'ob je'el u páajtal u yáantikecho'ob bejla'e'."
        ),
    },
}

# Bilingual Yucatec Maya <-> Spanish sexual health keyword bridge so queries in Yucatec Maya
# can also match bilingual/Spanish clinical chunks when needed, while prioritizing Maya chunks.
YUA_TO_ES_KEYWORDS: dict[str, list[str]] = {
    "wíinklil": ["cuerpo", "anatomía", "vulva", "pene"],
    "wiinklil": ["cuerpo", "anatomía", "vulva", "pene"],
    "ko'olel": ["mujer", "femenino", "menstruación", "vulva", "vagina"],
    "koolel": ["mujer", "femenino", "menstruación", "vulva", "vagina"],
    "xiib": ["hombre", "masculino", "pene", "testículos", "erección"],
    "k'i'ik'": ["menstruación", "sangrado", "regla", "ciclo"],
    "kiik": ["menstruación", "sangrado", "regla"],
    "paal": ["embarazo", "adolescencia", "pubertad", "protección"],
    "yo'om": ["embarazo", "gestación", "prueba de embarazo"],
    "yoom": ["embarazo", "gestación"],
    "k'oja'anil": ["infección", "its", "síntoma", "dolor", "médico"],
    "kojaanil": ["infección", "its", "síntoma", "dolor"],
    "ts'aak": ["médico", "clínica", "tratamiento", "centro de salud"],
    "tsaak": ["médico", "clínica", "tratamiento"],
    "kanáantaj": ["anticonceptivo", "condón", "prevención", "cuidado"],
    "kanaantaj": ["anticonceptivo", "condón", "prevención", "cuidado"],
    "óol": ["consentimiento", "decisión", "respeto", "límites"],
    "ool": ["consentimiento", "decisión", "respeto", "límites"],
    "sajkil": ["miedo", "abuso", "coerción", "violencia", "ayuda"],
    "loob": ["daño", "violencia", "abuso", "agresión"],
    "talamil": ["crisis", "emergencia", "ayuda", "violencia"],
    "áantaj": ["ayuda", "apoyo", "línea", "emergencia"],
    "aantaj": ["ayuda", "apoyo", "línea"],
    "táankelem": ["adolescente", "pubertad", "joven"],
    "taankelem": ["adolescente", "pubertad", "joven"],
    "yaakunaj": ["amor", "relación", "pareja", "consentimiento"],
}


def expand_yucatec_query(query: str) -> str:
    """Append Spanish clinical bridge terms when Yucatec Maya words appear in the query."""
    lowered = query.lower()
    extras: list[str] = []
    for yua_term, es_terms in YUA_TO_ES_KEYWORDS.items():
        if yua_term in lowered:
            extras.extend(es_terms)
    if not extras:
        return query
    unique_extras = " ".join(dict.fromkeys(extras))
    return f"{query} {unique_extras}"
