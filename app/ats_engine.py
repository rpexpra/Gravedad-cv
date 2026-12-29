from __future__ import annotations

import copy
import json
import re
import unicodedata
from collections import Counter
from typing import Any, Dict, List, Set, Tuple

from google import genai
from google.genai import types

from app.config import get_gemini_api_key, get_gemini_model
from app.profile_extractor import _friendly_gemini_error, _parse_json_response

# Palabras vacías en español (y conectores comunes de vacantes)
STOPWORDS_ES: Set[str] = {
    "a", "acerca", "ademas", "al", "algo", "algunas", "algunos", "ante", "antes", "anos",
    "año", "años", "apoyo", "aqui", "area", "asegurar", "asi", "atencion", "aun", "bajo",
    "bien", "buena", "buenas", "bueno", "buenos", "buscamos", "cada", "campo", "carrera",
    "como", "con", "conocimientos", "contar", "conocimiento", "cual", "cuando", "de", "debe",
    "del", "dentro", "desde", "deseable", "disponibilidad", "donde", "durante", "e", "el",
    "ella", "ellas", "ellos", "empleo", "empresa", "en", "entre", "equipo", "es", "esa",
    "esas", "ese", "eso", "esos", "esta", "estado", "estamos", "estan", "estar", "estas",
    "este", "esto", "estos", "etc", "excelente", "experiencia", "favor", "fecha", "forma",
    "fuerte", "funciones", "ganas", "grado", "gran", "grande", "grupo", "gusto", "haber",
    "habilidad", "habilidades", "hacer", "hacia", "hasta", "hay", "horario", "importante",
    "incluido", "indispensable", "info", "ingles", "intermedio", "la", "laboral", "las",
    "le", "les", "ley", "lo", "los", "lugar", "lunes", "manera", "mas", "mayor", "me",
    "medio", "mejor", "menos", "mes", "meses", "mi", "mientras", "minimo", "mismo", "modalidad",
    "mucho", "muy", "necesario", "ni", "nivel", "no", "nos", "nuestro", "nuestros", "nuestra",
    "o", "ofrecemos", "oportunidad", "otro", "otros", "otra", "otras", "para", "parte",
    "perfil", "pero", "persona", "personas", "poco", "podra", "por", "porque", "posicion",
    "prestaciones", "primero", "profesional", "proyecto", "proyectos", "puesto", "puede",
    "que", "quien", "realizar", "requisitos", "responsabilidad", "responsabilidades", "rol",
    "salario", "se", "sea", "segun", "semana", "ser", "sera", "si", "sin", "sobre", "solo",
    "somos", "son", "su", "sueldo", "superior", "sus", "tal", "tambien", "tan", "tanto",
    "te", "tema", "tener", "tiempo", "tiene", "tienen", "tipo", "todo", "todos", "toda",
    "todas", "trabajar", "trabajo", "tu", "tus", "un", "una", "unas", "uno", "unos", "uso",
    "usted", "vacante", "valoramos", "varios", "ver", "viernes", "y", "ya", "zona",
    "especialista", "dominio", "manejo", "avanzado", "avanzada", "basico", "basica",
    "requerido", "requerida", "deseables", "indispensables", "responsable", "actividades",
    "proactivo", "proactiva", "dinamico", "dinamica", "comprobable", "comprobada",
    "relacionado", "relacionada", "afines", "afin", "minima", "preferente", "preferentemente",
    "disponible", "interesados", "postularse", "ofrecimiento", "oportunidades", "crecimiento",
    # Términos genéricos de ofertas en inglés cuando aparecen mezclados
    "the", "and", "for", "with", "that", "this", "from", "your", "will", "have", "are",
    "you", "our", "all", "can", "who", "role", "team", "work", "skills", "experience",
    "job", "years", "plus", "preferred", "required", "must",
}

ACTION_VERBS_ES = {
    "lidere", "lidero", "lidere", "gestione", "implemente", "desarrolle", "optimice",
    "coordine", "incremente", "reduje", "diseñe", "disene", "automaticé", "automatice",
    "administre", "impulse", "negocie", "analice", "construi", "mejore", "logre", "cree",
    "supervise", "ejecute", "dirigi", "capacite", "consolide", "estandarice", "facilite",
    "gestionar", "implementar", "desarrollar", "optimizar", "liderar", "coordinar",
    "analizar", "diseñar", "automatizar", "incrementar", "reducir", "administrar",
}

