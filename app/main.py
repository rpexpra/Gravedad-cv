from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from google import genai

from app.ats_engine import adapt_cv_to_job, compute_ats_analysis
from app.config import get_gemini_api_key, get_gemini_model, get_public_settings, save_settings
from app.database import (
    close_pool,
    create_cv_version,
    delete_cv_version,
    get_cv_version,
    get_dashboard_stats,
    get_db_status,
    get_master_profile,
    init_db,
    list_cv_versions,
    save_master_profile,
    update_cv_version,
)
from app.exporters import export_cv_to_docx, export_cv_to_pdf, safe_filename
from app.parsers import extract_text_from_upload
from app.profile_extractor import _friendly_gemini_error, extract_profile, sync_skills_fields
from app.schemas import AdaptedCVUpdate, JobInput, MasterProfile, SettingsUpdate

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield
    close_pool()


app = FastAPI(title="Newton ATS - Adaptador de Currículum", version="2.0.0", lifespan=lifespan)


@app.get("/health")
def health_check() -> Dict[str, Any]:
    db = get_db_status()
    return {"status": "ok" if db.get("conectado") else "degraded", "database": db}


@app.get("/api/db-status")
def api_db_status() -> Dict[str, Any]:
    return get_db_status()


@app.get("/api/dashboard")
def api_dashboard() -> Dict[str, Any]:
    return get_dashboard_stats()


@app.get("/api/profile")
def api_get_profile() -> Dict[str, Any]:
    profile = get_master_profile()
    return {"existe": profile is not None, "perfil": profile}


@app.put("/api/profile")
def api_save_profile(payload: MasterProfile) -> Dict[str, Any]:
    clean = sync_skills_fields(payload.model_dump())
    saved = save_master_profile(clean)
    return {"mensaje": "Perfil maestro guardado correctamente.", "perfil": saved}


@app.post("/api/profile/upload")
async def api_upload_profile(file: UploadFile = File(...)) -> Dict[str, Any]:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="El archivo supera el límite máximo de 15 MB.")
    try:
        raw_text, _ext = extract_text_from_upload(file.filename or "cv", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    profile_dict, usado_gemini, nota = extract_profile(raw_text, file.filename or "cv")
    saved = save_master_profile(profile_dict)
    return {
        "mensaje": "Currículum procesado y guardado en tu Perfil Maestro.",
        "usado_gemini": usado_gemini,
        "nota": nota,
        "perfil": saved,
    }


@app.post("/api/job/extract-text")
async def api_extract_job_text(file: UploadFile = File(...)) -> Dict[str, Any]:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="El archivo de la vacante está vacío.")
    try:
        raw_text, _ext = extract_text_from_upload(file.filename or "vacante", content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"texto": raw_text, "archivo": file.filename}


@app.post("/api/adapt")
def api_adapt_cv(payload: JobInput) -> Dict[str, Any]:
    profile = get_master_profile()
    if not profile:
        raise HTTPException(
            status_code=400,
            detail="Primero sube o guarda tu Perfil Maestro (tu currículum base).",
        )
    if not payload.titulo_puesto.strip() or not payload.descripcion.strip():
        raise HTTPException(
            status_code=400,
            detail="Ingresa al menos el título del puesto y la descripción de la vacante.",
        )

    adapted, antes, analisis = adapt_cv_to_job(
        profile=profile,
        titulo_puesto=payload.titulo_puesto,
        empresa=payload.empresa,
        descripcion=payload.descripcion,
    )
    record = create_cv_version(
        titulo_puesto=payload.titulo_puesto,
        empresa=payload.empresa,
        descripcion_puesto=payload.descripcion,
        contenido=adapted,
        antes=antes,
        analisis=analisis,
    )
    return {"mensaje": "Currículum adaptado en formato ATS y guardado en el historial.", "registro": record}


@app.get("/api/history")
def api_list_history(q: str = Query(default="")) -> Dict[str, Any]:
    items = list_cv_versions()
    if q.strip():
        ql = q.strip().lower()
        items = [
            i
            for i in items
            if ql in i["titulo_puesto"].lower() or ql in i["empresa"].lower() or ql in i["created_at"].lower()
        ]
    return {"items": items}


