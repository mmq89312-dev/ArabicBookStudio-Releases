# -*- coding: utf-8 -*-
r"""
ArabicBookStudio V58 — Multi-AI Provider Settings Dialog (Gemini / Claude)
Includes direct links for API Keys & Billing.
"""
from __future__ import annotations

import json
import os
import webbrowser
from pathlib import Path
from typing import Any

CLAUDE_KEYS_URL = "https://console.anthropic.com/settings/keys"
CLAUDE_BILLING_URL = "https://console.anthropic.com/settings/billing"
GEMINI_KEYS_URL = "https://aistudio.google.com/apikey"


def _settings_path() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    d = base / "ArabicBookStudio"
    d.mkdir(parents=True, exist_ok=True)
    return d / "user_settings.json"


def load_ai_settings() -> dict[str, Any]:
    p = _settings_path()
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_ai_settings(updates: dict[str, Any]) -> None:
    p = _settings_path()
    data = load_ai_settings()
    data.update(updates)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def open_ai_provider_dialog(parent) -> None:
    import tkinter as tk
    from tkinter import messagebox

    cfg = load_ai_settings()
    cur_provider = str(cfg.get("ai_provider", "gemini")).lower()
    if cur_provider not in ("gemini", "claude"):
        cur_provider = "gemini"

    dlg = tk.Toplevel(parent)
    dlg.title("إعدادات محرك الذكاء الاصطناعي (Gemini / Claude)")
    dlg.geometry("520x460")
    dlg.resizable(False, False)
    dlg.configure(bg="#f8f6f0")
    dlg.transient(parent)
    dlg.grab_set()

    tk.Label(
        dlg,
        text="اختيار محرك الذكاء الاصطناعي وإدارة المفاتيح والفوترة",
        bg="#1b4332",
        fg="white",
        font=("Segoe UI", 11, "bold"),
        pady=11,
    ).pack(fill="x")

    body = tk.Frame(dlg, bg="#f8f6f0", padx=18, pady=12)
    body.pack(fill="both", expand=True)

    # Provider radio selection
    tk.Label(
        body,
        text="اختر المحرك النشط للتحويل والتدقيق:",
        bg="#f8f6f0",
        fg="#1b4332",
        font=("Segoe UI", 10, "bold"),
        anchor="e",
    ).pack(fill="x", pady=(0, 6))

    prov_var = tk.StringVar(value=cur_provider)
    radio_row = tk.Frame(body, bg="#f8f6f0")
    radio_row.pack(fill="x", pady=(0, 12))

    tk.Radiobutton(
        radio_row,
        text="Google Gemini (مفتاحك الشخصي)",
        variable=prov_var,
        value="gemini",
        bg="#f8f6f0",
        font=("Segoe UI", 10, "bold"),
        fg="#1b4332",
        cursor="hand2",
    ).pack(side="right", padx=(0, 14))

    tk.Radiobutton(
        radio_row,
        text="Anthropic Claude (مفتاحك الشخصي)",
        variable=prov_var,
        value="claude",
        bg="#f8f6f0",
        font=("Segoe UI", 10, "bold"),
        fg="#bc6c25",
        cursor="hand2",
    ).pack(side="right", padx=10)

    # Claude API Key
    tk.Label(body, text="مفتاح Claude (Anthropic API Key):", bg="#f8f6f0", fg="#222", font=("Segoe UI", 10, "bold"), anchor="e").pack(fill="x")
    claude_ent = tk.Entry(body, font=("Consolas", 10), show="*", relief="solid", bd=1)
    claude_ent.insert(0, str(cfg.get("claude_api_key", "")))
    claude_ent.pack(fill="x", ipady=4, pady=(2, 6))

    # Claude Billing & Key Links
    c_links = tk.Frame(body, bg="#f8f6f0")
    c_links.pack(fill="x", pady=(0, 14))
    tk.Button(
        c_links,
        text="الحصول على مفتاح Claude",
        bg="#bc6c25",
        fg="white",
        font=("Segoe UI", 9, "bold"),
        relief="flat",
        padx=10,
        pady=4,
        cursor="hand2",
        command=lambda: webbrowser.open(CLAUDE_KEYS_URL),
    ).pack(side="right", padx=(6, 0))
    tk.Button(
        c_links,
        text="صفحة الفوترة والرصيد (Claude Billing)",
        bg="#6c584c",
        fg="white",
        font=("Segoe UI", 9, "bold"),
        relief="flat",
        padx=10,
        pady=4,
        cursor="hand2",
        command=lambda: webbrowser.open(CLAUDE_BILLING_URL),
    ).pack(side="right", padx=6)

    # Gemini API Key
    tk.Label(body, text="مفتاح Gemini (Google AI Studio Key):", bg="#f8f6f0", fg="#222", font=("Segoe UI", 10, "bold"), anchor="e").pack(fill="x")
    gemini_ent = tk.Entry(body, font=("Consolas", 10), show="*", relief="solid", bd=1)
    gemini_ent.insert(0, str(cfg.get("gemini_api_key", "")))
    gemini_ent.pack(fill="x", ipady=4, pady=(2, 6))

    g_links = tk.Frame(body, bg="#f8f6f0")
    g_links.pack(fill="x", pady=(0, 10))
    tk.Button(
        g_links,
        text="الحصول على مفتاح وفوترة Gemini",
        bg="#2d6a4f",
        fg="white",
        font=("Segoe UI", 9, "bold"),
        relief="flat",
        padx=10,
        pady=4,
        cursor="hand2",
        command=lambda: webbrowser.open(GEMINI_KEYS_URL),
    ).pack(side="right")

    # Show/Hide keys toggle
    show_var = tk.BooleanVar(value=False)
    def _toggle_show():
        ch = "" if show_var.get() else "*"
        claude_ent.configure(show=ch)
        gemini_ent.configure(show=ch)

    tk.Checkbutton(body, text="إظهار المفاتيح", variable=show_var, command=_toggle_show, bg="#f8f6f0", font=("Segoe UI", 9)).pack(anchor="e")

    # Save / Close
    btn_row = tk.Frame(dlg, bg="#f8f6f0", pady=10)
    btn_row.pack(fill="x")

    def _on_save():
        chosen = prov_var.get()
        c_key = claude_ent.get().strip()
        g_key = gemini_ent.get().strip()
        save_ai_settings({
            "ai_provider": chosen,
            "claude_api_key": c_key,
            "gemini_api_key": g_key,
        })
        if c_key:
            os.environ["ANTHROPIC_API_KEY"] = c_key
        if g_key:
            os.environ["GEMINI_API_KEY"] = g_key
        messagebox.showinfo("تم الحفظ", f"تم حفظ الإعدادات وتفعيل محرك: {chosen.upper()}", parent=dlg)
        dlg.destroy()

    tk.Button(btn_row, text="حفظ الإعدادات", bg="#1b4332", fg="white", font=("Segoe UI", 10, "bold"), relief="flat", padx=18, pady=6, cursor="hand2", command=_on_save).pack(side="right", padx=18)
    tk.Button(btn_row, text="إلغاء", bg="#cccccc", fg="#222", font=("Segoe UI", 10), relief="flat", padx=14, pady=6, cursor="hand2", command=dlg.destroy).pack(side="left", padx=18)