TECH_SHORT_TERMS = {
    "sql", "sap", "aws", "gcp", "crm", "erp", "kpi", "kpis", "bi", "qa", "ux", "ui",
    "api", "apis", "etl", "git", "css", "html", "php", "seo", "sem", "ppc", "b2b", "b2c",
    "roi", "okr", "okrs", "sla", "hr", "rh", "pmp", "ia", "ai", "ml", "c#", "c++", "r",
    "net", ".net", "bi", "erp", "pos", "ats", "bpm", "iso", "sox", "vba", "xml",
}


def strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn"
    )


def _tokenize_original(text: str) -> List[Tuple[str, str]]:
    """Devuelve lista de (token_normalizado, token_display)."""
    raw_tokens = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9][A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9+#./\-]*", text)
    out = []
    for tok in raw_tokens:
        clean = tok.strip(".-/")
        if not clean:
            continue
        norm = strip_accents(clean).lower()
        out.append((norm, clean))
    return out


def extract_job_keywords(titulo_puesto: str, descripcion: str, max_keywords: int = 24) -> List[str]:
    """Extrae las palabras clave más relevantes de una vacante en español."""
    combined = f"{titulo_puesto}\n{titulo_puesto}\n{descripcion}"
    tokens = _tokenize_original(combined)

    counts: Counter[str] = Counter()
    display_forms: Dict[str, Counter[str]] = {}

    for norm, disp in tokens:
        if norm.isdigit():
            continue
        if len(norm) < 3 and norm not in TECH_SHORT_TERMS:
            continue
        if norm in STOPWORDS_ES:
            continue
        if len(norm) > 35:
            continue
        counts[norm] += 1
        display_forms.setdefault(norm, Counter())[disp] += 1

    # Detectar frases cortas técnicas o de 2 palabras frecuentes (ej. "Power BI", "bases datos")
    phrase_candidates = re.findall(
        r"\b(power\s+bi|google\s+analytics|excel\s+avanzado|servicio\s+al\s+cliente|"
        r"atenci[oó]n\s+al\s+cliente|gesti[oó]n\s+de\s+proyectos|bases?\s+de\s+datos|"
        r"recursos\s+humanos|cadena\s+de\s+suministro|inteligencia\s+artificial|"
        r"an[aá]lisis\s+de\s+datos|control\s+de\s+calidad|soporte\s+t[eé]cnico|"
        r"trabajo\s+en\s+equipo|toma\s+de\s+decisiones|google\s+workspace|microsoft\s+office|"
        r"sales\s+force|hubspot|google\s+ads|meta\s+ads|lean\s+six\s+sigma|six\s+sigma|"
        r"ci/cd|node\.?js|react\.?js|machine\s+learning|data\s+studio|looker\s+studio)\b",
        combined,
        flags=re.IGNORECASE,
    )
    phrase_list: List[str] = []
    seen_norm: Set[str] = set()
    for ph in phrase_candidates:
        ph_clean = " ".join(ph.split())
        ph_norm = strip_accents(ph_clean).lower()
        if ph_norm not in seen_norm:
            seen_norm.add(ph_norm)
            phrase_list.append(ph_clean)

    # Palabras que ya están cubiertas dentro de frases compuestas seleccionadas
    phrase_words: Set[str] = set()
    for p in phrase_list:
        for w in strip_accents(p).lower().split():
            phrase_words.add(w)

    ranked_single: List[str] = []
    for norm, _freq in counts.most_common(60):
        if norm in phrase_words:
            continue
        best_disp = display_forms[norm].most_common(1)[0][0]
        # Respetar siglas en mayúsculas o capitalizar si estaba todo en minúsculas
        if best_disp.isupper() and len(best_disp) <= 5:
            final_label = best_disp
        elif norm in TECH_SHORT_TERMS:
            final_label = norm.upper()
        else:
            final_label = best_disp.capitalize() if best_disp.islower() else best_disp
        if norm not in seen_norm:
            seen_norm.add(norm)
            ranked_single.append(final_label)
        if len(phrase_list) + len(ranked_single) >= max_keywords:
            break

    return (phrase_list + ranked_single)[:max_keywords]


def _cv_plain_text(content: Dict[str, Any]) -> Tuple[str, str, str]:
    """Devuelve (texto_total, texto_resumen, texto_experiencia)."""
    dp = content.get("datos_personales") or {}
    resumen = str(content.get("resumen") or "")
    exp_lines: List[str] = []
    for exp in content.get("experiencias") or []:
        exp_lines.append(str(exp.get("puesto") or ""))
        exp_lines.append(str(exp.get("empresa") or ""))
        for t in exp.get("tareas") or []:
            exp_lines.append(str(t))
    exp_text = " ".join(exp_lines)

    skills_text = " ".join(str(s) for s in (content.get("habilidades") or []))
    edu_text = " ".join(
        f"{e.get('titulo', '')} {e.get('institucion', '')} {e.get('detalle', '')}"
        for e in (content.get("educacion") or [])
    )
    cert_text = " ".join(str(c) for c in (content.get("certificaciones") or []))
    header_text = f"{dp.get('nombre', '')} {dp.get('titulo_profesional', '')}"
    total = " ".join([header_text, resumen, exp_text, skills_text, edu_text, cert_text])
    return total, resumen, exp_text


def _contains_keyword(haystack_norm: str, keyword: str) -> bool:
    kw_norm = strip_accents(keyword).lower().strip()
    if not kw_norm:
        return False
    # Coincidencia por raíz/frontera simple para plurales o flexiones en español
    escaped = re.escape(kw_norm)
    if re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", haystack_norm):
        return True
    if len(kw_norm) >= 5 and re.search(rf"(?<![a-z0-9]){re.escape(kw_norm[: len(kw_norm) - 1])}[a-z]*", haystack_norm):
        return True
    return False


def compute_ats_analysis(
    content: Dict[str, Any],
    titulo_puesto: str,
    descripcion_puesto: str,
    palabras_objetivo: List[str] | None = None,
    sugerencias: List[str] | None = None,
    resumen_cambios: List[str] | None = None,
    usado_gemini: bool = False,
    nota_motor: str = "",
) -> Dict[str, Any]:
    """Calcula el puntaje ATS real y desglosado del CV frente a una vacante."""
    objetivo = palabras_objetivo or extract_job_keywords(titulo_puesto, descripcion_puesto, max_keywords=22)
    total_text, resumen_text, exp_text = _cv_plain_text(content)
    total_norm = strip_accents(total_text).lower()
    resumen_norm = strip_accents(resumen_text).lower()
    exp_norm = strip_accents(exp_text).lower()

    encontradas: List[str] = []
    faltantes: List[str] = []
    for kw in objetivo:
        if _contains_keyword(total_norm, kw):
            encontradas.append(kw)
        else:
            faltantes.append(kw)

    kw_score = round((len(encontradas) / max(1, len(objetivo))) * 100)

    # Puntaje de resumen (longitud adecuada + palabras clave del puesto)
    top_kws = objetivo[:10]
    res_hits = sum(1 for kw in top_kws if _contains_keyword(resumen_norm, kw))
    res_len = len(resumen_text.split())
    res_len_bonus = 25 if 12 <= res_len <= 110 else (14 if res_len > 0 else 0)
    res_title_bonus = 20 if _contains_keyword(resumen_norm, titulo_puesto.split()[0] if titulo_puesto.split() else "") else 0
    resumen_score = min(100, round(res_len_bonus + res_title_bonus + (res_hits / max(1, len(top_kws))) * 55))

    # Puntaje de experiencia (coincidencia de palabras + verbos de acción + métricas)
    exp_hits = sum(1 for kw in objetivo if _contains_keyword(exp_norm, kw))
    all_bullets = [t for e in (content.get("experiencias") or []) for t in (e.get("tareas") or []) if str(t).strip()]
    action_count = 0
    metric_count = 0
    for bullet in all_bullets:
        first_word = strip_accents(bullet.split()[0]).lower().rstrip(".,:") if bullet.split() else ""
        if first_word in ACTION_VERBS_ES:
            action_count += 1
        if re.search(r"\d+\s*(?:%|por\s*ciento|k\b|mil\b|m\b|\$|usd|mxn|x\b|horas|d[ií]as|meses|a[ñn]os|personas|clientes|proyectos)", bullet, re.IGNORECASE) or re.search(r"\d+", bullet):
            metric_count += 1
    bullet_total = max(1, len(all_bullets))
    exp_score = min(
        100,
        round(
            (exp_hits / max(1, len(objetivo))) * 60
            + (action_count / bullet_total) * 20
            + min(1.0, metric_count / max(1, min(4, bullet_total))) * 20
        ),
    )

    # Puntaje de formato ATS (estructura limpia y campos completos)
    dp = content.get("datos_personales") or {}
    checks = [
        bool((dp.get("nombre") or "").strip()),
        bool((dp.get("correo") or "").strip()),
        bool((dp.get("telefono") or "").strip()),
        bool(resumen_text.strip()),
        len(content.get("experiencias") or []) >= 1,
        len(all_bullets) >= 3,
        len(content.get("habilidades") or []) >= 4,
        len(content.get("educacion") or []) >= 1,
    ]
    formato_score = round((sum(checks) / len(checks)) * 100)

    total_score = round(
        kw_score * 0.45
        + resumen_score * 0.18
        + exp_score * 0.25
        + formato_score * 0.12
    )

    final_sugerencias = list(sugerencias or [])
    if not final_sugerencias:
        if faltantes:
            final_sugerencias.append(
                f"Si realmente tienes experiencia con {', '.join(faltantes[:5])}, agrégalo de forma natural en tus tareas o habilidades."
            )
        if metric_count == 0 and all_bullets:
            final_sugerencias.append(
                "Incluye resultados medibles en tus tareas (por ejemplo: %, tiempo ahorrado, volumen gestionado o clientes atendidos)."
            )
        if not (dp.get("linkedin") or "").strip():
            final_sugerencias.append("Agregar tu enlace de LinkedIn mejora la puntuación y credibilidad del perfil ATS.")
        if not final_sugerencias:
            final_sugerencias.append("Tu currículum está bien alineado y mantiene una estructura compatible con filtros ATS.")

    return {
        "puntaje_total": int(max(0, min(100, total_score))),
        "puntaje_palabras_clave": int(kw_score),
        "puntaje_resumen": int(resumen_score),
        "puntaje_experiencia": int(exp_score),
        "puntaje_formato": int(formato_score),
        "palabras_encontradas": encontradas,
        "palabras_faltantes": faltantes,
        "palabras_objetivo": objetivo,
        "sugerencias": final_sugerencias[:6],
        "resumen_cambios": list(resumen_cambios or [])[:8],
        "usado_gemini": bool(usado_gemini),
        "nota_motor": nota_motor,
    }


def adapt_cv_to_job(
    profile: Dict[str, Any],
    titulo_puesto: str,
    empresa: str,
    descripcion: str,
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """
    Adapta únicamente el resumen, las viñetas de tareas y el orden de habilidades.
    Bloquea de forma estricta todos los datos fijos del perfil maestro.
    Devuelve: (contenido_adaptado, snapshot_antes, analisis_ats)
    """
    antes = _clean_content_snapshot(profile)
    base_keywords = extract_job_keywords(titulo_puesto, descripcion, max_keywords=22)
    api_key = get_gemini_api_key()
    model = get_gemini_model()

    if api_key:
        try:
            adapted, changes, tips, ai_keywords = _adapt_with_gemini(
                antes, titulo_puesto, empresa, descripcion, base_keywords, api_key, model
            )
            # Combinar palabras clave detectadas por Gemini y por análisis local
            merged_kw = _merge_unique_keywords(ai_keywords, base_keywords, limit=24)
            analisis = compute_ats_analysis(
                content=adapted,
                titulo_puesto=titulo_puesto,
                descripcion_puesto=descripcion,
                palabras_objetivo=merged_kw,
                sugerencias=tips,
                resumen_cambios=changes,
                usado_gemini=True,
                nota_motor=f"Adaptado con {model}. Todos tus datos fijos se mantuvieron intactos.",
            )
            return adapted, antes, analisis
        except Exception as exc:
            err_msg = _friendly_gemini_error(exc)
            adapted, changes = _adapt_local(antes, titulo_puesto, base_keywords)
            analisis = compute_ats_analysis(
                content=adapted,
                titulo_puesto=titulo_puesto,
                descripcion_puesto=descripcion,
                palabras_objetivo=base_keywords,
                resumen_cambios=changes,
                usado_gemini=False,
                nota_motor=(
                    f"Se aplicó optimización local automática porque {err_msg}. "
                    "Puedes editar manualmente cualquier sección o reintentar después."
                ),
            )
            return adapted, antes, analisis

    adapted, changes = _adapt_local(antes, titulo_puesto, base_keywords)
    analisis = compute_ats_analysis(
        content=adapted,
        titulo_puesto=titulo_puesto,
        descripcion_puesto=descripcion,
        palabras_objetivo=base_keywords,
        resumen_cambios=changes,
        usado_gemini=False,
        nota_motor=(
            "Optimizado en modo local (no hay API Key de Gemini configurada). "
            "Para reescritura avanzada con IA, agrega tu clave en Configuración."
        ),
    )
    return adapted, antes, analisis


def _clean_content_snapshot(profile: Dict[str, Any]) -> Dict[str, Any]:
    return copy.deepcopy(
        {
            "datos_personales": profile.get("datos_personales") or {},
            "resumen": profile.get("resumen") or "",
            "experiencias": profile.get("experiencias") or [],
            "educacion": profile.get("educacion") or [],
            "habilidades": profile.get("habilidades") or [],
            "certificaciones": profile.get("certificaciones") or [],
            "idiomas": profile.get("idiomas") or [],
        }
    )


def _merge_unique_keywords(first: List[str], second: List[str], limit: int = 24) -> List[str]:
    out: List[str] = []
    seen: Set[str] = set()
    for item in list(first or []) + list(second or []):
        clean = str(item).strip()
        if not clean:
            continue
        norm = strip_accents(clean).lower()
        if norm not in seen:
            seen.add(norm)
            out.append(clean)
        if len(out) >= limit:
            break
    return out


def _adapt_with_gemini(
    base: Dict[str, Any],
    titulo_puesto: str,
    empresa: str,
    descripcion: str,
    base_keywords: List[str],
    api_key: str,
    model: str,
) -> Tuple[Dict[str, Any], List[str], List[str], List[str]]:
    client = genai.Client(api_key=api_key)

    exp_payload = [
        {
            "id": exp.get("id", str(idx)),
            "empresa": exp.get("empresa", ""),
            "puesto": exp.get("puesto", ""),
            "tareas": exp.get("tareas", []),
        }
        for idx, exp in enumerate(base.get("experiencias") or [])
    ]

    prompt = f"""
Eres un especialista senior en redacción de currículums optimizados para sistemas ATS en español.

TU MISIÓN:
Adaptar el resumen profesional, las tareas/logros de cada experiencia y el orden de las habilidades del candidato para alinearlos con la vacante indicada.

REGLAS INQUEBRANTABLES DE VERACIDAD:
1. NO inventes empleos, empresas, puestos, títulos, fechas, certificaciones, herramientas ni cifras numéricas falsas.
2. Conserva la esencia real de cada tarea, pero reescríbela con verbos de acción claros, enfoque orientado a resultados y el vocabulario natural de la vacante cuando sea fiel a lo que la persona ya hizo.
3. Si la vacante pide una habilidad que NO existe en el perfil del candidato, NO la agregues como habilidad inventada; inclúyela en "sugerencias" como recomendación honesta para que el usuario decida si realmente la domina.
4. Mantén EXACTAMENTE los mismos "id" de cada experiencia recibida.
5. Responde únicamente en español profesional, natural y optimizado para lectura ATS (sin emojis, sin adornos innecesarios).

DATOS DE LA VACANTE:
- Puesto: {titulo_puesto}
- Empresa: {empresa or "No especificada"}
- Descripción:
\"\"\"
{descripcion[:14000]}
\"\"\"

Palabras clave detectadas preliminarmente: {", ".join(base_keywords)}

PERFIL ACTUAL DEL CANDIDATO (SOLO BLOQUES EDITABLES):
- Título profesional base: {base.get("datos_personales", {}).get("titulo_profesional", "")}
- Resumen actual: {base.get("resumen", "")}
- Experiencias: {json.dumps(exp_payload, ensure_ascii=False)}
- Habilidades actuales: {json.dumps(base.get("habilidades", []), ensure_ascii=False)}

Devuelve EXCLUSIVAMENTE este JSON válido:
{{
  "resumen_adaptado": "Párrafo conciso de 3 a 4 líneas alineado al puesto.",
  "experiencias_adaptadas": [
    {{
      "id": "mismo id recibido",
      "tareas": ["Tarea reescrita con verbo de acción y enfoque ATS", "..."]
    }}
  ],
  "habilidades_ordenadas": ["Habilidad más relevante primero", "..."],
  "palabras_clave_vacante": ["10 a 20 palabras clave esenciales de la vacante"],
  "resumen_cambios": ["Descripción breve y clara de cada mejora realizada"],
  "sugerencias": ["Consejos honestos sobre requisitos faltantes o métricas que convendría añadir si son reales"]
}}
""".strip()

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.25,
        ),
    )
    data = _parse_json_response(response.text)

    # Candado estricto en Python: copiamos todos los datos fijos desde el perfil maestro
    adapted = copy.deepcopy(base)
    new_resumen = str(data.get("resumen_adaptado") or "").strip()
    if new_resumen:
        adapted["resumen"] = new_resumen

    exp_map = {
        str(item.get("id")): [str(t).strip(" •-–—\t") for t in (item.get("tareas") or []) if str(t).strip()]
        for item in (data.get("experiencias_adaptadas") or [])
        if isinstance(item, dict)
    }
    for exp in adapted.get("experiencias") or []:
        eid = str(exp.get("id"))
        if eid in exp_map and exp_map[eid]:
            exp["tareas"] = exp_map[eid]

    # Para habilidades: solo permitimos reordenar/estandarizar las que ya estaban en el perfil maestro
    orig_skills = [str(s).strip() for s in (base.get("habilidades") or []) if str(s).strip()]
    orig_norm_map = {strip_accents(s).lower(): s for s in orig_skills}
    reordered: List[str] = []
    used_norms: Set[str] = set()
    for item in data.get("habilidades_ordenadas") or []:
        norm = strip_accents(str(item)).lower().strip()
        if norm in orig_norm_map and norm not in used_norms:
            reordered.append(orig_norm_map[norm])
            used_norms.add(norm)
    for norm, orig_val in orig_norm_map.items():
        if norm not in used_norms:
            reordered.append(orig_val)
    if reordered:
        adapted["habilidades"] = reordered

    changes = [str(c).strip() for c in (data.get("resumen_cambios") or []) if str(c).strip()]
    tips = [str(s).strip() for s in (data.get("sugerencias") or []) if str(s).strip()]
    ai_keywords = [str(k).strip() for k in (data.get("palabras_clave_vacante") or []) if str(k).strip()]
    return adapted, changes, tips, ai_keywords


