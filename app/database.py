from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import oracledb

from app.config import get_oracle_config

# Retornar CLOBs directamente como cadenas str de Python (sin objetos LOB)
oracledb.defaults.fetch_lobs = False

_pool: Optional[oracledb.ConnectionPool] = None


def _build_dsn(cfg: Dict[str, Any]) -> str:
    return oracledb.makedsn(
        cfg["host"],
        int(cfg["port"]),
        service_name=cfg["service_name"],
    )


def get_pool() -> oracledb.ConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    cfg = get_oracle_config()
    if not cfg["password"]:
        raise RuntimeError(
            "Falta ORACLE_PASSWORD en el archivo local .env. "
            "Revisa .env.example para configurar la conexión a Oracle 19c."
        )
    _pool = oracledb.create_pool(
        user=cfg["user"],
        password=cfg["password"],
        dsn=_build_dsn(cfg),
        min=1,
        max=6,
        increment=1,
    )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        try:
            _pool.close(force=True)
        except Exception:
            pass
        _pool = None


def _table_exists(cur: oracledb.Cursor, table_name: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) FROM user_tables WHERE table_name = :tname",
        {"tname": table_name.upper()},
    )
    return int(cur.fetchone()[0]) > 0


def _index_exists(cur: oracledb.Cursor, index_name: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) FROM user_indexes WHERE index_name = :iname",
        {"iname": index_name.upper()},
    )
    return int(cur.fetchone()[0]) > 0


def init_db() -> None:
    """Crea de forma idempotente las tablas e índices necesarios en Oracle 19c."""
    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            if not _table_exists(cur, "MASTER_PROFILE"):
                cur.execute(
                    """
                    CREATE TABLE MASTER_PROFILE (
                        ID         NUMBER(10) NOT NULL,
                        DATA_JSON  CLOB NOT NULL CHECK (DATA_JSON IS JSON),
                        UPDATED_AT VARCHAR2(30) NOT NULL,
                        CONSTRAINT PK_MASTER_PROFILE PRIMARY KEY (ID),
                        CONSTRAINT CHK_MASTER_PROFILE_ID CHECK (ID = 1)
                    )
                    """
                )
            if not _table_exists(cur, "CV_VERSIONS"):
                cur.execute(
                    """
                    CREATE TABLE CV_VERSIONS (
                        ID                 VARCHAR2(32) NOT NULL,
                        TITULO_PUESTO      VARCHAR2(300) NOT NULL,
                        EMPRESA            VARCHAR2(250),
                        DESCRIPCION_PUESTO CLOB,
                        CONTENIDO_JSON     CLOB NOT NULL CHECK (CONTENIDO_JSON IS JSON),
                        ANTES_JSON         CLOB NOT NULL CHECK (ANTES_JSON IS JSON),
                        ANALISIS_JSON      CLOB NOT NULL CHECK (ANALISIS_JSON IS JSON),
                        PUNTAJE_ATS        NUMBER(5) DEFAULT 0 NOT NULL,
                        USADO_GEMINI       NUMBER(1) DEFAULT 0 NOT NULL,
                        CREATED_AT         VARCHAR2(30) NOT NULL,
                        UPDATED_AT         VARCHAR2(30) NOT NULL,
                        CONSTRAINT PK_CV_VERSIONS PRIMARY KEY (ID),
                        CONSTRAINT CHK_CV_USADO_GEMINI CHECK (USADO_GEMINI IN (0, 1))
                    )
                    """
                )
            if not _index_exists(cur, "IDX_CV_VERSIONS_UPDATED"):
                cur.execute(
                    "CREATE INDEX IDX_CV_VERSIONS_UPDATED ON CV_VERSIONS (UPDATED_AT DESC, CREATED_AT DESC)"
                )
        conn.commit()


