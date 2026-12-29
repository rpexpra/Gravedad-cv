from __future__ import annotations

import json
import re
import uuid
from typing import Any, Dict, List, Tuple

from google import genai
from google.genai import types

from app.config import get_gemini_api_key, get_gemini_model

SECTION_PATTERNS = {
    "resumen": re.compile(
        r"^(perfil|resumen|resumen profesional|objetivo|sobre m[ií]|extracto|acerca de m[ií])[:\s]*$",
        re.IGNORECASE,
    ),
    "experiencia": re.compile(
        r"^(experiencia|experiencia laboral|experiencia profesional|trayectoria|historial laboral|empleos)[:\s]*$",
        re.IGNORECASE,
    ),
    "educacion": re.compile(
        r"^(educaci[oó]n|formaci[oó]n|formaci[oó]n acad[eé]mica|estudios|acad[eé]mico)[:\s]*$",
        re.IGNORECASE,
    ),
    "habilidades": re.compile(
        r"^(habilidades|competencias|aptitudes|conocimientos|herramientas|tecnolog[ií]as|habilidades t[eé]cnicas|skills)[:\s]*$",
        re.IGNORECASE,
    ),
    "certificaciones": re.compile(
        r"^(certificaciones|cursos|diplomados|licencias|certificados)[:\s]*$",
        re.IGNORECASE,
    ),
    "idiomas": re.compile(
        r"^(idiomas|lenguajes)[:\s]*$",
        re.IGNORECASE,
    ),
}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-().]{7,}\d)")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/[^\s,;]+", re.IGNORECASE)
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:github\.com|gitlab\.com|behance\.net|portfolio)[^\s,;]*", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"((?:ene|feb|mar|abr|may|jun|jul|ago|sep|sept|oct|nov|dic|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)?\.?\s*(?:19|20)\d{2})\s*[-–—a/]+\s*(actualidad|actual|presente|hoy|(?:ene|feb|mar|abr|may|jun|jul|ago|sep|sept|oct|nov|dic|enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)?\.?\s*(?:19|20)\d{2})",
    re.IGNORECASE,
)


def _uid() -> str:
    return uuid.uuid4().hex[:8]


def extract_profile(raw_text: str, filename: str) -> Tuple[Dict[str, Any], bool, str]:
    """
    Convierte el texto crudo de un CV en un perfil estructurado.
    Devuelve: (perfil_dict, usado_gemini, nota_informativa)
    """
    api_key = get_gemini_api_key()
    model = get_gemini_model()

    if api_key:
        try:
            profile = _extract_with_gemini(raw_text, api_key, model)
            profile["texto_original"] = raw_text
            profile["nombre_archivo_origen"] = filename
            return (
                _ensure_ids(profile),
                True,
                f"Perfil extraído con {model}. Revisa y edita cualquier campo antes de guardar.",
            )
        except Exception as exc:
            err_msg = _friendly_gemini_error(exc)
            fallback = _extract_local(raw_text)
            fallback["texto_original"] = raw_text
            fallback["nombre_archivo_origen"] = filename
            return (
                _ensure_ids(fallback),
                False,
                f"Se usó lectura local automática ({err_msg}). Revisa y ajusta tus datos en el formulario.",
            )

    fallback = _extract_local(raw_text)
    fallback["texto_original"] = raw_text
    fallback["nombre_archivo_origen"] = filename
    return (
        _ensure_ids(fallback),
        False,
        "Perfil extraído en modo local (sin API Key de Gemini). Revisa y completa los campos si hace falta.",
    )


def _parse_json_response(raw_text: str) -> Dict[str, Any]:
    txt = (raw_text or "").strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt)
    data = json.loads(txt)
    if not isinstance(data, dict):
        raise ValueError("Respuesta JSON inesperada de Gemini")
    return data


def _friendly_gemini_error(exc: Exception) -> str:
    txt = str(exc)
    low = txt.lower()
    if "429" in low or "quota" in low or "rate limit" in low:
        return "se alcanzó temporalmente el límite gratuito de la API de Gemini"
    if "api_key_invalid" in low or "401" in low or "invalid api key" in low or "403" in low:
        return "la API Key de Gemini no es válida o no tiene permisos"
    if "not found" in low or "404" in low:
        return "el modelo de Gemini seleccionado no está disponible"
    return "no se pudo conectar con Gemini en este momento"