@app.get("/api/history/{record_id}")
def api_get_history_item(record_id: str) -> Dict[str, Any]:
    record = get_cv_version(record_id)
    if not record:
        raise HTTPException(status_code=404, detail="No se encontró esa versión de currículum.")
    return {"registro": record}


@app.put("/api/history/{record_id}")
def api_update_history_item(record_id: str, payload: AdaptedCVUpdate) -> Dict[str, Any]:
    existing = get_cv_version(record_id)
    if not existing:
        raise HTTPException(status_code=404, detail="No se encontró esa versión de currículum.")

    old_analysis = existing.get("analisis") or {}
    old_content = existing.get("contenido") or {}
    incoming = payload.contenido.model_dump()

    # Candado de integridad: los datos fijos del registro se conservan intactos;
    # solo se actualizan resumen, tareas de cada experiencia, logros de proyectos y habilidades.
    incoming_tasks_by_id = {
        str(e.get("id")): e.get("tareas", [])
        for e in (incoming.get("experiencias") or [])
    }
    locked_experiences = []
    for old_exp in (old_content.get("experiencias") or []):
        exp_copy = dict(old_exp)
        eid = str(exp_copy.get("id"))
        if eid in incoming_tasks_by_id:
            exp_copy["tareas"] = [
                str(t).strip() for t in incoming_tasks_by_id[eid] if str(t).strip()
            ]
        locked_experiences.append(exp_copy)

    incoming_proj_logros_by_id = {
        str(p.get("id")): p.get("logros", [])
        for p in (incoming.get("proyectos") or [])
    }
    locked_projects = []
    for old_proj in (old_content.get("proyectos") or []):
        proj_copy = dict(old_proj)
        pid = str(proj_copy.get("id"))
        if pid in incoming_proj_logros_by_id:
            proj_copy["logros"] = [
                str(l).strip() for l in incoming_proj_logros_by_id[pid] if str(l).strip()
            ]
        locked_projects.append(proj_copy)

    content_dict = sync_skills_fields(
        {
            "datos_personales": old_content.get("datos_personales") or incoming.get("datos_personales") or {},
            "resumen": str(incoming.get("resumen") or "").strip(),
            "experiencias": locked_experiences,
            "proyectos": locked_projects,
            "educacion": old_content.get("educacion") or incoming.get("educacion") or [],
            "habilidades": [str(s).strip() for s in (incoming.get("habilidades") or []) if str(s).strip()],
            "habilidades_categorizadas": incoming.get("habilidades_categorizadas") or [],
            "certificaciones": old_content.get("certificaciones") or incoming.get("certificaciones") or [],
            "idiomas": old_content.get("idiomas") or incoming.get("idiomas") or [],
        }
    )
    recalculated = compute_ats_analysis(
        content=content_dict,
        titulo_puesto=payload.titulo_puesto,
        descripcion_puesto=payload.descripcion_puesto,
        palabras_objetivo=old_analysis.get("palabras_objetivo") or None,
        resumen_cambios=old_analysis.get("resumen_cambios") or [],
        usado_gemini=bool(existing.get("usado_gemini")),
        nota_motor="Cambios manuales guardados y puntaje ATS recalculado.",
    )
    updated = update_cv_version(
        record_id=record_id,
        titulo_puesto=payload.titulo_puesto,
        empresa=payload.empresa,
        descripcion_puesto=payload.descripcion_puesto,
        contenido=content_dict,
        analisis=recalculated,
    )
    return {"mensaje": "Versión actualizada y puntaje ATS recalculado.", "registro": updated}


@app.delete("/api/history/{record_id}")
def api_delete_history_item(record_id: str) -> Dict[str, Any]:
    deleted = delete_cv_version(record_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="No se encontró esa versión de currículum.")
    return {"mensaje": "Versión eliminada del historial."}