def _adapt_local(
    base: Dict[str, Any],
    titulo_puesto: str,
    keywords: List[str],
) -> Tuple[Dict[str, Any], List[str]]:
    """Reordenamiento local honesto basado en relevancia ATS cuando no hay Gemini."""
    adapted = copy.deepcopy(base)
    changes: List[str] = []

    # Reordenar habilidades por coincidencia con las palabras clave de la vacante
    skills = list(adapted.get("habilidades") or [])
    if skills and keywords:
        scored_skills = []
        for idx, skill in enumerate(skills):
            s_norm = strip_accents(skill).lower()
            score = sum(1 for kw in keywords if _contains_keyword(s_norm, kw))
            scored_skills.append((-score, idx, skill))
        scored_skills.sort()
        new_skills = [s for _, _, s in scored_skills]
        if new_skills != skills:
            adapted["habilidades"] = new_skills
            changes.append("Se reordenaron tus habilidades para mostrar primero las más alineadas al puesto.")

    # Reordenar tareas de cada experiencia según coincidencia de palabras clave
    tasks_reordered = 0
    for exp in adapted.get("experiencias") or []:
        tareas = list(exp.get("tareas") or [])
        if len(tareas) <= 1:
            continue
        scored_tasks = []
        for idx, t in enumerate(tareas):
            t_norm = strip_accents(t).lower()
            score = sum(1 for kw in keywords if _contains_keyword(t_norm, kw))
            scored_tasks.append((-score, idx, t))
        scored_tasks.sort()
        new_tasks = [t for _, _, t in scored_tasks]
        if new_tasks != tareas:
            exp["tareas"] = new_tasks
            tasks_reordered += 1
    if tasks_reordered:
        changes.append(
            f"Se priorizaron las tareas más relevantes en {tasks_reordered} experiencia(s) para destacar primero lo que busca la vacante."
        )

    # Asegurar que el resumen exista y mencione el enfoque del puesto si el usuario ya tenía resumen
    if not (adapted.get("resumen") or "").strip() and titulo_puesto.strip():
        top_user_skills = ", ".join((adapted.get("habilidades") or [])[:4])
        if top_user_skills:
            adapted["resumen"] = (
                f"Profesional orientado al puesto de {titulo_puesto.strip()}, con experiencia comprobada "
                f"y dominio en {top_user_skills}."
            )
            changes.append("Se redactó un resumen base orientado al puesto usando únicamente tus habilidades guardadas.")

    if not changes:
        changes.append("Se conservó tu información exacta y se evaluó la coincidencia ATS contra la vacante.")

    return adapted, changes