def _extract_with_gemini(raw_text: str, api_key: str, model: str) -> Dict[str, Any]:
    client = genai.Client(api_key=api_key)
    prompt = f"""
Eres un extractor experto de currículums en español.
Analiza el siguiente texto de un currículum y devuélvelo estructurado en JSON EXACTO.

REGLAS ESTRICTAS:
1. NO inventes información. Si un campo no aparece, déjalo como cadena vacía "" o lista vacía [].
2. Conserva fielmente nombres, correos, teléfonos, empresas, puestos, fechas, educación, certificaciones e idiomas.
3. En "tareas", separa cada responsabilidad o logro como un elemento limpio de la lista (sin viñetas al inicio).
4. En "habilidades", lista cada habilidad técnica o blanda por separado.
5. Todo el resultado debe respetar el español original del currículum.

Esquema JSON obligatorio:
{{
  "datos_personales": {{
    "nombre": "",
    "titulo_profesional": "",
    "correo": "",
    "telefono": "",
    "ubicacion": "",
    "linkedin": "",
    "portafolio": ""
  }},
  "resumen": "",
  "experiencias": [
    {{
      "empresa": "",
      "puesto": "",
      "fecha_inicio": "",
      "fecha_fin": "",
      "ubicacion": "",
      "tareas": ["", ""]
    }}
  ],
  "educacion": [
    {{
      "institucion": "",
      "titulo": "",
      "fecha_inicio": "",
      "fecha_fin": "",
      "detalle": ""
    }}
  ],
  "habilidades": [""],
  "certificaciones": [""],
  "idiomas": [
    {{
      "idioma": "",
      "nivel": ""
    }}
  ]
}}

TEXTO DEL CURRÍCULUM:
\"\"\"
{raw_text[:20000]}
\"\"\"
""".strip()

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
        ),
    )
    data = _parse_json_response(response.text)
    return _normalize_profile_dict(data)


def _normalize_profile_dict(data: Dict[str, Any]) -> Dict[str, Any]:
    dp = data.get("datos_personales") or {}
    exps = []
    for item in data.get("experiencias") or []:
        if not isinstance(item, dict):
            continue
        tareas = [str(t).strip(" •-–—\t") for t in (item.get("tareas") or []) if str(t).strip()]
        exps.append(
            {
                "id": str(item.get("id") or _uid()),
                "empresa": str(item.get("empresa") or "").strip(),
                "puesto": str(item.get("puesto") or "").strip(),
                "fecha_inicio": str(item.get("fecha_inicio") or "").strip(),
                "fecha_fin": str(item.get("fecha_fin") or "").strip(),
                "ubicacion": str(item.get("ubicacion") or "").strip(),
                "tareas": tareas,
            }
        )

    edus = []
    for item in data.get("educacion") or []:
        if not isinstance(item, dict):
            continue
        edus.append(
            {
                "id": str(item.get("id") or _uid()),
                "institucion": str(item.get("institucion") or "").strip(),
                "titulo": str(item.get("titulo") or "").strip(),
                "fecha_inicio": str(item.get("fecha_inicio") or "").strip(),
                "fecha_fin": str(item.get("fecha_fin") or "").strip(),
                "detalle": str(item.get("detalle") or "").strip(),
            }
        )

    langs = []
    for item in data.get("idiomas") or []:
        if isinstance(item, dict):
            idioma = str(item.get("idioma") or "").strip()
            nivel = str(item.get("nivel") or "").strip()
            if idioma:
                langs.append({"idioma": idioma, "nivel": nivel})
        elif isinstance(item, str) and item.strip():
            parts = re.split(r"[-–—:]", item, maxsplit=1)
            langs.append(
                {
                    "idioma": parts[0].strip(),
                    "nivel": parts[1].strip() if len(parts) > 1 else "",
                }
            )

    habilidades = []
    seen_h = set()
    for h in data.get("habilidades") or []:
        hs = str(h).strip(" •-–—,\t")
        if hs and hs.lower() not in seen_h:
            seen_h.add(hs.lower())
            habilidades.append(hs)

    certs = [str(c).strip(" •-–—\t") for c in (data.get("certificaciones") or []) if str(c).strip()]

    return {
        "datos_personales": {
            "nombre": str(dp.get("nombre") or "").strip(),
            "titulo_profesional": str(dp.get("titulo_profesional") or "").strip(),
            "correo": str(dp.get("correo") or "").strip(),
            "telefono": str(dp.get("telefono") or "").strip(),
            "ubicacion": str(dp.get("ubicacion") or "").strip(),
            "linkedin": str(dp.get("linkedin") or "").strip(),
            "portafolio": str(dp.get("portafolio") or "").strip(),
        },
        "resumen": str(data.get("resumen") or "").strip(),
        "experiencias": exps,
        "educacion": edus,
        "habilidades": habilidades,
        "certificaciones": certs,
        "idiomas": langs,
    }