@app.get("/api/history/{record_id}/export/{fmt}")
def api_export_cv(record_id: str, fmt: str) -> Response:
    fmt_clean = fmt.lower().strip()
    if fmt_clean not in {"pdf", "docx"}:
        raise HTTPException(status_code=400, detail="Formato no válido. Elige 'pdf' o 'docx'.")
    record = get_cv_version(record_id)
    if not record:
        raise HTTPException(status_code=404, detail="No se encontró esa versión de currículum.")

    nombre_base = safe_filename(
        f"CV_ATS_{record['titulo_puesto']}_{record['empresa']}" if record.get("empresa") else f"CV_ATS_{record['titulo_puesto']}"
    )
    content = record["contenido"]

    if fmt_clean == "pdf":
        data = export_cv_to_pdf(content)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{nombre_base}.pdf"'},
        )
    data = export_cv_to_docx(content)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{nombre_base}.docx"'},
    )


@app.get("/api/profile/export/{fmt}")
def api_export_master(fmt: str) -> Response:
    fmt_clean = fmt.lower().strip()
    if fmt_clean not in {"pdf", "docx"}:
        raise HTTPException(status_code=400, detail="Formato no válido. Elige 'pdf' o 'docx'.")
    profile = get_master_profile()
    if not profile:
        raise HTTPException(status_code=404, detail="Aún no tienes un Perfil Maestro guardado.")
    nombre = safe_filename(f"CV_Maestro_{profile.get('datos_personales', {}).get('nombre', '')}")
    if fmt_clean == "pdf":
        data = export_cv_to_pdf(profile)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{nombre}.pdf"'},
        )
    data = export_cv_to_docx(profile)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{nombre}.docx"'},
    )


@app.get("/api/settings")
def api_get_settings() -> Dict[str, Any]:
    return get_public_settings()


@app.put("/api/settings")
def api_update_settings(payload: SettingsUpdate) -> Dict[str, Any]:
    updated = save_settings(
        gemini_api_key=payload.gemini_api_key,
        gemini_model=payload.gemini_model,
        clear_api_key=payload.clear_api_key,
    )
    return {"mensaje": "Configuración guardada localmente en tu equipo.", "configuracion": updated}


@app.get("/api/settings/models")
def api_list_gemini_models() -> Dict[str, Any]:
    api_key = get_gemini_api_key()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Primero guarda tu API Key de Gemini para consultar los modelos disponibles.",
        )
    try:
        client = genai.Client(api_key=api_key)
        excluded = ("embedding", "image", "nano-banana", "veo", "imagen", "tts", "audio", "aqa")
        detected = []
        for m in client.models.list():
            name = (getattr(m, "name", "") or "").replace("models/", "").strip()
            actions = getattr(m, "supported_actions", None) or []
            low = name.lower()
            if not name or "gemini" not in low:
                continue
            if any(bad in low for bad in excluded):
                continue
            if actions and "generateContent" not in actions:
                continue
            detected.append({"id": name, "label": name})
        if not detected:
            raise HTTPException(
                status_code=404,
                detail="No se encontraron modelos de texto compatibles para esta API Key.",
            )
        return {"modelos": detected, "total": len(detected)}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"No se pudieron consultar los modelos: {_friendly_gemini_error(exc)}.",
        )


@app.post("/api/settings/test-gemini")
def api_test_gemini() -> Dict[str, Any]:
    api_key = get_gemini_api_key()
    model = get_gemini_model()
    if not api_key:
        raise HTTPException(
            status_code=400,
            detail="Primero guarda tu API Key de Gemini antes de probar la conexión.",
        )
    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model,
            contents="Responde únicamente con la palabra: OK",
        )
        reply = (response.text or "").strip()
        return {
            "ok": True,
            "modelo": model,
            "mensaje": f"Conexión exitosa con {model}. Respuesta: {reply[:40]}",
        }
    except Exception as exc:
        safe_detail = str(exc).replace(api_key, "[OCULTA]")[:240]
        raise HTTPException(
            status_code=400,
            detail=f"No se pudo conectar con {model}: {_friendly_gemini_error(exc)}. ({safe_detail})",
        )


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))
