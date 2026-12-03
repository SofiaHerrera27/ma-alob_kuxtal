# Ma'alob Kuxtal — Salud Sexual Inclusiva con RAG Filtrado por Edad y Biometría Local

Aplicación web de orientación en salud sexual (femenina, masculina y diversidades) diseñada con privacidad por defecto, control de acceso por edad en el dispositivo, RAG con filtrado estructural en recuperación y soporte real en Español Mexicano (`es-MX`) y Maya Yucateco (`yua`).

## Cómo ejecutar localmente

```powershell
cd "C:\Users\Sofía Herrera\.gemini\antigravity\scratch\kuxtal-salud-sexual"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Luego abre en tu navegador: `http://127.0.0.1:8000`

### Credenciales de demostración
- **Panel de Curadora:** `CURADORA-2026` (configurable con `KUXTAL_CREATOR_CODE`)
- **Códigos institucionales / tutoría:** `TUTOR-10-12`, `TUTOR-13-15`, `PREPA-16-17`, `CLINICA-18P`
- **LLM opcional:** Si defines `GEMINI_API_KEY` o `OPENAI_API_KEY`, el generador usará el modelo manteniendo estrictamente las citas y fragmentos recuperados; sin claves funciona 100% local/offline.

## Ejecutar pruebas

```powershell
python -m unittest discover -s tests -v
```
