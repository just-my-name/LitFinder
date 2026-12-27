"""Local configuration (optional API keys only; never sent anywhere else)."""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

DEFAULTS = {
    "openalex_api_key": "",
    "semantic_scholar_api_key": "",
    "default_expanded": True,
    "remember_last_search": True,
    "last_search_query": "",
    "font_zoom_scale": 1.0,
    # Accent family for the whole app: blue / red / green / yellow / orange / purple.
    "theme_color": "blue",
    "sort_mode": "latest",
    "per_source_limit": 50,
    # 单次搜索总等待上限（秒）；0 = 不限时。
    "search_timeout_seconds": 120,
    # None = never saved yet -> use the source's built-in default selection.
    # A list (possibly empty) = explicit last checkbox selection.
    "selected_sources": None,
}


def _legacy_config_dir() -> Path:
    """Old per-user location (v1.9 and earlier): %APPDATA%\\LitFinder."""
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        return Path(appdata) / "LitFinder"
    return Path.home() / ".litfinder"


def _app_root() -> Path:
    """Folder that owns the portable config (exe folder or source project)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # litfinder/config.py -> LitFinder/config.json when running from source
    return Path(__file__).resolve().parent.parent


def config_dir() -> Path:
    override = os.environ.get("LITFINDER_CONFIG_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    return _app_root()


def config_file() -> Path:
    return config_dir() / "config.json"


def load_config() -> dict:
    data = dict(DEFAULTS)
    path = config_file()
    source = path
    migrating = False
    # v1.10: portable config lives beside the app.  One-time migration from
    # the old %APPDATA% file (never delete the old file).  When the env
    # override is in use (tests/advanced users) do not mix in legacy data.
    if not path.exists() and not os.environ.get("LITFINDER_CONFIG_DIR", "").strip():
        legacy = _legacy_config_dir() / "config.json"
        if legacy.exists():
            source = legacy
            migrating = True
    try:
        if source.exists():
            raw = json.loads(source.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, default in DEFAULTS.items():
                    value = raw.get(key)
                    if default is None:
                        if isinstance(value, list):
                            data[key] = [str(v) for v in value if isinstance(v, str)]
                    elif isinstance(default, bool):
                        if isinstance(value, bool):
                            data[key] = value
                    elif isinstance(default, (int, float)):
                        try:
                            number = float(value)
                            if math.isfinite(number):
                                data[key] = number
                        except (TypeError, ValueError):
                            pass
                    elif isinstance(value, str):
                        data[key] = value.strip()
    except Exception:
        pass
    if migrating:
        try:
            save_config(data)
        except Exception:
            pass  # still usable from the legacy file if the app folder is read-only
    return data


def save_config(config: dict) -> None:
    directory = config_dir()
    directory.mkdir(parents=True, exist_ok=True)
    data = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = config.get(key, default)
        if default is None:
            data[key] = [str(v) for v in value] if isinstance(value, (list, tuple)) else None
        elif isinstance(default, bool):
            data[key] = bool(value)
        elif isinstance(default, (int, float)):
            try:
                number = float(value)
                if not math.isfinite(number):
                    number = float(default)
            except (TypeError, ValueError):
                number = float(default)
            data[key] = round(number, 2)
        else:
            data[key] = str(value or "").strip()
    path = config_file()
    tmp = directory / "config.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
