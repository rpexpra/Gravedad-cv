from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

import oracledb  # noqa: E402

from app.config import get_oracle_config  # noqa: E402
from app.database import (  # noqa: E402
    _as_json,
    close_pool,
    get_db_status,
    get_pool,
    init_db,
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch_all_tables(cur: oracledb.Cursor) -> List[str]:
    cur.execute("SELECT table_name FROM user_tables ORDER BY table_name")
    return [str(r[0]) for r in cur.fetchall()]


def _export_master_profile(cur: oracledb.Cursor) -> List[Dict[str, Any]]:
    cur.execute(
        "SELECT ID, DATA_JSON, UPDATED_AT FROM MASTER_PROFILE ORDER BY ID"
    )
    rows: List[Dict[str, Any]] = []
    for row in cur.fetchall():
        rows.append(
            {
                "id": int(row[0]),
                "data": _as_json(row[1]),
                "updated_at": row[2] or "",
            }
        )
    return rows


def _export_cv_versions(cur: oracledb.Cursor) -> List[Dict[str, Any]]:
    cur.execute(
        """
        SELECT ID, TITULO_PUESTO, EMPRESA, DESCRIPCION_PUESTO,
               CONTENIDO_JSON, ANTES_JSON, ANALISIS_JSON,
               PUNTAJE_ATS, USADO_GEMINI, CREATED_AT, UPDATED_AT
        FROM CV_VERSIONS
        ORDER BY CREATED_AT ASC, ID ASC
        """
    )
    rows: List[Dict[str, Any]] = []
    for row in cur.fetchall():
        rows.append(
            {
                "id": str(row[0]),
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
        )
    return rows


def cmd_backup(args: argparse.Namespace) -> int:
    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    cfg = get_oracle_config()
    pool = get_pool()
    try:
        with pool.acquire() as conn:
            with conn.cursor() as cur:
                tables = _fetch_all_tables(cur)
                cur.execute("SELECT USER, SYS_CONTEXT('USERENV', 'CON_NAME') FROM DUAL")
                ctx = cur.fetchone()
                db_user = str(ctx[0] or cfg["user"])
                con_name = str(ctx[1] or cfg["service_name"])

                master_rows = _export_master_profile(cur) if "MASTER_PROFILE" in tables else []
                cv_rows = _export_cv_versions(cur) if "CV_VERSIONS" in tables else []

        extra_tables = [t for t in tables if t not in {"MASTER_PROFILE", "CV_VERSIONS"}]
        dump: Dict[str, Any] = {
            "format_version": "1.0",
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "source": {
                "motor": "Oracle Database 19c",
                "host": cfg["host"],
                "port": int(cfg["port"]),
                "service_name": cfg["service_name"],
                "instancia": con_name,
                "schema_user": db_user,
                "tables": tables,
                "extra_tables_not_exported": extra_tables,
            },
            "git": {
                "tag": args.tag or "",
                "commit": args.commit or "",
            },
            "counts": {
                "master_profile": len(master_rows),
                "cv_versions": len(cv_rows),
            },
            "data": {
                "MASTER_PROFILE": master_rows,
                "CV_VERSIONS": cv_rows,
            },
        }

        output_path.write_text(
            json.dumps(dump, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Verificación inmediata de lectura e integridad JSON
        size_bytes = output_path.stat().st_size
        if size_bytes <= 0:
            raise RuntimeError("El archivo de respaldo JSON quedó vacío.")

        loaded = json.loads(output_path.read_text(encoding="utf-8"))
        loaded_mp = len(loaded["data"]["MASTER_PROFILE"])
        loaded_cv = len(loaded["data"]["CV_VERSIONS"])
        if loaded_mp != len(master_rows) or loaded_cv != len(cv_rows):
            raise RuntimeError("Discrepancia en conteos al releer el respaldo JSON.")

        result = {
            "ok": True,
            "action": "backup",
            "output_file": str(output_path),
            "size_bytes": size_bytes,
            "sha256": _sha256_file(output_path),
            "schema_user": db_user,
            "instancia": con_name,
            "tables": tables,
            "extra_tables_not_exported": extra_tables,
            "counts": {
                "master_profile": loaded_mp,
                "cv_versions": loaded_cv,
            },
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        close_pool()


def cmd_restore(args: argparse.Namespace) -> int:
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"No existe el archivo de respaldo: {input_path}")

    dump = json.loads(input_path.read_text(encoding="utf-8"))
    data = dump.get("data") or {}
    master_rows: List[Dict[str, Any]] = data.get("MASTER_PROFILE") or []
    cv_rows: List[Dict[str, Any]] = data.get("CV_VERSIONS") or []

    init_db()
    pool = get_pool()
    try:
        mp_restored = 0
        cv_restored = 0
        cv_pruned = 0

        with pool.acquire() as conn:
            with conn.cursor() as cur:
                for row in master_rows:
                    rid = int(row.get("id", 1))
                    updated_at = str(row.get("updated_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                    payload = json.dumps(row.get("data") or {}, ensure_ascii=False)
                    cur.setinputsizes(data_json=oracledb.DB_TYPE_CLOB)
                    cur.execute(
                        """
                        MERGE INTO MASTER_PROFILE dst
                        USING (SELECT :id AS ID FROM DUAL) src
                        ON (dst.ID = src.ID)
                        WHEN MATCHED THEN
                            UPDATE SET dst.DATA_JSON = :data_json,
                                       dst.UPDATED_AT = :updated_at
                        WHEN NOT MATCHED THEN
                            INSERT (ID, DATA_JSON, UPDATED_AT)
                            VALUES (:id, :data_json, :updated_at)
                        """,
                        {
                            "id": rid,
                            "data_json": payload,
                            "updated_at": updated_at,
                        },
                    )
                    mp_restored += 1

                dump_ids: List[str] = []
                for row in cv_rows:
                    rid = str(row["id"]).strip()
                    dump_ids.append(rid)
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    c_at = str(row.get("created_at") or now_str)
                    u_at = str(row.get("updated_at") or c_at)
                    puntaje = int(row.get("puntaje_ats", 0))
                    usado_gemini = 1 if row.get("usado_gemini") else 0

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
                                       dst.CREATED_AT         = :created_at,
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
                            "titulo_puesto": str(row.get("titulo_puesto") or "").strip()[:300],
                            "empresa": str(row.get("empresa") or "").strip()[:250] or None,
                            "descripcion_puesto": str(row.get("descripcion_puesto") or ""),
                            "contenido_json": json.dumps(row.get("contenido") or {}, ensure_ascii=False),
                            "antes_json": json.dumps(row.get("antes") or {}, ensure_ascii=False),
                            "analisis_json": json.dumps(row.get("analisis") or {}, ensure_ascii=False),
                            "puntaje_ats": puntaje,
                            "usado_gemini": usado_gemini,
                            "created_at": c_at,
                            "updated_at": u_at,
                        },
                    )
                    cv_restored += 1

                if args.prune:
                    if dump_ids:
                        bind_names = [f"id_{i}" for i in range(len(dump_ids))]
                        bind_map = {f"id_{i}": val for i, val in enumerate(dump_ids)}
                        in_clause = ", ".join(f":{n}" for n in bind_names)
                        cur.execute(
                            f"DELETE FROM CV_VERSIONS WHERE ID NOT IN ({in_clause})",
                            bind_map,
                        )
                        cv_pruned = cur.rowcount or 0
                    else:
                        cur.execute("DELETE FROM CV_VERSIONS")
                        cv_pruned = cur.rowcount or 0

            conn.commit()

            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM MASTER_PROFILE")
                final_mp = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM CV_VERSIONS")
                final_cv = int(cur.fetchone()[0])

        result = {
            "ok": True,
            "action": "restore",
            "input_file": str(input_path),
            "prune": bool(args.prune),
            "restored": {
                "master_profile": mp_restored,
                "cv_versions": cv_restored,
                "cv_versions_pruned": cv_pruned,
            },
            "final_counts_in_oracle": {
                "master_profile": final_mp,
                "cv_versions": final_cv,
            },
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        close_pool()


def cmd_verify(args: argparse.Namespace) -> int:
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        raise FileNotFoundError(f"No existe el archivo de respaldo: {input_path}")
    size_bytes = input_path.stat().st_size
    if size_bytes <= 0:
        raise RuntimeError("El archivo de respaldo JSON está vacío.")

    dump = json.loads(input_path.read_text(encoding="utf-8"))
    mp_rows = (dump.get("data") or {}).get("MASTER_PROFILE") or []
    cv_rows = (dump.get("data") or {}).get("CV_VERSIONS") or []
    cv_ids_dump = sorted(str(r["id"]) for r in cv_rows)

    pool = get_pool()
    try:
        with pool.acquire() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM MASTER_PROFILE")
                oracle_mp = int(cur.fetchone()[0])
                cur.execute("SELECT ID FROM CV_VERSIONS ORDER BY ID")
                oracle_cv_ids = sorted(str(r[0]) for r in cur.fetchall())
                tables = _fetch_all_tables(cur)

        matches_mp = len(mp_rows) == oracle_mp
        matches_cv = len(cv_rows) == len(oracle_cv_ids) and cv_ids_dump == oracle_cv_ids

        result = {
            "ok": bool(matches_mp and matches_cv),
            "action": "verify",
            "input_file": str(input_path),
            "size_bytes": size_bytes,
            "sha256": _sha256_file(input_path),
            "oracle_tables": tables,
            "dump_counts": {
                "master_profile": len(mp_rows),
                "cv_versions": len(cv_rows),
            },
            "oracle_counts": {
                "master_profile": oracle_mp,
                "cv_versions": len(oracle_cv_ids),
            },
            "counts_match": {
                "master_profile": matches_mp,
                "cv_versions_and_ids": matches_cv,
            },
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    finally:
        close_pool()


def cmd_status(_args: argparse.Namespace) -> int:
    status = get_db_status()
    tables: List[str] = []
    if status.get("conectado"):
        pool = get_pool()
        with pool.acquire() as conn:
            with conn.cursor() as cur:
                tables = _fetch_all_tables(cur)
        status["tablas"] = tables
    close_pool()
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if status.get("conectado") else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Herramienta de respaldo y restauración JSON idempotente para Oracle 19c (NEWTON_ATS)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_bak = sub.add_parser("backup", help="Exporta MASTER_PROFILE y CV_VERSIONS a JSON.")
    p_bak.add_argument("--output", required=True, help="Ruta destino del archivo JSON.")
    p_bak.add_argument("--tag", default="", help="Etiqueta Git asociada.")
    p_bak.add_argument("--commit", default="", help="Hash de commit Git asociado.")
    p_bak.set_defaults(func=cmd_backup)

    p_res = sub.add_parser("restore", help="Restaura MASTER_PROFILE y CV_VERSIONS desde JSON.")
    p_res.add_argument("--input", required=True, help="Ruta al archivo JSON de respaldo.")
    p_res.add_argument(
        "--prune",
        action="store_true",
        help="Elimina versiones de CV que no existan en el respaldo (rollback exacto).",
    )
    p_res.set_defaults(func=cmd_restore)

    p_ver = sub.add_parser("verify", help="Verifica integridad del JSON y compara conteos/IDs con Oracle.")
    p_ver.add_argument("--input", required=True, help="Ruta al archivo JSON de respaldo.")
    p_ver.set_defaults(func=cmd_verify)

    p_st = sub.add_parser("status", help="Muestra estado de conexión Oracle y tablas del esquema.")
    p_st.set_defaults(func=cmd_status)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
