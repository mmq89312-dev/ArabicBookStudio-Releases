import json
import threading
import time
import tkinter as tk
from tkinter import ttk
import urllib.request
import webbrowser

CURRENT_VERSION = "2.7.0"
UPDATE_URL = "https://jade-travesseiro-fb83ae.netlify.app/update.json"

def _ver_tuple(v):
    parts = []
    for part in str(v or "0").strip().split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def check_for_update(timeout=12):
    sep = "&" if "?" in UPDATE_URL else "?"
    url = f"{UPDATE_URL}{sep}t={int(time.time())}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "ArabicBookStudio-Updater/1.0",
            "Cache-Control": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8-sig"))

    latest = str(data.get("version", "0.0.0")).strip()
    return {
        "has_update": _ver_tuple(latest) > _ver_tuple(CURRENT_VERSION),
        "current_version": CURRENT_VERSION,
        "latest_version": latest,
        "channel": data.get("channel", "friends-beta"),
        "download_url": data.get("download_url", ""),
        "file_name": data.get("file_name", "ArabicBookStudio_v2.7.0.zip"),
        "sha256": str(data.get("sha256", "")).strip().lower(),
        "notes_ar": data.get("notes_ar", []),
        "mandatory": bool(data.get("mandatory", False)),
    }


def check_for_update_safe(timeout=8):
    try:
        info = check_for_update(timeout=timeout)
        info["ok"] = True
        return info
    except Exception as exc:
        return {
            "ok": False,
            "has_update": False,
            "current_version": CURRENT_VERSION,
            "latest_version": "",
            "error": str(exc),
            "update_url": UPDATE_URL,
        }


def open_updater_dialog(parent, ui_txt=None):
    t = ui_txt or (lambda s: s)
    win = tk.Toplevel(parent)
    win.title(t("فحص التحديثات — ArabicBookStudio"))
    win.geometry("560x350")
    win.transient(parent)
    win.grab_set()

    pad = ttk.Frame(win, padding=14)
    pad.pack(fill="both", expand=True)

    status_var = tk.StringVar(value=t("جاري فحص التحديثات..."))
    ttk.Label(pad, textvariable=status_var, font=("Segoe UI", 10, "bold")).pack(anchor="e", pady=(0, 8))

    txt = tk.Text(pad, height=11, wrap="word", font=("Segoe UI", 9))
    txt.pack(fill="both", expand=True)

    btns = ttk.Frame(pad)
    btns.pack(fill="x", pady=(10, 0))

    dl_holder = {"url": ""}
    dl_btn = ttk.Button(
        btns,
        text=t("فتح رابط التحميل"),
        command=lambda: webbrowser.open(dl_holder["url"]) if dl_holder["url"] else None,
        state="disabled",
    )
    dl_btn.pack(side="right", padx=(6, 0))

    def _run_check():
        txt.delete("1.0", "end")
        status_var.set(t("جاري فحص التحديثات..."))
        dl_btn.config(state="disabled")

        def _worker():
            res = check_for_update_safe(timeout=10)

            def _apply():
                if not win.winfo_exists():
                    return
                if not res.get("ok"):
                    status_var.set(t("تعذّر الاتصال بخادم التحديث"))
                    txt.insert("end", f"الرابط: {res.get('update_url', '')}\nالخطأ: {res.get('error', '')}\n")
                    return

                has_upd = bool(res.get("has_update"))
                status_var.set(t("يتوفر تحديث جديد!") if has_upd else t("أنت على أحدث نسخة"))
                url = str(res.get("download_url") or "").strip()
                sha = str(res.get("sha256") or "").strip().lower()
                dl_holder["url"] = url
                if url.startswith("https://") and "YOUR-DOMAIN" not in url and "YOUR_USER" not in url:
                    dl_btn.config(state="normal")

                notes = "\n".join(f"• {n}" for n in (res.get("notes_ar") or []))
                txt.insert(
                    "end",
                    f"النسخة الحالية: {res.get('current_version', '')}\n"
                    f"أحدث نسخة: {res.get('latest_version', '')}\n"
                    f"القناة: {res.get('channel', '')}\n"
                    f"الملف: {res.get('file_name', '')}\n"
                    f"SHA-256: {sha}\n"
                    f"الرابط: {url}\n\n"
                    f"الملاحظات:\n{notes}\n",
                )

            win.after(0, _apply)

        threading.Thread(target=_worker, daemon=True).start()

    ttk.Button(btns, text=t("إعادة الفحص"), command=_run_check).pack(side="right", padx=(6, 0))
    ttk.Button(btns, text=t("إغلاق"), command=win.destroy).pack(side="left")
    _run_check()


def attach_updater_ui(app, ui_txt=None):
    root = getattr(app, "root", app)
    t = ui_txt or (lambda s: s)
    if getattr(root, "_abs_updater_btn", None) is not None:
        return root._abs_updater_btn

    def _mount(attempt=0):
        if getattr(root, "_abs_updater_btn", None) is not None:
            return
        nav_btns = getattr(app, "nav_buttons", None) or []
        if not nav_btns and attempt < 15:
            root.after(200, lambda: _mount(attempt + 1))
            return

        anchor = nav_btns[-1] if nav_btns else None
        parent = anchor.master if anchor is not None else root

        btn = tk.Button(
            parent,
            text=t("التحقق من التحديثات"),
            command=lambda: open_updater_dialog(root, t),
            bg="#1E4D3B",
            fg="#FFFFFF",
            activebackground="#27634C",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Segoe UI", 10, "bold"),
            pady=8,
        )
        try:
            if anchor is not None and anchor.winfo_manager() == "pack":
                btn.pack(in_=parent, after=anchor, fill="x", padx=12, pady=(12, 4))
            else:
                btn.pack(in_=parent, side="top", fill="x", padx=12, pady=(12, 4))
            root._abs_updater_btn = btn
        except Exception:
            pass

    root.after(250, _mount)
    return None
