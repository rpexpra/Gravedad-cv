from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = DATA_DIR / "config.json"
SQLITE_BACKUP_PATH = DATA_DIR / "newton.db"
ENV_PATH = BASE_DIR / ".env"

DEFAULT_MODEL = "gemini-3.5-flash"

AVAILABLE_MODELS = [
    {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash (Recomendado - rápido y verificado)"},
    {"id": "gemini-3.5-flash-lite", "label": "Gemini 3.5 Flash Lite (Más ligero y económico)"},
    {"id": "gemini-3.6-flash", "label": "Gemini 3.6 Flash"},
    {"id": "gemini-3.7-flash", "label": "Gemini 3.7 Flash"},
    {"id": "gemini-3.8-flash", "label": "Gemini 3.8 Flash"},
]


def _read_config_file() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _write_config_file(data: Dict[str, Any]) -> None:
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_local_env() -> Dict[str, str]:
    if not ENV_PATH.exists():
        return {}
    raw = dotenv_values(ENV_PATH)
    return {k: (v or "").strip() for k, v in raw.items() if k}


def get_oracle_config() -> Dict[str, Any]:
    """
    Obtiene los parámetros de conexión a Oracle 19c únicamente desde el archivo .env local.
    """
    env = _read_local_env()
    host = env.get("ORACLE_HOST") or "localhost"
    port_raw = env.get("ORACLE_PORT") or "1521"
    service = env.get("ORACLE_SERVICE") or "ORCLPDB1"
    user = env.get("ORACLE_USER") or "NEWTON_ATS"
    password = env.get("ORACLE_PASSWORD") or ""
    return {
        "host": host,
        "port": int(port_raw),
        "service_name": service,
        "user": user,
        "password": password,
    }


def get_gemini_api_key() -> str:
    """
    Lee únicamente la API Key guardada localmente en Newton (data/config.json o .env local).
    No toma variables globales del sistema para garantizar aislamiento total.
    """
    cfg = _read_config_file()
    key = (cfg.get("gemini_api_key") or "").strip()
    if key:
        return key
    local_env = _read_local_env()
    return (local_env.get("GEMINI_API_KEY") or "").strip()


def get_gemini_model() -> str:
    cfg = _read_config_file()
    model = (cfg.get("gemini_model") or "").strip()
    return model or DEFAULT_MODEL


def save_settings(
    gemini_api_key: str | None = None,
    gemini_model: str | None = None,
    clear_api_key: bool = False,
) -> Dict[str, Any]:
    cfg = _read_config_file()
    if clear_api_key:
        cfg["gemini_api_key"] = ""
    elif gemini_api_key is not None and gemini_api_key.strip():
        cfg["gemini_api_key"] = gemini_api_key.strip()

    if gemini_model is not None and gemini_model.strip():
        cfg["gemini_model"] = gemini_model.strip()

    _write_config_file(cfg)
    return get_public_settings()


def mask_api_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:4]}{'•' * min(16, len(key) - 8)}{key[-4:]}"


def get_public_settings() -> Dict[str, Any]:
    key = get_gemini_api_key()
    return {
        "api_key_configurada": bool(key),
        "api_key_enmascarada": mask_api_key(key),
        "modelo_actual": get_gemini_model(),
        "modelos_disponibles": AVAILABLE_MODELS,
    }
