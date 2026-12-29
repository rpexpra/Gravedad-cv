r"""
Migración idempotente única desde SQLite (data/newton.db) hacia Oracle Database 19c (ORCLPDB1).
Ejecutar con: .\.venv\Scripts\python.exe migrate_sqlite_to_oracle.py
"""
from __future__ import annotations

import json
import sqlite3

from app import database
from app.config import SQLITE_BACKUP_PATH


def migrate() -> None:
    database.init_db()

    if not SQLITE_BACKUP_PATH.exists():
        print("No se encontró data/newton.db; no hay datos previos que migrar.")
        return

    conn_sq = sqlite3.connect(SQLITE_BACKUP_PATH)
    conn_sq.row_factory = sqlite3.Row
    try:
        prof_row = conn_sq.execute(
            "SELECT data_json, updated_at FROM master_profile WHERE id = 1"
        ).fetchone()
        if prof_row:
            prof = json.loads(prof_row["data_json"])
            database.save_master_profile(prof)
            print("Perfil maestro migrado a Oracle 19c.")
        else:
            print("Sin perfil maestro en SQLite.")

        rows = conn_sq.execute(
            """
            SELECT id, titulo_puesto, empresa, descripcion_puesto,
                   contenido_json, antes_json, analisis_json,
                   created_at, updated_at
            FROM cv_versions
            ORDER BY created_at ASC
            """
        ).fetchall()
        migrated = 0
        for row in rows:
            database.create_cv_version(
                record_id=row["id"],
                titulo_puesto=row["titulo_puesto"],
                empresa=row["empresa"] or "",
                descripcion_puesto=row["descripcion_puesto"] or "",
                contenido=json.loads(row["contenido_json"]),
                antes=json.loads(row["antes_json"]),
                analisis=json.loads(row["analisis_json"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            migrated += 1
        print(f"Versiones de CV migradas/actualizadas en Oracle 19c: {migrated}")
    finally:
        conn_sq.close()
        database.close_pool()

    status = database.get_db_status()
    print("Estado final Oracle:", status)


if __name__ == "__main__":
    migrate()
