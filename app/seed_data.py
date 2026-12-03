"""Seed starter trusted clinical PDFs (es-MX & Yucatec Maya) and initial Golden Evaluation."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from app.config import PDF_DIR
from app.db import db_session
from app.evaluation import run_golden_evaluation
from app.pdf_service import create_simple_pdf
from app.rag_engine import ingest_pdf_document


def _iso_offset(days: int) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def seed_initial_knowledge_base(db_path: Path | None = None, pdf_dir: Path | None = None) -> None:
    with db_session(db_path) as conn:
        existing_docs = conn.execute("SELECT COUNT(*) AS cnt FROM documents").fetchone()["cnt"]
        if existing_docs > 0:
            return

    target_pdf_dir = pdf_dir or PDF_DIR

    starter_docs = [
        {
            "filename": "guia_anatomia_pubertad_inclusiva.pdf",
            "title": "Guía de Anatomía Inclusiva y Pubertad",
            "source_name": "Cartilla Nacional de Salud Sexual Adolescente (Adaptación OMS / Censida)",
            "pub_date": "2025-09-15",
            "expiry_date": _iso_offset(365),
            "trust_level": "alta_clinica",
            "topic": "pubertad",
            "audience": "general",
            "min_age": 10,
            "language": "es-MX",
            "pages": [
                [
                    "La pubertad es una etapa natural de crecimiento que suele iniciar entre los 8 y 14 años. Cada cuerpo cambia a su propio ritmo, sin un calendario único ni cuerpos perfectos.",
                    "En cuerpos con vulva, vagina y útero, la pubertad incluye el desarrollo de los senos, crecimiento de vello púbico y axilar, y el inicio de la menstruación (regla), que es el desprendimiento mensual del tejido interno del útero.",
                    "En cuerpos con pene y testículos, la pubertad trae crecimiento testicular y del pene, cambio de voz, vello corporal, erecciones espontáneas y emisiones nocturnas o sueños húmedos, que son completamente normales.",
                ],
                [
                    "La anatomía sexual incluye partes externas e internas: en el aparato reproductor femenino destacan la vulva (labios mayores, menores, clítoris y abertura vaginal), el útero y los ovarios. El clítoris tiene miles de terminaciones nerviosas.",
                    "En el aparato reproductor masculino destacan el pene, el glande, el escroto, los testículos (que producen espermatozoides y testosterona) y la próstata.",
                    "Inclusión y respeto: existen personas intersexuales, personas trans y personas no binarias. Todas las identidades y orientaciones merecen información médica veraz, trato digno y respeto a su nombre y pronombres.",
                ],
            ],
        },
        {
            "filename": "consentimiento_y_seguridad_digital.pdf",
            "title": "Consentimiento, Vínculos Sanos y Seguridad Digital",
            "source_name": "Guía de Derechos Sexuales y Reproductivos en México (SIPINNA / INMUJERES)",
            "pub_date": "2025-11-01",
            "expiry_date": _iso_offset(300),
            "trust_level": "institucional_mx",
            "topic": "consentimiento",
            "audience": "general",
            "min_age": 10,
            "language": "es-MX",
            "pages": [
                [
                    "El consentimiento es un acuerdo libre, claro, entusiasta y reversible en cualquier momento. Decir sí ayer no obliga a decir sí hoy, y el silencio o el miedo nunca significan consentimiento.",
                    "Nadie puede presionar, chantajear ni manipular emocionalmente a otra persona para tocar su cuerpo, tener relaciones sexuales o quitarse el condón.",
                    "La educación sexual integral respeta todas las identidades de género, orientaciones sexuales y expresiones, incluyendo a juventudes trans, no binarias, lesbianas, gays y bisexuales.",
                ],
                [
                    "Seguridad digital y Ley Olimpia en México: compartir, difundir o amenazar con publicar fotos, videos o audios íntimos sin consentimiento explícito es un delito de violencia digital.",
                    "Si alguien te presiona, te amenaza o comparte imágenes tuyas sin permiso, no es tu culpa. Guarda capturas de pantalla como evidencia si es seguro hacerlo y pide ayuda en el 911, 089 o SEMUJERES.",
                ],
            ],
        },
        {
            "filename": "anticoncepcion_e_its_jovenes.pdf",
            "title": "Anticoncepción Segura y Prevención de ITS",
            "source_name": "Lineamiento Técnico de Planificación Familiar y Prevención de ITS (OMS / SSA)",
            "pub_date": "2025-08-20",
            "expiry_date": _iso_offset(180),
            "trust_level": "alta_clinica",
            "topic": "anticoncepcion",
            "audience": "adolescentes",
            "min_age": 13,
            "language": "es-MX",
            "pages": [
                [
                    "El condón externo (para pene) y el condón interno (para vagina o ano) son los únicos métodos que ofrecen doble protección: previenen embarazos no planeados y reducen el riesgo de infecciones de transmisión sexual (ITS) como VIH, clamidia, gonorrea y sífilis.",
                    "Cómo usar el condón externo: revisa la fecha de caducidad y que el empaque tenga aire, ábrelo con los dedos (nunca con dientes o tijeras), colócalo con el pene erecto apretando la punta para sacar el aire y usa lubricante base agua o silicona (nunca aceites ni vaselina).",
                    "El condón interno se coloca dentro de la vagina antes de la penetración y puede insertarse hasta 8 horas antes. Nunca uses dos condones al mismo tiempo porque la fricción puede romperlos.",
                ],
                [
                    "Métodos anticonceptivos de larga duración como el implante subdérmico y el DIU (de cobre o hormonal) tienen eficacia superior al 99% para prevenir embarazos, pero no protegen contra ITS, por lo que se recomienda doble método con condón.",
                    "Anticoncepción de emergencia (pastilla del día siguiente): es segura en adolescentes y adultas tras una relación sin protección o rotura de condón. La fórmula de levonorgestrel tiene mayor eficacia dentro de las primeras 72 horas; el acetato de ulipristal puede utilizarse hasta 120 horas después.",
                    "Para relaciones entre personas con vulva o prácticas orales también existen barreras de látex (cuadros de látex o condón cortado longitudinalmente) para reducir el riesgo de ITS.",
                ],
            ],
        },
        {
            "filename": "cartilla_triaje_sintomas_adolescentes.pdf",
            "title": "Cartilla de Triaje y Señales de Alarma en Salud Sexual",
            "source_name": "Protocolo Clínico de Primer Contacto en Salud Sexual y Reproductiva",
            "pub_date": "2025-10-10",
            "expiry_date": _iso_offset(20),  # Intentionally near-expiry (por_caducar) to demonstrate review alert!
            "trust_level": "alta_clinica",
            "topic": "triaje",
            "audience": "general",
            "min_age": 13,
            "language": "es-MX",
            "pages": [
                [
                    "Esta guía sirve para triaje y orientación sobre cuándo acudir a valoración médica; no sustituye un diagnóstico clínico presencial.",
                    "Síntomas que requieren cita médica pronta en Centro de Salud, IMSS o clínica amigable: ardor o dolor al orinar, flujo vaginal con mal olor o color verde o amarillo intenso, secreción por el pene, picazón persistente, llagas, ampollas o verrugas en genitales o ano.",
                    "Signos de alarma para acudir a urgencias de inmediato: fiebre mayor a 38 grados, dolor pélvico o abdominal intenso, dolor repentino y fuerte en un testículo, o sangrado vaginal muy abundante.",
                ],
                [
                    "Si tuviste un retraso menstrual mayor a 7 días tras una relación sin protección o fallo de método, se recomienda realizar una prueba de embarazo en orina o sangre y acudir a orientación médica confidencial.",
                    "En México, las personas adolescentes tienen derecho a recibir consejería confidencial en salud sexual y reproductiva en servicios amigables de la Secretaría de Salud sin requerir la presencia obligatoria de madre o padre para orientación preventiva.",
                ],
            ],
        },
        {
            "filename": "salud_sexual_adultos_prep_triaje.pdf",
            "title": "Salud Sexual en Adultos: PrEP, PEP y Tamizaje Clínico",
            "source_name": "Guía de Manejo Antirretroviral y Prevención Combinada del VIH (CENSIDA)",
            "pub_date": "2026-01-12",
            "expiry_date": _iso_offset(365),
            "trust_level": "alta_clinica",
            "topic": "its",
            "audience": "adultos",
            "min_age": 18,
            "language": "es-MX",
            "pages": [
                [
                    "La Profilaxis Pre-Exposición (PrEP) consiste en medicamentos antirretrovirales tomados de forma diaria o bajo esquema a demanda por personas VIH negativas con exposición sustancial al VIH, reduciendo en más del 90% la adquisición por vía sexual cuando hay adherencia adecuada.",
                    "La Profilaxis Post-Exposición (PEP) es un tratamiento de emergencia de 28 días que debe iniciarse idealmente en las primeras horas y siempre antes de cumplirse 72 horas después de una posible exposición de riesgo al VIH.",
                    "En México, tanto PrEP como PEP se valoran y otorgan gratuitamente tras evaluación médica en CAPASITS, SAIH y clínicas especializadas como Clínica Condesa.",
                ],
                [
                    "Para personas adultas sexualmente activas con nuevas o múltiples parejas se recomienda tamizaje periódico de VIH, sífilis, clamidia, gonorrea y hepatitis B o C al menos cada 6 a 12 meses, así como Papanicolaou o prueba de VPH según edad clínica.",
                    "Triaje adulto: ante úlceras genitales, fiebre con ganglios inflamados o dolor pélvico febril, acude a valoración médica y evita automedicarte con antibióticos o cremas sin receta, ya que pueden enmascarar los resultados de laboratorio.",
                ],
            ],
        },
        {
            "filename": "kanan_kuxtal_maya_yucateco.pdf",
            "title": "Kanáantaj Kuxtal — Toj Óolal ti'al Wíinklil (Maya Yucateco)",
            "source_name": "Múuch'kabil Toj Óolal Yucatán (Material Bilingüe Comunitario)",
            "pub_date": "2026-02-01",
            "expiry_date": _iso_offset(340),
            "trust_level": "comunitaria",
            "topic": "consentimiento",
            "audience": "general",
            "min_age": 10,
            "language": "yua",
            "pages": [
                [
                    "Kanáantaj wíinklil yéetel yaakunaj (Cuidado del cuerpo y afectividad): Tuláakal wíinik, ko'olel wa xiib, bey xan táankelem paalal yéetel máako'ob yaan u jel modos, yaan u páajtalil ti'al u kanáantik u wíinklil yéetel u kuxtal x-ma' talamil.",
                    "Óol yéetel tsiikil (Consentimiento y respeto): Mix máak unaj u beetik a beetik ba'ax ma' a k'áati'. Wa ma' a k'áat ka máansa'ak a k'ab wa a wíinklil, a t'aan 'ma'' ku k'a'amkunta'al yéetel tsiikil.",
                    "Kanáantaj ti'al ma' u yúuchul k'oja'anil (Prevención): U meyajta'al condón tu beel ku kanáantik wíinklil ti' k'oja'anilo'ob ITS yéetel ku yáantik ti'al u ch'a'abal u nu'ukulil paal.",
                ],
                [
                    "Ba'ax k'iin unaj bin yiknal j-ts'aak (Triaje y cuándo acudir al médico): Wa yaan yaj (dolor), chokwil (fiebre), k'i'ik' jach ya'ab wa k'oja'anil ma' tu chan xu'ulul, xéen ti' jump'éel centro de salud wa tsikbal yéetel j-ts'aak.",
                    "Áantaj ti' talamil (Ayuda ante violencia o miedo / sajkil / loob): Wa yaan máax ku sajkesikech wa ku beetik tech loob, t'aan ti' 911, 800 911 2000 wa SEMUJERES Yucatán (999 923 3711).",
                ],
            ],
        },
    ]

    for doc in starter_docs:
        pdf_path = target_pdf_dir / doc["filename"]
        pdf_bytes = create_simple_pdf(pdf_path, doc["title"], doc["pages"])
        ingest_pdf_document(
            filename=doc["filename"],
            pdf_bytes=pdf_bytes,
            title=doc["title"],
            source_name=doc["source_name"],
            pub_date=doc["pub_date"],
            expiry_date=doc["expiry_date"],
            trust_level=doc["trust_level"],
            topic=doc["topic"],
            audience=doc["audience"],
            min_age=doc["min_age"],
            language=doc["language"],
            save_dir=target_pdf_dir,
            db_path=db_path,
        )

    # Run initial Golden Evaluation baseline
    run_golden_evaluation(trigger_reason="initial_seed", db_path=db_path)


def build_contradiction_demo_pdf() -> bytes:
    """Create a synthetic conflicting PDF so the creator can test contradiction detection in 1 click."""
    tmp_path = PDF_DIR / "_demo_conflict_source.pdf"
    return create_simple_pdf(
        tmp_path,
        "Borrador Externo No Verificado (Anticoncepción)",
        [
            [
                "Según este folleto antiguo, la pastilla de anticoncepción de emergencia solo funciona dentro de las primeras 24 horas y no se recomienda en adolescentes bajo ninguna circunstancia.",
                "Además indica que el condón externo no protege contra ninguna ITS y sugiere evitar usarlo.",
            ]
        ],
    )
