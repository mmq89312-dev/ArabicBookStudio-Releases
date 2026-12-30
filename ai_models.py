# -*- coding: utf-8 -*-
"""
ArabicBookStudio v2.6.0 — Centralized AI Model Registry & Connection Tester.
Single source of truth for Gemini & Claude model selections across translation,
formatting, and OCR pipelines.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-2.5-pro",
)

CLAUDE_MODELS: tuple[str, ...] = (
    "claude-3-5-haiku-latest",
    "claude-sonnet-4-20250514",
    "claude-3-5-sonnet-latest",
)

DEFAULT_GEMINI_TRANSLATION_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_FORMATTER_MODEL = "gemini-2.5-flash"
DEFAULT_CLAUDE_TRANSLATION_MODEL = "claude-3-5-haiku-latest"
DEFAULT_CLAUDE_FORMATTER_MODEL = "claude-sonnet-4-20250514"


def _user_settings_path() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    d = base / "ArabicBookStudio"
    d.mkdir(parents=True, exist_ok=True)
    return d / "user_settings.json"


def _load_raw_settings() -> dict[str, Any]:
    p = _user_settings_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def load_model_preferences() -> dict[str, str]:
    data = _load_raw_settings()
    g_tr = str(data.get("gemini_model") or "").strip() or DEFAULT_GEMINI_TRANSLATION_MODEL
    c_tr = str(data.get("claude_model") or "").strip() or DEFAULT_CLAUDE_TRANSLATION_MODEL
    g_fmt = str(data.get("gemini_formatter_model") or "").strip() or DEFAULT_GEMINI_FORMATTER_MODEL
    c_fmt = str(data.get("claude_formatter_model") or "").strip() or DEFAULT_CLAUDE_FORMATTER_MODEL
    return {
        "gemini_model": g_tr,
        "claude_model": c_tr,
        "gemini_formatter_model": g_fmt,
        "claude_formatter_model": c_fmt,
    }


def save_model_preferences(
    gemini_model: str = "",
    claude_model: str = "",
    gemini_formatter_model: str = "",
    claude_formatter_model: str = "",
) -> dict[str, str]:
    p = _user_settings_path()
    data = _load_raw_settings()
    if gemini_model.strip():
        data["gemini_model"] = gemini_model.strip()
    if claude_model.strip():
        data["claude_model"] = claude_model.strip()
    if gemini_formatter_model.strip():
        data["gemini_formatter_model"] = gemini_formatter_model.strip()
    if claude_formatter_model.strip():
        data["claude_formatter_model"] = claude_formatter_model.strip()
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return load_model_preferences()


def get_translation_model(use_claude: bool = False) -> str:
    prefs = load_model_preferences()
    return prefs["claude_model"] if use_claude else prefs["gemini_model"]


def get_escalation_model(use_claude: bool = False) -> str:
    """Stronger reasoning model used exclusively for critical retries, poetry, and visual OCR escalation."""
    return "claude-sonnet-4-20250514" if use_claude else "gemini-2.5-pro"


def get_formatter_models(provider: str) -> list[str]:
    prefs = load_model_preferences()
    if provider == "claude":
        primary = prefs["claude_formatter_model"]
        out = [primary] + [m for m in CLAUDE_MODELS if m != primary]
        return out
    primary = prefs["gemini_formatter_model"]
    out = [primary] + [m for m in GEMINI_MODELS if m != primary]
    return out


def test_provider_connection(api_key: str, provider: str = "auto", model: str = "") -> dict[str, Any]:
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "مفتاح API فارغ."}
    prov = (provider or "auto").strip().lower()
    if prov == "auto":
        prov = "claude" if key.startswith("sk-ant-") else "gemini"
    from translation_studio.api_client import test_claude_api_key, test_gemini_api_key
    if prov == "claude":
        mdl = model.strip() or get_translation_model(use_claude=True)
        res = test_claude_api_key(key, model=mdl)
    else:
        mdl = model.strip() or get_translation_model(use_claude=False)
        res = test_gemini_api_key(key, model=mdl)
    res["provider"] = prov
    res["model"] = mdl
    return res
