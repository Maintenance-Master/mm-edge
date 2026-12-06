import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

def resolve_directory(env_name: str, default: Path) -> Path:
    configured = os.environ.get(env_name)

    if not configured:
        return default.resolve()

    path = Path(configured).expanduser()

    if not path.is_absolute():
        raise ValueError(f"{env_name} must be an absolute path")

    return path.resolve()

def get_config_dir() -> Path:
    return resolve_directory("MM_EDGE_CONFIG_DIR", PROJECT_ROOT / "mm_edge" / "config")

def get_data_dir() -> Path:
    return resolve_directory("MM_EDGE_DATA_DIR", PROJECT_ROOT / "data")

def get_secrets_dir() -> Path:
    return resolve_directory("MM_EDGE_SECRETS_DIR", PROJECT_ROOT / "secrets")

def get_logs_dir() -> Path:
    return resolve_directory("MM_EDGE_LOGS_DIR", PROJECT_ROOT / "logs")

def prepare_storage_config(gateway_config: dict, data_dir: Path) -> dict:
    data_dir.mkdir(parents=True, exist_ok=True)

    config = gateway_config["storage"].copy()
    config["data_file_path"] = str(data_dir) + os.sep

    return config