# -*- coding: utf-8 -*-
import json, os
from pathlib import Path

def get_current_theme():
    """يقرأ الثيم الحالي (light/dark) ولون الخلفية المخصّص من إعدادات البرنامج."""
    search_dirs = [
        Path(os.environ.get("APPDATA", "")) / "ArabicBookStudio",
        Path(os.environ.get("LOCALAPPDATA", "")) / "ArabicBookStudio",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ArabicBookStudio" / "app",
    ]
    for d in search_dirs:
        if not d.is_dir():
            continue
        for fn in ("settings.json", "user_settings.json", "config.json"):
            fp = d / fn
            if not fp.is_file():
                continue
            try:
                data = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if isinstance(data, dict) and ("ui_theme" in data or "ui_bg" in data):
                return str(data.get("ui_theme", "dark")).lower(), str(data.get("ui_bg", "")).strip()
    return "dark", ""

def get_palette(mode=None, custom_bg=""):
    """يرجع لوحة الألوان الكاملة للوضع الفاتح أو الداكن."""
    if mode is None:
        mode, custom_bg = get_current_theme()
    is_dark = (mode == "dark")
    if is_dark:
        bg = custom_bg if custom_bg else "#141917"
        return {
            "mode": "dark",
            "bg": bg,
            "card": "#1b221f",
            "header": "#12382c",
            "accent": "#c8a246",
            "btn": "#1f5f4b",
            "btn_hover": "#297a61",
            "text": "#eef4f0",
            "muted": "#b7d0c3",
            "entry": "#111614",
            "border": "#2b3832",
            "bar_track": "#0e1310",
        }
    else:
        bg = custom_bg if custom_bg else "#f4f6f5"
        return {
            "mode": "light",
            "bg": bg,
            "card": "#ffffff",
            "header": "#144234",
            "accent": "#b8902e",
            "btn": "#1f5f4b",
            "btn_hover": "#164637",
            "text": "#1b2420",
            "muted": "#4b5c54",
            "entry": "#f8faf9",
            "border": "#cfd9d3",
            "bar_track": "#dce3df",
        }

def build_css_override(mode=None, custom_bg=""):
    p = get_palette(mode, custom_bg)
    return f"""
<style id="abs-theme-sync">
:root {{
  --bg: {p['bg']};
  --card: {p['card']};
  --header: {p['header']};
  --accent: {p['accent']};
  --text: {p['text']};
  --muted: {p['muted']};
  --border: {p['border']};
}}
body {{ background: {p['bg']} !important; color: {p['text']} !important; }}
.topbar, header, .toolbar {{ background: {p['header']} !important; color: #ffffff !important; border-bottom: 2px solid {p['accent']} !important; }}
.panel, .card, .sidebar, .editor-pane {{ background: {p['card']} !important; color: {p['text']} !important; border-color: {p['border']} !important; }}
</style>
"""