def _extract_local(raw_text: str) -> Dict[str, Any]:
    lines = [ln.strip() for ln in raw_text.split("\n")]
    non_empty = [ln for ln in lines if ln]

    email_match = EMAIL_RE.search(raw_text)
    phone_match = PHONE_RE.search(raw_text)
    linkedin_match = LINKEDIN_RE.search(raw_text)
    url_match = URL_RE.search(raw_text)

    # Dividir por secciones detectadas
    sections: Dict[str, List[str]] = {"encabezado": []}
    current = "encabezado"
    for line in lines:
        if not line:
            continue
        clean_hdr = line.strip(": ")
        matched_section = None
        if len(clean_hdr) <= 45:
            for key, pattern in SECTION_PATTERNS.items():
                if pattern.match(clean_hdr):
                    matched_section = key
                    break
        if matched_section:
            current = matched_section
            sections.setdefault(current, [])
        else:
            sections.setdefault(current, []).append(line)

    header_lines = sections.get("encabezado", [])
    nombre = header_lines[0] if header_lines else (non_empty[0] if non_empty else "")
    if len(nombre) > 65 or "@" in nombre:
        nombre = ""

    titulo_profesional = ""
    if len(header_lines) > 1:
        cand = header_lines[1]
        if "@" not in cand and not PHONE_RE.fullmatch(cand) and "linkedin" not in cand.lower():
            titulo_profesional = cand

    resumen = " ".join(sections.get("resumen", [])).strip()

    experiencias = _parse_local_experiences(sections.get("experiencia", []))
    educacion = _parse_local_education(sections.get("educacion", []))

    habilidades: List[str] = []
    for ln in sections.get("habilidades", []):
        for part in re.split(r"[,;|•·]+", ln):
            item = part.strip(" -–—\t.")
            if 1 < len(item) <= 60:
                habilidades.append(item)

    certificaciones = [
        ln.strip(" •-–—\t")
        for ln in sections.get("certificaciones", [])
        if ln.strip(" •-–—\t")
    ]

    idiomas = []
    for ln in sections.get("idiomas", []):
        clean_ln = ln.strip(" •-–—\t")
        if clean_ln:
            parts = re.split(r"[-–—:()]", clean_ln, maxsplit=1)
            idiomas.append(
                {
                    "idioma": parts[0].strip(),
                    "nivel": parts[1].strip(") ") if len(parts) > 1 else "",
                }
            )

    return _normalize_profile_dict(
        {
            "datos_personales": {
                "nombre": nombre,
                "titulo_profesional": titulo_profesional,
                "correo": email_match.group(0) if email_match else "",
                "telefono": phone_match.group(0).strip() if phone_match else "",
                "ubicacion": "",
                "linkedin": linkedin_match.group(0) if linkedin_match else "",
                "portafolio": url_match.group(0) if url_match else "",
            },
            "resumen": resumen,
            "experiencias": experiencias,
            "educacion": educacion,
            "habilidades": habilidades,
            "certificaciones": certificaciones,
            "idiomas": idiomas,
        }
    )


def _parse_local_experiences(lines: List[str]) -> List[Dict[str, Any]]:
    if not lines:
        return []
    blocks: List[Dict[str, Any]] = []
    current: Dict[str, Any] | None = None

    for ln in lines:
        is_bullet = bool(re.match(r"^[•·\-\*▪◦]\s*", ln))
        date_m = DATE_RANGE_RE.search(ln)

        if date_m and not is_bullet:
            if current:
                blocks.append(current)
            title_part = DATE_RANGE_RE.sub("", ln).strip(" |,-–—")
            parts = [p.strip() for p in re.split(r"\||–|—| - ", title_part) if p.strip()]
            current = {
                "id": _uid(),
                "puesto": parts[0] if parts else title_part,
                "empresa": parts[1] if len(parts) > 1 else "",
                "fecha_inicio": date_m.group(1).strip(),
                "fecha_fin": date_m.group(2).strip(),
                "ubicacion": "",
                "tareas": [],
            }
        elif current is None:
            current = {
                "id": _uid(),
                "puesto": ln.strip(" •-–—"),
                "empresa": "",
                "fecha_inicio": "",
                "fecha_fin": "",
                "ubicacion": "",
                "tareas": [],
            }
        else:
            clean_task = re.sub(r"^[•·\-\*▪◦]\s*", "", ln).strip()
            if not current["empresa"] and not is_bullet and len(clean_task) < 60:
                current["empresa"] = clean_task
            elif clean_task:
                current["tareas"].append(clean_task)

    if current:
        blocks.append(current)
    return blocks


def _parse_local_education(lines: List[str]) -> List[Dict[str, Any]]:
    if not lines:
        return []
    items: List[Dict[str, Any]] = []
    for ln in lines:
        date_m = DATE_RANGE_RE.search(ln)
        clean = DATE_RANGE_RE.sub("", ln).strip(" •-–—|,")
        parts = [p.strip() for p in re.split(r"\||–|—| - ", clean) if p.strip()]
        if parts:
            items.append(
                {
                    "id": _uid(),
                    "titulo": parts[0],
                    "institucion": parts[1] if len(parts) > 1 else "",
                    "fecha_inicio": date_m.group(1).strip() if date_m else "",
                    "fecha_fin": date_m.group(2).strip() if date_m else "",
                    "detalle": "",
                }
            )
    return items


def _ensure_ids(profile: Dict[str, Any]) -> Dict[str, Any]:
    for exp in profile.get("experiencias", []):
        if not exp.get("id"):
            exp["id"] = _uid()
    for edu in profile.get("educacion", []):
        if not edu.get("id"):
            edu["id"] = _uid()
    return profile
