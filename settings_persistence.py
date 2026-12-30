# -*- coding: utf-8 -*-
"""
ArabicBookStudio V50.7 — Persistent User Settings Manager
Saves all app & GUI settings in %APPDATA%\\ArabicBookStudio/user_settings.json
so they persist across restarts, updates, and work on any Windows machine.
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
from pathlib import Path
from typing import Any


def get_settings_dir() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    d = base / "ArabicBookStudio"
    d.mkdir(parents=True, exist_ok=True)
    return d


SETTINGS_FILE = get_settings_dir() / "user_settings.json"
APP_DIR = Path(__file__).resolve().parent


def load_settings() -> dict[str, Any]:
    if SETTINGS_FILE.exists():
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"ui_state": {}, "window_geometry": "", "config_mirror": {}}


def save_settings(data: dict[str, Any]) -> None:
    try:
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(SETTINGS_FILE)
    except Exception as e:
        print("[V50_SETTINGS_SAVE_WARN]", e)


def sync_local_configs(direction: str = "restore") -> None:
    """Keeps local config.json / settings.json backed up in %APPDATA% across updates."""
    backup_dir = get_settings_dir() / "config_backup"
    backup_dir.mkdir(exist_ok=True)
    for fname in ("config.json", "settings.json", ".env"):
        local_f = APP_DIR / fname
        bkp_f = backup_dir / fname
        try:
            if direction == "restore":
                if not local_f.exists() and bkp_f.exists():
                    shutil.copy2(bkp_f, local_f)
                elif local_f.exists():
                    shutil.copy2(local_f, bkp_f)
            elif direction == "backup" and local_f.exists():
                shutil.copy2(local_f, bkp_f)
        except Exception:
            pass


def _iter_tk_widgets(widget, path="root"):
    yield path, widget
    try:
        children = widget.winfo_children()
    except Exception:
        return
    counts: dict[str, int] = {}
    for ch in children:
        cname = type(ch).__name__
        idx = counts.get(cname, 0)
        counts[cname] = idx + 1
        yield from _iter_tk_widgets(ch, f"{path}.{cname}_{idx}")


def _capture_tk_state(root) -> dict[str, Any]:
    state: dict[str, Any] = {}
    for wpath, w in _iter_tk_widgets(root):
        cname = type(w).__name__
        try:
            if cname in ("Entry", "CTkEntry", "Spinbox", "Combobox", "CTkComboBox", "CTkOptionMenu"):
                val = w.get()
                if isinstance(val, (str, int, float)):
                    state[wpath] = {"type": cname, "val": val}
            elif cname in ("CTkCheckBox", "CTkSwitch"):
                state[wpath] = {"type": cname, "val": bool(w.get())}
            elif cname == "Checkbutton":
                vname = str(w.cget("variable"))
                if vname:
                    state[wpath] = {"type": cname, "val": str(root.getvar(vname))}
        except Exception:
            continue
    return state


def _restore_tk_state(root, saved_state: dict[str, Any]) -> None:
    if not saved_state:
        return
    for wpath, w in _iter_tk_widgets(root):
        item = saved_state.get(wpath)
        if not item:
            continue
        cname = type(w).__name__
        if item.get("type") != cname:
            continue
        val = item.get("val")
        try:
            if cname in ("Entry", "CTkEntry"):
                cur = w.get()
                if val and (not cur or cur != val):
                    w.delete(0, "end")
                    w.insert(0, str(val))
            elif cname in ("Combobox", "CTkComboBox", "CTkOptionMenu"):
                if val:
                    w.set(str(val))
            elif cname in ("CTkCheckBox", "CTkSwitch"):
                if bool(val):
                    w.select()
                else:
                    w.deselect()
            elif cname == "Checkbutton":
                vname = str(w.cget("variable"))
                if vname:
                    root.setvar(vname, val)
        except Exception:
            continue


def attach_tk_persistence(root) -> None:
    if getattr(root, "_v50_persist_attached", False):
        return
    root._v50_persist_attached = True
    sync_local_configs("restore")
    data = load_settings()

    def _do_restore():
        try:
            geom = data.get("window_geometry", "")
            if geom and "x" in geom:
                root.geometry(geom)
        except Exception:
            pass
        _restore_tk_state(root, data.get("ui_state", {}))

    def _do_save():
        try:
            cur_data = load_settings()
            cur_data["ui_state"] = _capture_tk_state(root)
            try:
                cur_data["window_geometry"] = root.geometry()
            except Exception:
                pass
            save_settings(cur_data)
            sync_local_configs("backup")
        except Exception:
            pass

    def _periodic_save():
        _do_save()
        try:
            root.after(15000, _periodic_save)
        except Exception:
            pass

    # Restore slightly after startup so all widgets finish initializing
    try:
        root.after(300, _do_restore)
        root.after(15000, _periodic_save)
    except Exception:
        pass

    # Save cleanly on window close
    try:
        orig_close = root.protocol("WM_DELETE_WINDOW")
        def _on_close():
            _do_save()
            if callable(orig_close):
                orig_close()
            else:
                root.destroy()
        root.protocol("WM_DELETE_WINDOW", _on_close)
    except Exception:
        pass
    atexit.register(_do_save)


def attach_qt_persistence(app) -> None:
    if getattr(app, "_v50_persist_attached", False):
        return
    app._v50_persist_attached = True
    sync_local_configs("restore")

    def _save_qt():
        try:
            cur_data = load_settings()
            ui_state = {}
            for wi, win in enumerate(app.topLevelWidgets()):
                for idx, child in enumerate(win.findChildren(object)):
                    cname = type(child).__name__
                    key = f"w{wi}.{cname}_{idx}"
                    if cname == "QLineEdit":
                        ui_state[key] = {"type": cname, "val": child.text()}
                    elif cname == "QCheckBox":
                        ui_state[key] = {"type": cname, "val": bool(child.isChecked())}
                    elif cname == "QComboBox":
                        ui_state[key] = {"type": cname, "val": child.currentText()}
            cur_data["ui_state"] = ui_state
            save_settings(cur_data)
            sync_local_configs("backup")
        except Exception:
            pass

    def _restore_qt():
        saved = load_settings().get("ui_state", {})
        if not saved:
            return
        for wi, win in enumerate(app.topLevelWidgets()):
            for idx, child in enumerate(win.findChildren(object)):
                cname = type(child).__name__
                item = saved.get(f"w{wi}.{cname}_{idx}")
                if not item or item.get("type") != cname:
                    continue
                val = item.get("val")
                try:
                    if cname == "QLineEdit" and val:
                        child.setText(str(val))
                    elif cname == "QCheckBox":
                        child.setChecked(bool(val))
                    elif cname == "QComboBox" and val:
                        child.setCurrentText(str(val))
                except Exception:
                    pass

    try:
        for mod_name in ("PySide6.QtCore", "PyQt6.QtCore", "PyQt5.QtCore"):
            try:
                qtc = __import__(mod_name, fromlist=["QTimer"])
                qtc.QTimer.singleShot(300, _restore_qt)
                break
            except Exception:
                continue
        app.aboutToQuit.connect(_save_qt)
    except Exception:
        pass
    atexit.register(_save_qt)
