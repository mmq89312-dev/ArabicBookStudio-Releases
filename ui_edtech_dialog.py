# -*- coding: utf-8 -*-
"""
ArabicBookStudio v2.8.0 — EdTech Scientific Notes Studio Dialog (White-Label)
Provides a sleek Tkinter modal dialog to:
  1. Convert any existing `.docx` or `*_review_flags.json` study note into the
     complete 5-file EdTech Bundle:
       - Editable Word (.docx) with genuine OMML equations
       - Interactive Mobile-First HTML5 Study Note (Dark Mode, Search, Q&A Reveal, MCQ Check)
       - Structured Question Bank JSON (edtech.qbank.v1) for any CMS / LMS
       - AI Tutor / RAG Knowledge JSON (edtech.rag.v1)
       - Scientific Zero-Error QA Audit Report (.html)
  2. Generate a 1-Click Generic B2B Pilot Demo Package (Grade 12 Physics & Chemistry)
     customizable with any platform name, color theme, and watermark.
"""

from __future__ import annotations

import os
import threading
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


_BRAND_CHOICES = [
    ("القالب القياسي (أخضر زمردي وذهبي)", "standard"),
    ("القالب الأكاديمي (أزرق ملكي)", "academic_royal"),
    ("القالب العلمي العصري (فيروزي)", "modern_teal"),
    ("هوية منصة / مؤسسة مخصصة (White-Label)", "custom"),
]