def embed_claude_card_in_api_tab(root) -> None:
    """Finds the API Settings tab and embeds a native Claude integration card inside it."""
    import tkinter as tk
    from tkinter import messagebox

    def _find_api_tab_container(w):
        for ch in w.winfo_children():
            try:
                txt = str(ch.cget("text"))
                if "مفتاح الاتصال السحابي" in txt or "فتح صفحة المفاتيح والفوترة" in txt:
                    # Climb up to the card container's parent (the tab frame)
                    parent = ch.master
                    for _ in range(3):
                        if parent is None or parent == root:
                            break
                        if len(parent.winfo_children()) >= 3:
                            return parent
                        parent = parent.master
                    return ch.master.master if ch.master and ch.master.master else ch.master
            except Exception:
                pass
            found = _find_api_tab_container(ch)
            if found is not None:
                return found
        return None

    def _inject():
        if getattr(root, "_v58_claude_tab_embedded", False):
            return
        container = _find_api_tab_container(root)
        if container is None:
            return
        root._v58_claude_tab_embedded = True

        cfg = load_ai_settings()
        cur_prov = str(cfg.get("ai_provider", "gemini")).lower()
        if cur_prov not in ("gemini", "claude"):
            cur_prov = "gemini"

        try:
            import ui_modern_theme as _umt
            pal = dict(getattr(_umt, "ACTIVE_PALETTE", {}))
            _fmt = _umt.format_rtl_line
        except Exception:
            pal = {}
            _fmt = lambda s: s

        c_bg = pal.get("card_bg", "#FFFFFF")
        c_bdr = pal.get("card_border", "#DCE6E0")
        c_head = pal.get("heading_fg", "#12382D")
        c_txt = pal.get("text_main", "#1D2B25")
        c_inp = pal.get("input_bg", "#FFFFFF")
        c_sec = pal.get("sec_btn", "#ECF2EF")
        c_accent = pal.get("accent_fg", "#176B52")

        card = tk.Frame(container, bg=c_bg, highlightbackground=c_bdr, highlightthickness=1, padx=16, pady=12)
        card.pack(fill="x", padx=20, pady=(4, 8))

        tk.Label(
            card,
            text=_fmt("الربط بمحرك Claude (Anthropic) واختيار المحرك النشط"),
            bg=c_bg,
            fg=c_head,
            font=("Segoe UI", 10, "bold"),
            anchor="e",
        ).pack(fill="x", pady=(0, 8))

        # Provider toggle row
        prov_row = tk.Frame(card, bg=c_bg)
        prov_row.pack(fill="x", pady=(0, 8))
        prov_var = tk.StringVar(value=cur_prov)

        tk.Label(prov_row, text=_fmt("المحرك النشط:"), bg=c_bg, fg=c_txt, font=("Segoe UI", 9, "bold")).pack(side="right", padx=(8, 0))
        tk.Radiobutton(
            prov_row, text="Google Gemini", variable=prov_var, value="gemini",
            bg=c_bg, activebackground=c_bg, selectcolor=c_inp, fg=c_accent, font=("Segoe UI", 9, "bold"), cursor="hand2"
        ).pack(side="right", padx=8)
        tk.Radiobutton(
            prov_row, text="Anthropic Claude", variable=prov_var, value="claude",
            bg=c_bg, activebackground=c_bg, selectcolor=c_inp, fg="#D48C46", font=("Segoe UI", 9, "bold"), cursor="hand2"
        ).pack(side="right", padx=8)

        # Claude API Key input row
        key_row = tk.Frame(card, bg=c_bg)
        key_row.pack(fill="x", pady=(0, 8))

        tk.Label(key_row, text=_fmt("مفتاح Claude API:"), bg=c_bg, fg=c_txt, font=("Segoe UI", 9, "bold")).pack(side="right", padx=(8, 0))

        claude_ent = tk.Entry(key_row, font=("Consolas", 10), show="*", bg=c_inp, fg=c_txt, insertbackground=c_txt, relief="solid", bd=1)
        claude_ent.insert(0, str(cfg.get("claude_api_key", "")))
        claude_ent.pack(side="right", fill="x", expand=True, ipady=3, padx=(8, 0))

        show_state = {"visible": False}
        def _toggle_show():
            show_state["visible"] = not show_state["visible"]
            claude_ent.configure(show="" if show_state["visible"] else "*")
            show_btn.configure(text=_fmt("إخفاء" if show_state["visible"] else "إظهار"))

        def _save_claude():
            chosen = prov_var.get()
            ck = claude_ent.get().strip()
            save_ai_settings({"ai_provider": chosen, "claude_api_key": ck})
            if ck:
                os.environ["ANTHROPIC_API_KEY"] = ck
            messagebox.showinfo("تم الحفظ", f"تم حفظ مفتاح Claude وتفعيل المحرك: {chosen.upper()}", parent=root)

        tk.Button(
            key_row, text=_fmt("حفظ Claude"), bg="#1b4332", fg="white",
            font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=4, cursor="hand2",
            command=_save_claude
        ).pack(side="left", padx=(0, 6))

        show_btn = tk.Button(
            key_row, text=_fmt("إظهار"), bg=c_sec, fg=c_txt,
            font=("Segoe UI", 9), relief="flat", padx=10, pady=4, cursor="hand2",
            command=_toggle_show
        )
        show_btn.pack(side="left", padx=(0, 6))

        # Billing & Key links + Model selector row
        from tkinter import ttk
        try:
            import ai_models as _am
            _mprefs = _am.load_model_preferences()
            _c_models = list(_am.CLAUDE_MODELS)
        except Exception:
            _mprefs = {"claude_model": "claude-3-5-haiku-latest"}
            _c_models = ["claude-3-5-haiku-latest", "claude-sonnet-4-20250514", "claude-3-5-sonnet-latest"]

        mdl_row = tk.Frame(card, bg=c_bg)
        mdl_row.pack(fill="x", pady=(0, 8))
        tk.Label(mdl_row, text=_fmt("نموذج Claude:"), bg=c_bg, fg=c_txt, font=("Segoe UI", 9, "bold")).pack(side="right", padx=(8, 0))
        claude_mdl_var = tk.StringVar(value=_mprefs.get("claude_model", "claude-3-5-haiku-latest"))
        ttk.Combobox(mdl_row, textvariable=claude_mdl_var, values=_c_models, state="readonly", width=26).pack(side="right", padx=(6, 0))

        def _save_claude_with_model():
            chosen = prov_var.get()
            ck = claude_ent.get().strip()
            cm = claude_mdl_var.get().strip()
            save_ai_settings({"ai_provider": chosen, "claude_api_key": ck, "claude_model": cm})
            if ck:
                os.environ["ANTHROPIC_API_KEY"] = ck
            messagebox.showinfo("تم الحفظ", f"تم حفظ إعدادات Claude ({cm}) وتفعيل المحرك: {chosen.upper()}", parent=root)

        def _test_claude_conn():
            ck = claude_ent.get().strip()
            cm = claude_mdl_var.get().strip()
            if not ck:
                messagebox.showwarning("تنبيه", "يرجى إدخال مفتاح Claude API أولاً.", parent=root)
                return
            import threading
            def _t():
                try:
                    import ai_models as _am2
                    res = _am2.test_provider_connection(ck, provider="claude", model=cm)
                except Exception as ex:
                    res = {"ok": False, "error": str(ex)}
                def _show():
                    if res.get("ok"):
                        messagebox.showinfo("نجاح الاتصال", f"تم الاتصال بنجاح بمحرك Claude ({res.get('model', cm)}).", parent=root)
                    else:
                        messagebox.showerror("فشل الاتصال", f"تعذّر الاتصال بـ Claude:\n{res.get('error', '')}", parent=root)
                root.after(0, _show)
            threading.Thread(target=_t, daemon=True).start()

        tk.Button(
            mdl_row, text=_fmt("اختبار اتصال Claude"), bg=c_sec, fg=c_txt,
            font=("Segoe UI", 8, "bold"), relief="flat", padx=10, pady=3, cursor="hand2",
            command=_test_claude_conn,
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            mdl_row, text=_fmt("حفظ النموذج"), bg="#1b4332", fg="white",
            font=("Segoe UI", 8, "bold"), relief="flat", padx=10, pady=3, cursor="hand2",
            command=_save_claude_with_model,
        ).pack(side="left")

        links_row = tk.Frame(card, bg=c_bg)
        links_row.pack(fill="x")
        tk.Button(
            links_row, text=_fmt("فتح صفحة مفاتيح Claude"), bg="#bc6c25", fg="white",
            font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=5, cursor="hand2",
            command=lambda: webbrowser.open(CLAUDE_KEYS_URL)
        ).pack(side="right", padx=(6, 0))
        tk.Button(
            links_row, text=_fmt("صفحة الفوترة والرصيد (Claude Billing)"), bg="#6c584c", fg="white",
            font=("Segoe UI", 9, "bold"), relief="flat", padx=12, pady=5, cursor="hand2",
            command=lambda: webbrowser.open(CLAUDE_BILLING_URL)
        ).pack(side="right", padx=6)

    # Try immediately after UI builds, and also hook the API tab sidebar button if tab is lazy-loaded
    def _hook_tab_btn(w):
        for ch in w.winfo_children():
            try:
                t = str(ch.cget("text"))
                if "API" in t and "الإعدادات" in t:
                    ch.bind("<ButtonRelease-1>", lambda _e: root.after(150, _inject), add="+")
            except Exception:
                pass
            _hook_tab_btn(ch)

    try:
        root.after(600, _inject)
        root.after(700, lambda: _hook_tab_btn(root))
    except Exception:
        pass