def get_db_status() -> Dict[str, Any]:
    cfg = get_oracle_config()
    try:
        pool = get_pool()
        with pool.acquire() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT USER,
                           SYS_CONTEXT('USERENV', 'CON_NAME'),
                           (SELECT COUNT(*) FROM MASTER_PROFILE),
                           (SELECT COUNT(*) FROM CV_VERSIONS)
                    FROM DUAL
                    """
                )
                row = cur.fetchone()
        return {
            "conectado": True,
            "motor": "Oracle Database 19c",
            "host": cfg["host"],
            "puerto": cfg["port"],
            "instancia": row[1] or cfg["service_name"],
            "usuario": row[0] or cfg["user"],
            "perfiles": int(row[2] or 0),
            "versiones_cv": int(row[3] or 0),
        }
    except Exception as exc:
        return {
            "conectado": False,
            "motor": "Oracle Database 19c",
            "host": cfg["host"],
            "puerto": cfg["port"],
            "instancia": cfg["service_name"],
            "usuario": cfg["user"],
            "error": str(exc),
        }


def _now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _as_json(value: Any) -> Dict[str, Any]:
    """oracledb puede retornar columnas CHECK (IS JSON) ya decodificadas como dict."""
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    return json.loads(value)


def get_master_profile() -> Optional[Dict[str, Any]]:
    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DATA_JSON, UPDATED_AT FROM MASTER_PROFILE WHERE ID = 1"
            )
            row = cur.fetchone()
    if not row:
        return None
    data = _as_json(row[0])
    data["updated_at"] = row[1]
    return data


def save_master_profile(profile_dict: Dict[str, Any]) -> Dict[str, Any]:
    now = _now_iso()
    clean = dict(profile_dict)
    clean["updated_at"] = now
    payload = json.dumps(clean, ensure_ascii=False)
    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.setinputsizes(data_json=oracledb.DB_TYPE_CLOB)
            cur.execute(
                """
                MERGE INTO MASTER_PROFILE dst
                USING (SELECT 1 AS ID FROM DUAL) src
                ON (dst.ID = src.ID)
                WHEN MATCHED THEN
                    UPDATE SET dst.DATA_JSON = :data_json,
                               dst.UPDATED_AT = :updated_at
                WHEN NOT MATCHED THEN
                    INSERT (ID, DATA_JSON, UPDATED_AT)
                    VALUES (1, :data_json, :updated_at)
                """,
                {"data_json": payload, "updated_at": now},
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
    record_id: Optional[str] = None,
    created_at: Optional[str] = None,
    updated_at: Optional[str] = None,
) -> Dict[str, Any]:
    rid = (record_id or uuid.uuid4().hex[:12]).strip()
    now = _now_iso()
    c_at = created_at or now
    u_at = updated_at or now
    puntaje = int(analisis.get("puntaje_total", 0))
    usado_gemini = 1 if analisis.get("usado_gemini") else 0

    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.setinputsizes(
                descripcion_puesto=oracledb.DB_TYPE_CLOB,
                contenido_json=oracledb.DB_TYPE_CLOB,
                antes_json=oracledb.DB_TYPE_CLOB,
                analisis_json=oracledb.DB_TYPE_CLOB,
            )
            cur.execute(
                """
                MERGE INTO CV_VERSIONS dst
                USING (SELECT :id AS ID FROM DUAL) src
                ON (dst.ID = src.ID)
                WHEN MATCHED THEN
                    UPDATE SET dst.TITULO_PUESTO      = :titulo_puesto,
                               dst.EMPRESA            = :empresa,
                               dst.DESCRIPCION_PUESTO = :descripcion_puesto,
                               dst.CONTENIDO_JSON     = :contenido_json,
                               dst.ANTES_JSON         = :antes_json,
                               dst.ANALISIS_JSON      = :analisis_json,
                               dst.PUNTAJE_ATS        = :puntaje_ats,
                               dst.USADO_GEMINI       = :usado_gemini,
                               dst.UPDATED_AT         = :updated_at
                WHEN NOT MATCHED THEN
                    INSERT (
                        ID, TITULO_PUESTO, EMPRESA, DESCRIPCION_PUESTO,
                        CONTENIDO_JSON, ANTES_JSON, ANALISIS_JSON,
                        PUNTAJE_ATS, USADO_GEMINI, CREATED_AT, UPDATED_AT
                    )
                    VALUES (
                        :id, :titulo_puesto, :empresa, :descripcion_puesto,
                        :contenido_json, :antes_json, :analisis_json,
                        :puntaje_ats, :usado_gemini, :created_at, :updated_at
                    )
                """,
                {
                    "id": rid,
                    "titulo_puesto": titulo_puesto.strip()[:300],
                    "empresa": (empresa or "").strip()[:250] or None,
                    "descripcion_puesto": (descripcion_puesto or "").strip(),
                    "contenido_json": json.dumps(contenido, ensure_ascii=False),
                    "antes_json": json.dumps(antes, ensure_ascii=False),
                    "analisis_json": json.dumps(analisis, ensure_ascii=False),
                    "puntaje_ats": puntaje,
                    "usado_gemini": usado_gemini,
                    "created_at": c_at,
                    "updated_at": u_at,
                },
            )
        conn.commit()
    return get_cv_version(rid)  # type: ignore[return-value]


def list_cv_versions() -> List[Dict[str, Any]]:
    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ID, TITULO_PUESTO, EMPRESA, PUNTAJE_ATS, USADO_GEMINI,
                       ANALISIS_JSON, CREATED_AT, UPDATED_AT
                FROM CV_VERSIONS
                ORDER BY UPDATED_AT DESC, CREATED_AT DESC
                """
            )
            rows = cur.fetchall()
    items: List[Dict[str, Any]] = []
    for row in rows:
        analisis = _as_json(row[5])
        items.append(
            {
                "id": row[0],
                "titulo_puesto": row[1] or "",
                "empresa": row[2] or "",
                "puntaje_ats": int(row[3] or 0),
                "usado_gemini": bool(row[4]),
                "palabras_encontradas_total": len(analisis.get("palabras_encontradas", [])),
                "palabras_objetivo_total": len(analisis.get("palabras_objetivo", [])),
                "created_at": row[6] or "",
                "updated_at": row[7] or "",
            }
        )
    return items


