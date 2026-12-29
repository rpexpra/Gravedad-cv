from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.config import DB_PATH


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS master_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                data_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cv_versions (
                id TEXT PRIMARY KEY,
                titulo_puesto TEXT NOT NULL,
                empresa TEXT NOT NULL DEFAULT '',
                descripcion_puesto TEXT NOT NULL,
                contenido_json TEXT NOT NULL,
                antes_json TEXT NOT NULL,
                analisis_json TEXT NOT NULL,
                puntaje_ats INTEGER NOT NULL DEFAULT 0,
                usado_gemini INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_master_profile() -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT data_json, updated_at FROM master_profile WHERE id = 1"
        ).fetchone()
    if not row:
        return None
    data = json.loads(row["data_json"])
    data["updated_at"] = row["updated_at"]
    return data


def save_master_profile(profile_dict: Dict[str, Any]) -> Dict[str, Any]:
    now = _now_iso()
    clean = dict(profile_dict)
    clean["updated_at"] = now
    payload = json.dumps(clean, ensure_ascii=False)
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO master_profile (id, data_json, updated_at)
            VALUES (1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                data_json = excluded.data_json,
                updated_at = excluded.updated_at
            """,
            (payload, now),
        )
        conn.commit()
    return clean


def create_cv_version(
    titulo_puesto: str,
    empresa: str,
    descripcion_puesto: str,
    contenido: Dict[str, Any],
    antes: Dict[str, Any],
    analisis: Dict[str, Any],
) -> Dict[str, Any]:
    record_id = uuid.uuid4().hex[:12]
    now = _now_iso()
    puntaje = int(analisis.get("puntaje_total", 0))
    usado_gemini = 1 if analisis.get("usado_gemini") else 0
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO cv_versions (
                id, titulo_puesto, empresa, descripcion_puesto,
                contenido_json, antes_json, analisis_json,
                puntaje_ats, usado_gemini, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                titulo_puesto.strip(),
                empresa.strip(),
                descripcion_puesto.strip(),
                json.dumps(contenido, ensure_ascii=False),
                json.dumps(antes, ensure_ascii=False),
                json.dumps(analisis, ensure_ascii=False),
                puntaje,
                usado_gemini,
                now,
                now,
            ),
        )
        conn.commit()
    return get_cv_version(record_id)  # type: ignore[return-value]


def list_cv_versions() -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT id, titulo_puesto, empresa, puntaje_ats, usado_gemini,
                   analisis_json, created_at, updated_at
            FROM cv_versions
            ORDER BY updated_at DESC, created_at DESC
            """
        ).fetchall()
    items: List[Dict[str, Any]] = []
    for row in rows:
        analisis = json.loads(row["analisis_json"])
        items.append(
            {
                "id": row["id"],
                "titulo_puesto": row["titulo_puesto"],
                "empresa": row["empresa"],
                "puntaje_ats": row["puntaje_ats"],
                "usado_gemini": bool(row["usado_gemini"]),
                "palabras_encontradas_total": len(analisis.get("palabras_encontradas", [])),
                "palabras_objetivo_total": len(analisis.get("palabras_objetivo", [])),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        )
    return items


def get_cv_version(record_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM cv_versions WHERE id = ?",
            (record_id,),
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "titulo_puesto": row["titulo_puesto"],
        "empresa": row["empresa"],
        "descripcion_puesto": row["descripcion_puesto"],
        "contenido": json.loads(row["contenido_json"]),
        "antes": json.loads(row["antes_json"]),
        "analisis": json.loads(row["analisis_json"]),
        "puntaje_ats": row["puntaje_ats"],
        "usado_gemini": bool(row["usado_gemini"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def update_cv_version(
    record_id: str,
    titulo_puesto: str,
    empresa: str,
    descripcion_puesto: str,
    contenido: Dict[str, Any],
    analisis: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    now = _now_iso()
    puntaje = int(analisis.get("puntaje_total", 0))
    usado_gemini = 1 if analisis.get("usado_gemini") else 0
    with _connect() as conn:
        cur = conn.execute(
            """
            UPDATE cv_versions
            SET titulo_puesto = ?,
                empresa = ?,
                descripcion_puesto = ?,
                contenido_json = ?,
                analisis_json = ?,
                puntaje_ats = ?,
                usado_gemini = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                titulo_puesto.strip(),
                empresa.strip(),
                descripcion_puesto.strip(),
                json.dumps(contenido, ensure_ascii=False),
                json.dumps(analisis, ensure_ascii=False),
                puntaje,
                usado_gemini,
                now,
                record_id,
            ),
        )
        conn.commit()
    if cur.rowcount == 0:
        return None
    return get_cv_version(record_id)


def delete_cv_version(record_id: str) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM cv_versions WHERE id = ?", (record_id,))
        conn.commit()
    return cur.rowcount > 0


def get_dashboard_stats() -> Dict[str, Any]:
    profile = get_master_profile()
    versions = list_cv_versions()
    total_cvs = len(versions)
    avg_ats = round(sum(v["puntaje_ats"] for v in versions) / total_cvs) if total_cvs else 0
    best_ats = max((v["puntaje_ats"] for v in versions), default=0)
    total_skills = len(profile.get("habilidades", [])) if profile else 0
    total_exp = len(profile.get("experiencias", [])) if profile else 0

    trend = list(reversed(versions[:10]))
    return {
        "tiene_perfil": profile is not None,
        "total_cvs": total_cvs,
        "promedio_ats": avg_ats,
        "mejor_ats": best_ats,
        "total_habilidades": total_skills,
        "total_experiencias": total_exp,
        "tendencia_ats": [
            {
                "id": v["id"],
                "etiqueta": (v["empresa"] or v["titulo_puesto"])[:18],
                "puesto": v["titulo_puesto"],
                "puntaje": v["puntaje_ats"],
                "fecha": v["created_at"][:10],
            }
            for v in trend
        ],
        "recientes": versions[:6],
    }