def open_edtech_scientific_dialog(parent_root: tk.Tk, ui_txt_fn=None) -> None:
    _t = ui_txt_fn if callable(ui_txt_fn) else (lambda s: s)

    win = tk.Toplevel(parent_root)
    win.title(_t("استوديو المذكرات العلمية — حزمة النشر التعليمي الرقمي"))
    win.geometry("680x560")
    win.minsize(620, 500)
    win.configure(bg="#F6F7F4")
    try:
        win.transient(parent_root)
    except Exception:
        pass

    nav_bg = "#12382D"
    gold = "#C89B3C"
    card_bg = "#FFFFFF"
    ink = "#1A2521"
    muted = "#5E6D67"
    font_ui = "Segoe UI"

    # Header
    hdr = tk.Frame(win, bg=nav_bg, padx=20, pady=14)
    hdr.pack(fill="x")
    tk.Label(
        hdr,
        text=_t("استوديو المذكرات العلمية — حزمة منصات التعليم (EdTech v2.8)"),
        font=(font_ui, 12, "bold"),
        bg=nav_bg,
        fg="#FFFFFF",
        anchor="e",
    ).pack(fill="x")
    tk.Label(
        hdr,
        text=_t("ملف واحد ← Word بمعادلات OMML أصلية + موبايل تفاعلي + بنك أسئلة JSON + RAG + تقرير تدقيق علمي"),
        font=(font_ui, 9),
        bg=nav_bg,
        fg="#D4E6DF",
        anchor="e",
    ).pack(fill="x", pady=(3, 0))

    body = tk.Frame(win, bg="#F6F7F4", padx=18, pady=14)
    body.pack(fill="both", expand=True)

    # Card 1: Brand & White-Label Settings
    c1 = tk.Frame(body, bg=card_bg, highlightbackground="#DDE3DF", highlightthickness=1, padx=14, pady=12)
    c1.pack(fill="x", pady=(0, 10))
    tk.Label(
        c1,
        text=_t("1. الهوية البصرية للمنصة (White-Label Branding)"),
        font=(font_ui, 10, "bold"),
        bg=card_bg,
        fg=nav_bg,
        anchor="e",
    ).pack(fill="x", pady=(0, 6))

    brand_label_var = tk.StringVar(value=_BRAND_CHOICES[0][0])
    custom_brand_var = tk.StringVar(value="")
    watermark_var = tk.StringVar(value="")

    r1 = tk.Frame(c1, bg=card_bg)
    r1.pack(fill="x", pady=3)
    tk.Label(r1, text=_t("قالب الهوية:"), font=(font_ui, 9, "bold"), bg=card_bg, fg=ink).pack(side="right", padx=(6, 0))
    brand_cb = ttk.Combobox(
        r1,
        textvariable=brand_label_var,
        values=[lbl for lbl, _ in _BRAND_CHOICES],
        state="readonly",
        width=36,
    )
    brand_cb.pack(side="right")

    r2 = tk.Frame(c1, bg=card_bg)
    r2.pack(fill="x", pady=(6, 0))
    tk.Label(r2, text=_t("اسم مخصص (اختياري):"), font=(font_ui, 9), bg=card_bg, fg=muted).pack(side="right", padx=(6, 0))
    tk.Entry(r2, textvariable=custom_brand_var, font=(font_ui, 9), justify="right", width=22).pack(side="right", padx=(0, 12))
    tk.Label(r2, text=_t("العلامة المائية:"), font=(font_ui, 9), bg=card_bg, fg=muted).pack(side="right", padx=(6, 0))
    tk.Entry(r2, textvariable=watermark_var, font=(font_ui, 9), justify="right", width=22).pack(side="right")

    def _resolve_brand_key() -> str:
        lbl = brand_label_var.get()
        for text_lbl, key in _BRAND_CHOICES:
            if text_lbl == lbl:
                return key
        return "standard"

    # Card 2: Convert Existing Study Note
    c2 = tk.Frame(body, bg=card_bg, highlightbackground="#DDE3DF", highlightthickness=1, padx=14, pady=12)
    c2.pack(fill="x", pady=(0, 10))
    tk.Label(
        c2,
        text=_t("2. تحويل مذكرة جاهزة (.docx أو _review_flags.json) إلى الحزمة التعليمية الكاملة"),
        font=(font_ui, 10, "bold"),
        bg=card_bg,
        fg=nav_bg,
        anchor="e",
    ).pack(fill="x", pady=(0, 6))

    src_var = tk.StringVar(value="")
    out_var = tk.StringVar(value=str(Path.home() / "Desktop" / "EdTech_Scientific_Output"))

    r_src = tk.Frame(c2, bg=card_bg)
    r_src.pack(fill="x", pady=3)
    tk.Button(
        r_src,
        text=_t("اختيار ملف..."),
        font=(font_ui, 9, "bold"),
        bg="#E8F0EC",
        fg=nav_bg,
        relief="flat",
        padx=10,
        cursor="hand2",
        command=lambda: src_var.set(
            filedialog.askopenfilename(
                parent=win,
                title="اختر ملف المذكرة (.docx أو _review_flags.json)",
                filetypes=[("مذكرات علمية", "*.docx *.json"), ("الكل", "*.*")],
            )
            or src_var.get()
        ),
    ).pack(side="left", padx=(0, 8))
    tk.Entry(r_src, textvariable=src_var, font=(font_ui, 9), justify="right").pack(side="left", fill="x", expand=True)

    r_out = tk.Frame(c2, bg=card_bg)
    r_out.pack(fill="x", pady=(5, 8))
    tk.Button(
        r_out,
        text=_t("مجلد الحفظ..."),
        font=(font_ui, 9),
        bg="#F1F3F2",
        fg=ink,
        relief="flat",
        padx=10,
        cursor="hand2",
        command=lambda: out_var.set(
            filedialog.askdirectory(parent=win, title="اختر مجلد الحفظ") or out_var.get()
        ),
    ).pack(side="left", padx=(0, 8))
    tk.Entry(r_out, textvariable=out_var, font=(font_ui, 9), justify="right").pack(side="left", fill="x", expand=True)

    var_docx = tk.BooleanVar(value=True)
    var_mob = tk.BooleanVar(value=True)
    var_qb = tk.BooleanVar(value=True)
    var_rag = tk.BooleanVar(value=True)

    r_chk = tk.Frame(c2, bg=card_bg)
    r_chk.pack(fill="x", pady=(0, 6))
    for lbl, v in (
        ("Word معادلات OMML", var_docx),
        ("موبايل تفاعلي HTML5", var_mob),
        ("بنك الأسئلة JSON", var_qb),
        ("RAG للمعلم الذكي", var_rag),
    ):
        tk.Checkbutton(r_chk, text=_t(lbl), variable=v, bg=card_bg, fg=ink, font=(font_ui, 9)).pack(side="right", padx=(8, 0))

    status_var = tk.StringVar(value=_t("جاهز — اختر مذكرة للتحويل أو أنشئ عينة عرض B2B فورية بالأسفل."))
    tk.Label(body, textvariable=status_var, font=(font_ui, 9), bg="#F6F7F4", fg=muted, anchor="e").pack(fill="x", pady=(2, 8))

    def _finish_success(res: dict, out_dir: Path) -> None:
        files = res.get("files") or {}
        mob = files.get("mobile_html")
        msg = (
            f"تم توليد الحزمة بنجاح للهوية: {res.get('brand')}\n"
            f"• الكتل المصنفة: {res.get('total_blocks')} | المعادلات المحولة: {res.get('math_equations')}\n"
            f"• الأسئلة المستخرجة للبنك: {res.get('total_questions', 0)} | درجة التدقيق العلمي: {res.get('qa_score')}%\n"
            f"• المجلد: {out_dir}"
        )
        status_var.set(_t(f"✓ اكتمل التصدير بنجاح (درجة السلامة العلمية: {res.get('qa_score')}%)"))
        if mob and Path(mob).is_file():
            try:
                webbrowser.open(Path(mob).as_uri())
            except Exception:
                pass
        try:
            if os.name == "nt":
                os.startfile(str(out_dir))
        except Exception:
            pass
        messagebox.showinfo(_t("حزمة المذكرات العلمية"), _t(msg), parent=win)

    def _run_convert() -> None:
        src = src_var.get().strip()
        if not src or not Path(src).is_file():
            messagebox.showwarning(_t("تنبيه"), _t("يرجى اختيار ملف .docx أو _review_flags.json أولاً."), parent=win)
            return
        out_dir = Path(out_var.get().strip() or (Path(src).parent / "EdTech_Bundle"))
        bkey = _resolve_brand_key()
        cname = custom_brand_var.get().strip()
        wm = watermark_var.get().strip()
        status_var.set(_t("جاري معالجة المعادلات وبنك الأسئلة والنسخة التفاعلية..."))

        def _work():
            try:
                import edtech_scientific_suite as _eds
                res = _eds.export_edtech_bundle_from_file(
                    Path(src),
                    out_dir,
                    brand_key=bkey,
                    custom_brand_name=cname,
                    watermark_text=wm,
                    make_docx=var_docx.get(),
                    make_mobile_html=var_mob.get(),
                    make_qbank=var_qb.get(),
                    make_rag=var_rag.get(),
                    make_audit=True,
                )
                win.after(0, lambda: _finish_success(res, out_dir))
            except Exception as exc:
                win.after(0, lambda: (status_var.set(f"خطأ: {exc}"), messagebox.showerror("خطأ", str(exc), parent=win)))

        threading.Thread(target=_work, daemon=True).start()

    def _run_demo() -> None:
        bkey = _resolve_brand_key()
        cname = custom_brand_var.get().strip()
        wm = watermark_var.get().strip()
        out_dir = Path(out_var.get().strip() or (Path.home() / "Desktop" / "EdTech_Pilot_Demo")) / f"Pilot_Demo_{bkey.upper()}"
        status_var.set(_t("جاري توليد حزمة العرض التجريبي (فيزياء وكيمياء الصف 12 الكويتي)..."))

        def _work():
            try:
                import edtech_scientific_suite as _eds
                res = _eds.generate_b2b_pilot_demo(
                    out_dir,
                    brand_key=bkey,
                    custom_brand_name=cname,
                    watermark_text=wm,
                )
                win.after(0, lambda: _finish_success(res, out_dir))
            except Exception as exc:
                win.after(0, lambda: (status_var.set(f"خطأ: {exc}"), messagebox.showerror("خطأ", str(exc), parent=win)))

        threading.Thread(target=_work, daemon=True).start()

    # Action Buttons
    btn_bar = tk.Frame(body, bg="#F6F7F4")
    btn_bar.pack(fill="x", pady=(4, 0))

    tk.Button(
        btn_bar,
        text=_t("⚡ تحويل المذكرة المختارة (5 مخرجات)"),
        font=(font_ui, 10, "bold"),
        bg=nav_bg,
        fg="#FFFFFF",
        activebackground="#185945",
        activeforeground="#FFFFFF",
        relief="flat",
        padx=16,
        pady=9,
        cursor="hand2",
        command=_run_convert,
    ).pack(side="right")

    tk.Button(
        btn_bar,
        text=_t("🚀 توليد عينة عرض تجريبية (Demo فوري)"),
        font=(font_ui, 10, "bold"),
        bg=gold,
        fg="#FFFFFF",
        activebackground="#A97F2B",
        activeforeground="#FFFFFF",
        relief="flat",
        padx=16,
        pady=9,
        cursor="hand2",
        command=_run_demo,
    ).pack(side="right", padx=(0, 10))