def get_cv_version(record_id: str) -> Optional[Dict[str, Any]]:
    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ID, TITULO_PUESTO, EMPRESA, DESCRIPCION_PUESTO,
                       CONTENIDO_JSON, ANTES_JSON, ANALISIS_JSON,
                       PUNTAJE_ATS, USADO_GEMINI, CREATED_AT, UPDATED_AT
                FROM CV_VERSIONS
                WHERE ID = :id
                """,
                {"id": record_id},
            )
            row = cur.fetchone()
    if not row:
        return None
    return {
        "id": row[0],
        "titulo_puesto": row[1] or "",
        "empresa": row[2] or "",
        "descripcion_puesto": row[3] or "",
        "contenido": _as_json(row[4]),
        "antes": _as_json(row[5]),
        "analisis": _as_json(row[6]),
        "puntaje_ats": int(row[7] or 0),
        "usado_gemini": bool(row[8]),
        "created_at": row[9] or "",
        "updated_at": row[10] or "",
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

    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.setinputsizes(
                descripcion_puesto=oracledb.DB_TYPE_CLOB,
                contenido_json=oracledb.DB_TYPE_CLOB,
                analisis_json=oracledb.DB_TYPE_CLOB,
            )
            cur.execute(
                """
                UPDATE CV_VERSIONS
                SET TITULO_PUESTO      = :titulo_puesto,
                    EMPRESA            = :empresa,
                    DESCRIPCION_PUESTO = :descripcion_puesto,
                    CONTENIDO_JSON     = :contenido_json,
                    ANALISIS_JSON      = :analisis_json,
                    PUNTAJE_ATS        = :puntaje_ats,
                    USADO_GEMINI       = :usado_gemini,
                    UPDATED_AT         = :updated_at
                WHERE ID = :id
                """,
                {
                    "titulo_puesto": titulo_puesto.strip()[:300],
                    "empresa": (empresa or "").strip()[:250] or None,
                    "descripcion_puesto": (descripcion_puesto or "").strip(),
                    "contenido_json": json.dumps(contenido, ensure_ascii=False),
                    "analisis_json": json.dumps(analisis, ensure_ascii=False),
                    "puntaje_ats": puntaje,
                    "usado_gemini": usado_gemini,
                    "updated_at": now,
                    "id": record_id,
                },
            )
            updated_rows = cur.rowcount
        conn.commit()
    if updated_rows == 0:
        return None
    return get_cv_version(record_id)


def delete_cv_version(record_id: str) -> bool:
    pool = get_pool()
    with pool.acquire() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM CV_VERSIONS WHERE ID = :id", {"id": record_id})
            deleted = cur.rowcount
        conn.commit()
    return deleted > 0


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
