# -*- coding: utf-8 -*-
"""
ArabicBookStudio V50.7 — Automatic Windows Desktop Shortcut Creator
Works on any Windows 10/11 PC (supports standard Desktop & OneDrive Desktop).
"""
from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path


def _get_desktop_dir() -> Path:
    try:
        ps = "[Environment]::GetFolderPath('Desktop')"
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        if out and Path(out).exists():
            return Path(out)
    except Exception:
        pass
    for candidate in (Path.home() / "OneDrive" / "Desktop", Path.home() / "Desktop"):
        if candidate.exists():
            return candidate
    return Path.home() / "Desktop"


def _find_launch_target(app_dir: Path) -> tuple[str, str, str]:
    """Returns (target_path, arguments, icon_path) dynamically for any Windows installation."""
    parent = app_dir.parent

    # 1) Look for icon (.ico)
    icon_path = ""
    for folder in (app_dir, parent, app_dir / "assets", parent / "assets"):
        if folder.exists():
            icos = list(folder.glob("*.ico"))
            if icos:
                icon_path = str(icos[0])
                break

    # 2) Prefer packaged EXE if present
    for folder in (parent, app_dir):
        for name in ("ArabicBookStudio.exe", "HeritageBookConverter.exe"):
            exe = folder / name
            if exe.exists():
                return str(exe), "", icon_path or str(exe)

    # 3) Fallback to GUI entry script launched via pythonw.exe (no console window)
    gui_entry = None
    for name in ("heritage_book_converter.py", "main.py", "app.py", "gui.py"):
        if (app_dir / name).exists():
            gui_entry = app_dir / name
            break
    if gui_entry is None:
        for p in sorted(app_dir.glob("*.py")):
            if p.name.startswith(("epub_", "docx_", "ai_", "golden_", "ui_", "windows_", "settings_")):
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            if any(k in txt for k in (".mainloop(", "QApplication", "customtkinter", "tkinter")):
                gui_entry = p
                break

    # Find pythonw.exe
    pyw_candidates = [
        parent / "python" / "pythonw.exe",
        Path(sys.executable).with_name("pythonw.exe"),
        Path(sys.executable),
    ]
    pyw = next((str(c) for c in pyw_candidates if c.exists()), sys.executable)
    args = f'"{gui_entry}"' if gui_entry else ""
    return pyw, args, icon_path


def ensure_desktop_shortcut(force: bool = False) -> Path | None:
    if os.name != "nt":
        return None
    app_dir = Path(__file__).resolve().parent
    desktop = _get_desktop_dir()
    lnk_path = desktop / "ArabicBookStudio.lnk"

    if lnk_path.exists() and not force:
        return lnk_path

    target, args, icon_path = _find_launch_target(app_dir)
    if not target:
        return None

    def _ps_esc(s: str) -> str:
        return s.replace("'", "''")

    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{_ps_esc(str(lnk_path))}'); "
        f"$sc.TargetPath = '{_ps_esc(target)}'; "
        f"$sc.Arguments = '{_ps_esc(args)}'; "
        f"$sc.WorkingDirectory = '{_ps_esc(str(app_dir))}'; "
        "$sc.Description = 'ArabicBookStudio - Arabic Book & EPUB3 Studio'; "
    )
    if icon_path:
        ps_script += f"$sc.IconLocation = '{_ps_esc(icon_path)},0'; "
    ps_script += "$sc.Save();"

    encoded = base64.b64encode(ps_script.encode("utf-16le")).decode("ascii")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-EncodedCommand", encoded],
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return lnk_path
    except Exception as e:
        print("[V50_SHORTCUT_WARN]", e)
        return None


if __name__ == "__main__":
    res = ensure_desktop_shortcut(force=True)
    print("DESKTOP_SHORTCUT_OK:", res)
