# Newton ATS — Adaptador Inteligente de Currículum en Español

Aplicación web desarrollada en **Python (FastAPI + SQLite)** para subir tu currículum base una sola vez, mantener editables tus datos generales y adaptar cada versión al puesto al que aplicas en formato **ATS** (optimizado para filtros automáticos de reclutamiento).

## Qué incluye

- **Interfaz 100% en español** con diseño oscuro en tonos azul marino, cian y violeta.
- **Carga de CV en PDF y Word (`.docx`)** (y soporte `.txt`).
- **Perfil Maestro editable:** después de absorber tu CV, puedes editar y guardar tus datos personales, resumen, empleos, tareas, habilidades, educación, certificaciones e idiomas sin volver a subir el archivo.
- **Adaptación ATS por vacante:** al ingresar o subir una vacante, adapta tu resumen, tareas y orden de habilidades **protegiendo tus datos fijos** (nombre, contacto, empresas, puestos, fechas y educación) y sin inventar experiencia.
- **Comparación Antes vs. Después** y vista previa en hoja ATS.
- **Descarga a elección** en **PDF** o **Word (`.docx`)**.
- **Historial de currículums adaptados:** consulta cómo quedó cada versión según el puesto, edítala o vuelve a descargarla cuando lo necesites (sin seguimiento de estados de postulación).
- **Conexión opcional y aislada con Google Gemini API:** usando una API Key independiente generada en `aistudio.google.com`, sin afectar ni arriesgar tu cuenta actual de Gemini. Si no configuras clave o se alcanza el límite gratuito temporal, la app usa optimización local automática.

## Cómo ejecutarla en Windows

1. Haz doble clic en **`iniciar.bat`** (o ejecuta desde PowerShell):
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. Abre en tu navegador: **http://localhost:8000**

## Cómo configurar tu API Key de Gemini (seguro y local)

1. Ve a **https://aistudio.google.com** y crea una API Key.
2. Dentro de la aplicación web, entra a **Configuración**.
3. Pega tu API Key, elige el modelo (recomendado: **Gemini 2.5 Flash**), guarda y presiona **Probar Conexión**.
4. Tu clave se guarda únicamente en tu equipo en `data/config.json` (no se comparte ni afecta tu sesión actual de Gemini).
