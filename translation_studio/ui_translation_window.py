# -*- coding: utf-8 -*-
import ctypes, hashlib, json as _json, os, sys, threading, time, tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# ضمان الوصول إلى وحدات v2 في المجلد الأب (ArabicBookStudio_v2.4.1)
_PARENT_DIR = str(Path(__file__).resolve().parent.parent)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)

from .api_client import (
    DAILY_LIMIT_MESSAGE_AR,
    call_claude_with_retry,
    call_gemini_with_retry,
)
from .cache_manager import TranslationCache, compute_chunk_key
from .context_helper import (
    build_context_block,
    format_discourse_hint,
    is_complex_chunk,
    load_or_build_discourse_map,
    rank_translation_candidate,
)
from .exporter_gate4 import export_translated_docx, export_translated_epub3
from .parser_gate1 import parse_input_book
from .prompts import DOMAIN_LABELS_AR, build_system_prompt

# ربط الحراس الحتميين وتقرير التدقيق المصنف بالأولوية (صفر توكنز)
try:
    from translation_guards import (
        TagAndQuoteLocker,
        is_cacheable_status,
        normalize_footnote_brackets,
        normalize_numerals_smart,
        run_zero_token_guards,
    )
    from symbol_font_decoder import predecode_arabic_honorifics
    from audit_and_reports_v2 import AuditDiffReporter
    _V2_GUARDS_READY = True
except Exception:
    _V2_GUARDS_READY = False
    is_cacheable_status = lambda st: st not in ("fn_missing", "failed")
    predecode_arabic_honorifics = lambda s: s

PROMPT_VERSION = "v2.7.0"

INTEGRITY_ADDENDUM = (
    "\n\n[ميثاق الأمانة العلمية الإلزامي]:\n"
    "1) يُحظر تماماً الزيادة أو الحذف أو الشرح أو التعليق أو تخفيف العبارة أو تعديل الحقائق؛ العهدة على المؤلف.\n"
    "2) يُحظر التوحيد القسري للمصطلحات: انقل كل تعبير بما يطابق صيغته التي اختارها المؤلف في موضعه.\n"
    "3) التزم بصيغ الترضّي والترحّم والصلاة والألقاب كما وردت في كل نص على حدة دون توحيد قسري.\n"
    "4) ترجم النص كاملاً دون بتر، ولا تخترع أي وسوم [[...]] أو {{...}} من عندك."
)

# لوحة ألوان مطابقة لهوية ArabicBookStudio
BG_DARK     = "#141917"
CARD_BG     = "#1b221f"
HEADER_BG   = "#12382c"
ACCENT_GOLD = "#c8a246"
ACCENT_GRN  = "#1f5f4b"
ACCENT_HOV  = "#297a61"
TEXT_MAIN   = "#eef4f0"
TEXT_MUTED  = "#b7d0c3"
ENTRY_BG    = "#111614"
BORDER_SUB  = "#2b3832"
BAR_TRACK   = "#0e1310"
BAR_FILL    = "#1f8a5b"
BAR_SHINE   = "#d8b454"

try:
    import theme_sync as _ts_sync
    _PAL = _ts_sync.get_palette()
    BG_DARK     = _PAL["bg"]
    CARD_BG     = _PAL["card"]
    HEADER_BG   = _PAL["header"]
    ACCENT_GOLD = _PAL["accent"]
    ACCENT_GRN  = _PAL["btn"]
    ACCENT_HOV  = _PAL["btn_hover"]
    TEXT_MAIN   = _PAL["text"]
    TEXT_MUTED  = _PAL["muted"]
    ENTRY_BG    = _PAL["entry"]
    BORDER_SUB  = _PAL["border"]
    BAR_TRACK   = _PAL["bar_track"]
except Exception:
    pass


def _apply_windows_dark_titlebar(win, hex_color=HEADER_BG):
    """يلوّن شريط العنوان العلوي للويندوز بنفس لون شريط البرنامج العلوي."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        dark = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        colorref = ctypes.c_int((b << 16) | (g << 8) | r)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))
        txt_white = ctypes.c_int(0x00F0F4EE)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(txt_white), ctypes.sizeof(txt_white))
    except Exception:
        pass


def _load_app_api_key_and_provider():
    """يقرأ المفتاح والمزوّد (Gemini أو Claude) تلقائياً من إعدادات ArabicBookStudio."""
    search_dirs = [
        Path(os.environ.get("APPDATA", "")) / "ArabicBookStudio",
        Path(os.environ.get("LOCALAPPDATA", "")) / "ArabicBookStudio",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ArabicBookStudio" / "app",
    ]
    file_names = (
        "settings.json", "user_settings.json", "ai_settings.json",
        "provider_settings.json", "gemini_config.json", "claude_config.json",
        "anthropic_config.json", "config.json",
    )
    gemini_keys = ("gemini_api_key", "google_api_key", "api_key", "GEMINI_API_KEY")
    claude_keys = ("claude_api_key", "anthropic_api_key", "CLAUDE_API_KEY", "ANTHROPIC_API_KEY")

    found_gemini, found_claude, active_provider = "", "", ""
    for d in search_dirs:
        if not d.is_dir():
            continue
        for fn in file_names:
            fp = d / fn
            if not fp.is_file():
                continue
            try:
                data = _json.loads(fp.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            prov = str(data.get("provider") or data.get("ai_provider") or data.get("active_provider") or "").lower()
            if prov and not active_provider:
                active_provider = prov
            for k in gemini_keys:
                v = str(data.get(k) or "").strip()
                if v and not found_gemini:
                    found_gemini = v
            for k in claude_keys:
                v = str(data.get(k) or "").strip()
                if v and not found_claude:
                    found_claude = v

    if ("claude" in active_provider or "anthropic" in active_provider) and found_claude:
        return "claude", found_claude
    if found_gemini:
        return "gemini", found_gemini
    if found_claude:
        return "claude", found_claude
    return "gemini", ""


def _fmt_duration(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    m, sec = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}س {m}د {sec}ث"
    if m:
        return f"{m}د {sec}ث"
    return f"{sec}ث"


# === ABS_LIVE_THEME_SYNC ===
def _is_hex_dark(hex_c: str) -> bool:
    h = (hex_c or "").strip().lstrip("#")
    if len(h) != 6:
        return True
    try:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return (0.299 * r + 0.587 * g + 0.114 * b) < 140
    except Exception:
        return True


def _detect_live_palette(master=None):
    mode, custom_bg = None, ""
    if master is not None:
        try:
            m_bg = str(master.cget("bg") or "").strip()
            if m_bg.startswith("#") and len(m_bg) == 7:
                custom_bg = m_bg
                mode = "dark" if _is_hex_dark(m_bg) else "light"
        except Exception:
            pass
        try:
            if hasattr(master, "ui_theme_var"):
                mode = str(master.ui_theme_var.get() or "").strip().lower()
            if hasattr(master, "ui_bg_var"):
                v_bg = str(master.ui_bg_var.get() or "").strip()
                if v_bg:
                    custom_bg = v_bg
        except Exception:
            pass
    try:
        import theme_sync as _ts_sync
        return _ts_sync.get_palette(mode=mode if mode else None, custom_bg=custom_bg)
    except Exception:
        is_dark = (mode != "light")
        if is_dark:
            return {
                "mode": "dark", "bg": custom_bg or "#141917", "card": "#1b221f",
                "header": "#12382c", "accent": "#c8a246", "btn": "#1f5f4b",
                "btn_hover": "#297a61", "text": "#eef4f0", "muted": "#b7d0c3",
                "entry": "#111614", "border": "#2b3832", "bar_track": "#0e1310",
            }
        return {
            "mode": "light", "bg": custom_bg or "#f4f6f5", "card": "#ffffff",
            "header": "#144234", "accent": "#b8902e", "btn": "#1f5f4b",
            "btn_hover": "#164637", "text": "#1b2420", "muted": "#4b5c54",
            "entry": "#f8faf9", "border": "#cfd9d3", "bar_track": "#dce3df",
        }


def _recolor_tree(widget, old_to_new: dict, in_header_or_btn: bool = False):
    cls = widget.__class__.__name__
    is_btn = (cls == "Button")
    is_hdr = False
    try:
        bg_val = str(widget.cget("bg") or "").lower()
        if bg_val in ("#12382c", "#144234"):
            is_hdr = True
    except Exception:
        pass
    protect_fg = in_header_or_btn or is_btn or is_hdr

    for opt in ("bg", "background", "fg", "foreground", "highlightbackground", "selectcolor", "insertbackground", "activebackground"):
        try:
            if protect_fg and opt in ("fg", "foreground"):
                continue
            val = str(widget.cget(opt) or "").lower()
            if val in old_to_new:
                widget.configure(**{opt: old_to_new[val]})
        except Exception:
            pass
    for ch in widget.winfo_children():
        _recolor_tree(ch, old_to_new, in_header_or_btn=(protect_fg and not is_btn))
# === END ABS_LIVE_THEME_SYNC ===


class TranslationStudioWindow:
    def __init__(self, master=None):
        self._master_ref = master
        self.root = tk.Toplevel(master) if master is not None else tk.Tk()
        self.root.title("ترجمة الكتب — ArabicBookStudio")
        self.root.geometry("880x745")
        self.root.minsize(780, 620)
        self.root.configure(bg=BG_DARK)
        _apply_windows_dark_titlebar(self.root, HEADER_BG)

        self.stop_event = threading.Event()
        self.worker = None
        self.parsed_book = None
        self.translated_chunks = []
        self.audit_results = []

        self._progress_pct = 0.0
        self._is_running = False
        self._pulse_pos = 0
        self._start_ts = 0.0

        self.work_dir = Path(os.environ.get("LOCALAPPDATA", ".")) / "ArabicBookStudio" / "_translation_work"
        self.cache = TranslationCache(self.work_dir)
        self.locker = TagAndQuoteLocker() if _V2_GUARDS_READY else None

        self.active_provider, self._app_api_key = _load_app_api_key_and_provider()

        self._style_ttk()
        self._build_ui()
        self.apply_live_theme(master)
        self._refresh_usage_label()
        self._animate_progress_bar()

        if self._app_api_key:
            p_lbl = "Anthropic Claude" if self.active_provider == "claude" else "Google Gemini"
            self._append_log(f"المحرّك النشط تلقائياً من إعدادات البرنامج: {p_lbl}")
        else:
            self._append_log("تنبيه: لم يُعثر على مفتاح محفوظ في إعدادات البرنامج الرئيسية. أضفه من تبويب الإعدادات في البرنامج.")

        if _V2_GUARDS_READY:
            self._append_log("✓ حراس الدقة v2.0 مفعّلون (قفل الوسوم + الأرقام الذكية + ميثاق الأمانة العلمية + audit_diff.html).")

    def _style_ttk(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure(
            "ABS.TCombobox",
            fieldbackground=ENTRY_BG,
            background=ACCENT_GRN,
            foreground=TEXT_MAIN,
            arrowcolor=ACCENT_GOLD,
            bordercolor=BORDER_SUB,
            padding=4,
        )

    def _mk_card(self, parent, title_text=None):
        outer = tk.Frame(parent, bg=CARD_BG, highlightbackground=BORDER_SUB, highlightthickness=1)
        outer.pack(fill="x", padx=16, pady=6)
        tk.Frame(outer, bg=ACCENT_GOLD, height=2).pack(fill="x")
        if title_text:
            tk.Label(
                outer, text=title_text, fg=ACCENT_GOLD, bg=CARD_BG,
                font=("Segoe UI", 10, "bold"), anchor="e",
            ).pack(fill="x", padx=14, pady=(8, 2))
        inner = tk.Frame(outer, bg=CARD_BG, padx=14, pady=10)
        inner.pack(fill="x")
        return inner

    def _mk_btn(self, parent, text, cmd, bg=ACCENT_GRN, fg="#ffffff", hover=ACCENT_HOV, width=None, font_size=9):
        kw = dict(
            text=text, command=cmd, bg=bg, fg=fg,
            activebackground=hover, activeforeground="#ffffff",
            relief="flat", bd=0, padx=12, pady=6, cursor="hand2",
            font=("Segoe UI", font_size, "bold"),
        )
        if width:
            kw["width"] = width
        b = tk.Button(parent, **kw)
        b.bind("<Enter>", lambda e: b.config(bg=hover))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        return b

    def _build_ui(self):
        hdr = tk.Frame(self.root, bg=HEADER_BG, padx=18, pady=12)
        hdr.pack(fill="x")
        tk.Label(hdr, text="🌐  استوديو ترجمة الكتب  |  ArabicBookStudio", fg="#ffffff", bg=HEADER_BG, font=("Segoe UI", 13, "bold")).pack(side="right")
        self.usage_lbl = tk.Label(hdr, text="", fg="#d7c27c", bg=HEADER_BG, font=("Segoe UI", 9, "bold"))
        self.usage_lbl.pack(side="left")
        tk.Frame(self.root, bg=ACCENT_GOLD, height=2).pack(fill="x")

        c_file = self._mk_card(self.root, "ملف الكتاب المنسّق")
        row_f = tk.Frame(c_file, bg=CARD_BG)
        row_f.pack(fill="x")
        self._mk_btn(row_f, "استعراض الملفات (.docx / .epub)", self._on_browse, bg=HEADER_BG, hover=ACCENT_HOV, font_size=10).pack(side="right")
        self.file_var = tk.StringVar(value="لم يُختر ملف بعد")
        tk.Label(row_f, textvariable=self.file_var, fg=TEXT_MUTED, bg=CARD_BG, font=("Segoe UI", 9), anchor="e").pack(side="right", padx=12, fill="x", expand=True)
        self._mk_btn(row_f, "تصفير عداد اليوم", self._on_reset_usage, bg="#2f3a35", hover="#425049", font_size=8).pack(side="left")

        tk.Label(
            c_file,
            text="ملاحظة: تقبل ميزة الترجمة حالياً ملفات Word (.docx) و EPUB (.epub) النصية المنسّقة فقط (دون PDF النصي حالياً). يجب أن يكون الكتاب منسّقاً بوضوح (عناوين Heading 1/2/3، متن، وهوامش) ليُعاد تنسيقه كما هو بعد الترجمة بصيغتَي Word و EPUB3.",
            fg="#e5cf8e", bg="#26241b", wraplength=800, justify="right",
            font=("Segoe UI", 9), padx=10, pady=6,
            highlightbackground="#5c4d28", highlightthickness=1,
        ).pack(fill="x", pady=(10, 0))

        c_opt = self._mk_card(self.root, "اتجاه الترجمة والتخصص والسقف اليومي")
        c_opt.grid_columnconfigure(1, weight=1)

        self.dir_var = tk.StringVar(value="ar_to_en")
        rb_frame = tk.Frame(c_opt, bg=CARD_BG)
        rb_frame.grid(row=0, column=1, columnspan=2, sticky="e", pady=(0, 8))
        tk.Radiobutton(
            rb_frame, text="عربي ← إنجليزي (LTR)", variable=self.dir_var, value="ar_to_en",
            fg=TEXT_MAIN, bg=CARD_BG, selectcolor=HEADER_BG, activebackground=CARD_BG, activeforeground=ACCENT_GOLD,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right", padx=(14, 0))
        tk.Radiobutton(
            rb_frame, text="إنجليزي ← عربي (RTL)", variable=self.dir_var, value="en_to_ar",
            fg=TEXT_MAIN, bg=CARD_BG, selectcolor=HEADER_BG, activebackground=CARD_BG, activeforeground=ACCENT_GOLD,
            font=("Segoe UI", 9, "bold"),
        ).pack(side="right")

        tk.Label(c_opt, text=":التخصص الرئيسي", fg=TEXT_MAIN, bg=CARD_BG, font=("Segoe UI", 9)).grid(row=1, column=2, sticky="e", pady=4, padx=(8, 0))
        self.dom1_var = tk.StringVar(value="religious_phil_lit")
        ttk.Combobox(c_opt, textvariable=self.dom1_var, values=list(DOMAIN_LABELS_AR.keys()), width=32, state="readonly", style="ABS.TCombobox").grid(row=1, column=1, sticky="e", pady=4)

        tk.Label(c_opt, text=":تخصص ثانوي (اختياري)", fg=TEXT_MAIN, bg=CARD_BG, font=("Segoe UI", 9)).grid(row=2, column=2, sticky="e", pady=4, padx=(8, 0))
        self.dom2_var = tk.StringVar(value="")
        ttk.Combobox(c_opt, textvariable=self.dom2_var, values=[""] + list(DOMAIN_LABELS_AR.keys()), width=32, state="readonly", style="ABS.TCombobox").grid(row=2, column=1, sticky="e", pady=4)

        tk.Label(c_opt, text=":السقف اليومي (طلبات)", fg=TEXT_MAIN, bg=CARD_BG, font=("Segoe UI", 9)).grid(row=3, column=2, sticky="e", pady=4, padx=(8, 0))
        self.limit_var = tk.IntVar(value=250)
        tk.Entry(
            c_opt, textvariable=self.limit_var, width=10, justify="center",
            bg=ENTRY_BG, fg=ACCENT_GOLD, insertbackground=ACCENT_GOLD,
            relief="flat", highlightbackground=BORDER_SUB, highlightthickness=1,
            font=("Consolas", 10, "bold"),
        ).grid(row=3, column=1, sticky="e", pady=4, ipady=2)

        # خيار عينة المعايرة بنفس تصميم الواجهة
        self.calib_var = tk.BooleanVar(value=False)
        tk.Checkbutton(
            c_opt, text="تشغيل عينة معايرة أولاً (أول 4 مقاطع فقط قبل الكتاب الكامل)",
            variable=self.calib_var, fg=TEXT_MUTED, bg=CARD_BG, selectcolor=HEADER_BG,
            activebackground=CARD_BG, activeforeground=ACCENT_GOLD, font=("Segoe UI", 9),
        ).grid(row=4, column=1, columnspan=2, sticky="e", pady=(4, 0))

        btns = tk.Frame(self.root, bg=BG_DARK, pady=6)
        btns.pack(fill="x", padx=16)
        self._mk_btn(btns, "بدء / استئناف الترجمة", self._on_start_resume, bg="#198754", hover="#1fa366", width=20).pack(side="right", padx=6)
        self._mk_btn(btns, "إيقاف مؤقت", self._on_pause, bg="#b06b17", hover="#d18221", width=13).pack(side="right", padx=6)
        self._mk_btn(btns, "تصدير Word + EPUB3", self._on_export, bg=ACCENT_GOLD, fg="#10201a", hover="#dbb657", width=19).pack(side="left")

        prog_card = tk.Frame(self.root, bg=CARD_BG, highlightbackground=BORDER_SUB, highlightthickness=1, padx=14, pady=10)
        prog_card.pack(fill="x", padx=16, pady=(4, 6))

        top_p = tk.Frame(prog_card, bg=CARD_BG)
        top_p.pack(fill="x", pady=(0, 6))
        self.status_lbl = tk.Label(top_p, text="جاهز لبدء الترجمة", fg=TEXT_MAIN, bg=CARD_BG, font=("Segoe UI", 9, "bold"), anchor="e")
        self.status_lbl.pack(side="right")
        self.eta_lbl = tk.Label(top_p, text="الوقت المتبقي: —   •   0%", fg=ACCENT_GOLD, bg=CARD_BG, font=("Segoe UI", 9, "bold"))
        self.eta_lbl.pack(side="left")

        self.prog_canvas = tk.Canvas(prog_card, height=16, bg=BAR_TRACK, highlightthickness=1, highlightbackground=BORDER_SUB)
        self.prog_canvas.pack(fill="x")

        log_wrap = tk.Frame(self.root, bg=ENTRY_BG, highlightbackground=BORDER_SUB, highlightthickness=1)
        log_wrap.pack(fill="both", expand=True, padx=16, pady=(2, 14))
        self.log = tk.Text(log_wrap, bg=ENTRY_BG, fg="#d7e6dd", font=("Consolas", 10), relief="flat", bd=0, padx=8, pady=8)
        self.log.pack(fill="both", expand=True)

    def apply_live_theme(self, master=None):
        pal = _detect_live_palette(master or getattr(self, "_master_ref", None))
        is_dark = (pal["mode"] == "dark")
        mapping = {}
        dark_ref = {
            "bg": "#141917", "card": "#1b221f", "header": "#12382c",
            "accent": "#c8a246", "text": "#eef4f0", "muted": "#b7d0c3",
            "entry": "#111614", "border": "#2b3832", "bar_track": "#0e1310",
            "note_bg": "#26241b", "note_fg": "#e5cf8e", "note_bd": "#5c4d28",
            "log_fg": "#d7e6dd",
        }
        light_ref = {
            "bg": "#f4f6f5", "card": "#ffffff", "header": "#144234",
            "accent": "#b8902e", "text": "#1b2420", "muted": "#4b5c54",
            "entry": "#f8faf9", "border": "#cfd9d3", "bar_track": "#dce3df",
            "note_bg": "#fbf6e8", "note_fg": "#5c4712", "note_bd": "#e0c980",
            "log_fg": "#1b2420",
        }
        target_note_bg = "#26241b" if is_dark else "#fbf6e8"
        target_note_fg = "#e5cf8e" if is_dark else "#5c4712"
        target_note_bd = "#5c4d28" if is_dark else "#e0c980"
        target_log_fg  = "#d7e6dd" if is_dark else "#1b2420"

        for ref in (dark_ref, light_ref):
            for k in ("bg", "card", "header", "accent", "text", "muted", "entry", "border", "bar_track"):
                mapping[ref[k].lower()] = pal[k]
            mapping[ref["note_bg"].lower()] = target_note_bg
            mapping[ref["note_fg"].lower()] = target_note_fg
            mapping[ref["note_bd"].lower()] = target_note_bd
            mapping[ref["log_fg"].lower()]  = target_log_fg

        prev_bg = getattr(self, "_last_bg_hex", "").lower()
        if prev_bg:
            mapping[prev_bg] = pal["bg"]
        self._last_bg_hex = pal["bg"]

        self.root.configure(bg=pal["bg"])
        _recolor_tree(self.root, mapping)
        _apply_windows_dark_titlebar(self.root, pal["header"])

        st = ttk.Style(self.root)
        st.configure(
            "ABS.TCombobox",
            fieldbackground=pal["entry"],
            background=pal["btn"],
            foreground=pal["text"],
            arrowcolor=pal["accent"],
            bordercolor=pal["border"],
            padding=4,
        )
        self.prog_canvas.configure(bg=pal["bar_track"], highlightbackground=pal["border"])

    def _animate_progress_bar(self):
        try:
            w = max(1, self.prog_canvas.winfo_width())
            h = max(1, self.prog_canvas.winfo_height())
            self.prog_canvas.delete("all")
            fill_w = int((max(0.0, min(100.0, self._progress_pct)) / 100.0) * w)
            if fill_w > 0:
                self.prog_canvas.create_rectangle(0, 0, fill_w, h, fill=BAR_FILL, width=0)
            if self._is_running:
                bar_w = max(40, int(w * 0.14))
                self._pulse_pos = (self._pulse_pos + 12) % (max(1, w) + bar_w)
                x1 = self._pulse_pos - bar_w
                x2 = self._pulse_pos
                self.prog_canvas.create_rectangle(max(0, x1), 0, min(w, x2), h, fill=BAR_SHINE, width=0, stipple="gray50")
        except Exception:
            pass
        self.root.after(70, self._animate_progress_bar)

    def _set_progress(self, pct: float, status: str, eta_text: str):
        def _upd():
            self._progress_pct = max(0.0, min(100.0, pct))
            self.status_lbl.config(text=status)
            self.eta_lbl.config(text=f"{eta_text}   •   {int(self._progress_pct)}%")
        self.root.after(0, _upd)

    def _append_log(self, msg: str):
        self.root.after(0, lambda: (self.log.insert("end", msg + "\n"), self.log.see("end")))

    def _refresh_usage_label(self):
        u = self.cache.get_today_usage()
        lim = int(self.limit_var.get() or 250) if hasattr(self, "limit_var") else 250
        self.usage_lbl.config(text=f"اليوم: {u['requests']} / {lim} طلب  •  التوكنز: {u['tokens']}")

    def _on_reset_usage(self):
        self.cache.reset_today_usage()
        self._refresh_usage_label()
        self._append_log("تم تصفير عداد الاستخدام اليومي المحلي.")

    def _on_browse(self):
        fp = filedialog.askopenfilename(
            title="اختر كتاب Word أو EPUB منسّق",
            filetypes=[("Word / EPUB", "*.docx *.epub")],
        )
        if fp:
            self.file_var.set(fp)
            self._on_analyze()

    def _on_analyze(self):
        fp = self.file_var.get().strip()
        if not fp or fp == "لم يُختر ملف بعد":
            messagebox.showwarning("تنبيه", "اختر ملف Word (.docx) أو EPUB (.epub) أولاً.")
            return
        try:
            self.parsed_book = parse_input_book(fp)
            hc = self.parsed_book["headings_count"]
            h1_cnt = int(hc.get(1, 0))
            self._append_log(
                f"[تحليل تلقائي] الملف: {self.parsed_book['file_name']} | "
                f"المقاطع: {len(self.parsed_book['chunks'])} | الكلمات: {self.parsed_book['total_words']} | "
                f"العناوين: H1={h1_cnt}, H2={hc.get(2, 0)}, H3={hc.get(3, 0)}"
            )
            if h1_cnt == 0:
                msg_h1 = "يجب تنسيق الكتاب أولاً: لا توجد أي عناوين رئيسية (Heading 1) داخل الملف."
                self._append_log("⚠️ " + msg_h1)
                self._set_progress(0, "الكتاب يحتاج إلى تنسيق العناوين أولاً", "Heading 1 = 0")
                messagebox.showwarning("تنسيق الكتاب مطلوب", msg_h1)
                self._needs_formatting = True
                return
            self._needs_formatting = False
            has_toc = any(
                any(k in (c.get("text") or "").lower() for k in ("الفهرس", "جدول المحتويات", "فهرس المحتويات", "table of contents", "contents"))
                for c in self.parsed_book["chunks"][:30]
            )
            self._auto_generate_toc = (not has_toc)
            if self._auto_generate_toc:
                self._append_log("ℹ️ لم يُعثر على فهرس مسبق — سيتم توليد جدول محتويات تلقائياً حسب Heading 1/2/3 عند التصدير.")
            est_s = len(self.parsed_book["chunks"]) * 2.5
            self._set_progress(0, "تم تحليل الملف تلقائياً — جاهز للترجمة", f"الوقت التقديري: ~{_fmt_duration(est_s)}")
        except Exception as ex:
            messagebox.showerror("خطأ تحليل الملف", str(ex))

    def _on_pause(self):
        self.stop_event.set()
        self._append_log("تم طلب الإيقاف المؤقت — سيتم التوقف بعد حفظ المقطع الحالي في الكاش.")

    def _on_start_resume(self):
        if self.worker and self.worker.is_alive():
            return
        if not self.parsed_book:
            self._on_analyze()
        if not self.parsed_book:
            return
        if getattr(self, "_needs_formatting", False) or int(self.parsed_book["headings_count"].get(1, 0)) == 0:
            messagebox.showwarning("تنسيق الكتاب مطلوب", "يجب تنسيق الكتاب أولاً: لا توجد أي عناوين رئيسية (Heading 1) داخل الملف.")
            return
        self.active_provider, self._app_api_key = _load_app_api_key_and_provider()
        if not self._app_api_key:
            messagebox.showwarning(
                "لا يوجد مفتاح",
                "لم يُعثر على مفتاح محفوظ في إعدادات البرنامج الرئيسية.\nأضف مفتاح Gemini أو Claude من تبويب الإعدادات في ArabicBookStudio أولاً.",
            )
            return

        self.stop_event.clear()
        self._is_running = True
        self._start_ts = time.time()
        self.worker = threading.Thread(target=self._run_translation, args=(self._app_api_key,), daemon=True)
        self.worker.start()

    def _run_translation(self, api_key: str):
        direction = self.dir_var.get()
        guard_dir = "ar->en" if direction == "ar_to_en" else "en->ar"
        dom1 = self.dom1_var.get()
        dom2 = self.dom2_var.get()
        keep_western_ar = any(k in dom1.lower() for k in ("tech", "sci", "math", "nat", "comp"))

        limit = max(1, int(self.limit_var.get() or 250))
        use_claude = (self.active_provider == "claude") or api_key.startswith("sk-ant-")
        try:
            import ai_models as _am
            model = _am.get_translation_model(use_claude=use_claude)
            escalation_model = _am.get_escalation_model(use_claude=use_claude)
        except Exception:
            model = "claude-3-5-haiku-latest" if use_claude else "gemini-3.5-flash-lite"
            escalation_model = "claude-sonnet-4-20250514" if use_claude else "gemini-2.5-pro"
        g_hash = hashlib.sha256(b"empty_glossary").hexdigest()[:12]

        out_list = []
        audit_rows = []
        quarantined_ids = []
        chunks = self.parsed_book["chunks"]
        if self.calib_var.get():
            chunks = chunks[:4]
            self._append_log("ℹ️ وضع عينة المعايرة مفعّل: سيتم ترجمة أول 4 مقاطع فقط.")

        caller = call_claude_with_retry if use_claude else call_gemini_with_retry
        dmap = load_or_build_discourse_map(
            self.work_dir, self.file_var.get(), chunks, caller, api_key, model, self.stop_event
        )
        discourse_hint = format_discourse_hint(dmap)
        prev_body_src, prev_body_dst = "", ""

        total = max(1, len(chunks))
        processed = 0

        for idx, ch in enumerate(chunks, 1):
            if self.stop_event.is_set():
                self._append_log(f"توقّف مؤقت عند المقطع {idx}/{total}. جميع المقاطع السابقة محفوظة في الكاش.")
                self._set_progress((idx - 1) / total * 100.0, f"متوقف مؤقتاً عند {idx - 1}/{total}", "جاهز للاستئناف")
                break

            usage = self.cache.get_today_usage()
            if usage["requests"] >= limit:
                self._append_log(DAILY_LIMIT_MESSAGE_AR)
                self._set_progress((idx - 1) / total * 100.0, "تم بلوغ السقف اليومي", "أكمل غداً")
                self.root.after(0, lambda: messagebox.showwarning("السقف اليومي", DAILY_LIMIT_MESSAGE_AR))
                break

            clean_src = predecode_arabic_honorifics(ch["text"]) if direction == "ar_to_en" else ch["text"]
            ckey = compute_chunk_key(clean_src, direction, dom1, dom2, PROMPT_VERSION, model, g_hash)
            cached = self.cache.get_chunk(ckey)
            if cached and cached.get("status") == "done":
                c_dst = (cached.get("dst_text") or "").strip()
                c_ok = True
                if _V2_GUARDS_READY:
                    c_st, _c_iss = run_zero_token_guards(ch["chunk_id"], clean_src, c_dst, [], guard_dir)
                    c_ok = is_cacheable_status(c_st)
                if c_ok and c_dst:
                    out_list.append({**ch, "text": clean_src, "dst_text": c_dst})
                    audit_rows.append({"chunk_id": ch["chunk_id"], "page_number": idx, "status": "ready", "issues": []})
                    if ch.get("kind") == "body":
                        prev_body_src, prev_body_dst = clean_src, c_dst
                    self._append_log(f"[{idx}/{total}] من الكاش: {ch['chunk_id']}")
                    self._set_progress(idx / total * 100.0, f"جاري الترجمة ({idx}/{total}) — من الكاش", "متابعة سريعة")
                    continue
                self.cache.delete_chunk(ckey)

            # قفل الوسوم والمقتبسات قبل الإرسال (AST/XML Lock) + سياق الفقرة السابقة أو جملة الهامش
            send_text = clean_src
            vault = {}
            if self.locker is not None:
                send_text, vault = self.locker.lock(clean_src, quarantine_quotes=True)

            ctx_block = build_context_block(
                kind=ch.get("kind", "body"),
                prev_src=prev_body_src,
                prev_dst=prev_body_dst,
                footnote_context=ch.get("context", ""),
                discourse_hint=discourse_hint,
            )
            chunk_sys_prompt = build_system_prompt(
                dom1, dom2, direction, active_lock_tokens=sorted(vault.keys())
            ) + INTEGRITY_ADDENDUM + ctx_block
            dyn_max = max(2048, min(8192, int(len(send_text) * 2.5) + 1024))

            def _eval_text(raw_t: str):
                d_txt = (raw_t or "").strip()
                st, iss = "ready", []
                if _V2_GUARDS_READY and self.locker is not None:
                    d_txt, miss, dups = self.locker.unlock_with_report(d_txt, vault)
                    d_txt = normalize_footnote_brackets(d_txt)
                    d_txt = normalize_numerals_smart(d_txt, direction=guard_dir, keep_western_in_arabic=keep_western_ar)
                    st, iss = run_zero_token_guards(ch["chunk_id"], clean_src, d_txt, miss, guard_dir, duplicate_locks=dups)
                return d_txt, st, iss

            res = caller(
                api_key=api_key,
                system_prompt=chunk_sys_prompt,
                user_text=send_text,
                model=model,
                on_status=self._append_log,
                stop_event=self.stop_event,
                max_output_tokens=dyn_max,
            )
            if res.get("paused"):
                self._append_log("تم الإيقاف المؤقت بنجاح.")
                break
            if not res.get("ok"):
                quarantined_ids.append(ch["chunk_id"])
                self._append_log(f"[{idx}/{total}] فشل {ch['chunk_id']}: {res.get('error')}")
                continue

            best_raw = (res.get("text") or "").strip()
            dst, status, issues = _eval_text(best_raw)
            best_rank = rank_translation_candidate(status, issues, len(clean_src), dst)
            tok_in = int(res.get("tokens_in", 0) or 0)
            tok_out = int(res.get("tokens_out", 0) or 0)

            # بوابة تدقيق انتقائية (Selective Gate 2) للمقاطع المعقدة فقط مع الاحتفاظ بالمرشح الأفضل
            if is_cacheable_status(status) and is_complex_chunk(clean_src, status):
                g2_prompt = (
                    chunk_sys_prompt
                    + "\n\n[البوابة 2 — تدقيق دقة انتقائي]: راجع الترجمة التالية مقابل الأصل، صحّح فقط خطأ المعنى أو النفي أو الضمائر أو الوسوم دون إضافة شرح أو بتر، وأعد النص المدقق كاملاً فقط."
                )
                g2_res = caller(
                    api_key=api_key,
                    system_prompt=g2_prompt,
                    user_text=f"الأصل:\n{send_text}\n\nالترجمة:\n{best_raw}",
                    model=model,
                    on_status=self._append_log,
                    stop_event=self.stop_event,
                    max_output_tokens=dyn_max,
                )
                if g2_res.get("ok"):
                    tok_in += int(g2_res.get("tokens_in", 0) or 0)
                    tok_out += int(g2_res.get("tokens_out", 0) or 0)
                    g2_dst, g2_st, g2_iss = _eval_text(g2_res.get("text", ""))
                    g2_rank = rank_translation_candidate(g2_st, g2_iss, len(clean_src), g2_dst)
                    if g2_rank <= best_rank:
                        dst, status, issues, best_rank = g2_dst, g2_st, g2_iss, g2_rank

            # تصعيد تلقائي لنموذج أقوى (Pro / Sonnet) عند وجود خلل حرج مع الاحتفاظ بالمرشح الأفضل
            if not is_cacheable_status(status):
                err_notes = "; ".join(i.message for i in issues)
                self._append_log(f"   ⬆️ تصعيد {ch['chunk_id']} إلى النموذج الأقوى ({escalation_model})...")
                retry_res = caller(
                    api_key=api_key,
                    system_prompt=chunk_sys_prompt + f"\n[إصلاح إلزامي]: {err_notes}. أعد ترجمة النص كاملاً بدقة دون بتر أو وسوم مخترعة.",
                    user_text=send_text,
                    model=escalation_model,
                    on_status=self._append_log,
                    stop_event=self.stop_event,
                    max_output_tokens=dyn_max,
                )
                if retry_res.get("ok"):
                    tok_in += int(retry_res.get("tokens_in", 0) or 0)
                    tok_out += int(retry_res.get("tokens_out", 0) or 0)
                    r_dst, r_st, r_iss = _eval_text(retry_res.get("text", ""))
                    r_rank = rank_translation_candidate(r_st, r_iss, len(clean_src), r_dst)
                    if r_rank < best_rank:
                        dst, status, issues, best_rank = r_dst, r_st, r_iss, r_rank

            if status != "ready":
                self._append_log(f"   ⚠️ ملاحظة تدقيق ({status}) في {ch['chunk_id']}: {len(issues)} تنبيه")

            if is_cacheable_status(status):
                self.cache.save_chunk(
                    ckey, ch["chunk_id"], ch["kind"], ch["level"], clean_src, dst, "done",
                    [i.message for i in issues], tok_in, tok_out,
                )
                if ch.get("kind") == "body":
                    prev_body_src, prev_body_dst = clean_src, dst
            else:
                quarantined_ids.append(ch["chunk_id"])
                self._append_log(f"   ⛔ لم يُحفظ {ch['chunk_id']} في الكاش (فشل حرج يتطلب إعادة ترجمة).")

            out_list.append({**ch, "text": clean_src, "dst_text": dst})
            audit_rows.append({
                "chunk_id": ch["chunk_id"],
                "page_number": ch.get("page_number") or idx,
                "orig_page": ch.get("page_number") or idx,
                "word_para_index": idx,
                "kind": ch.get("kind", "body"),
                "source_text": clean_src,
                "target_text": dst,
                "status": status,
                "issues": [i.__dict__ for i in issues],
            })
            processed += 1
            elapsed = time.time() - self._start_ts
            avg = elapsed / max(1, processed)
            rem = avg * max(0, total - idx)
            self._set_progress(
                idx / total * 100.0,
                f"جاري الترجمة ({idx}/{total}) — {ch['chunk_id']}",
                f"المتبقي: ~{_fmt_duration(rem)}",
            )
            self._append_log(f"[{idx}/{total}] تمت معالجة {ch['chunk_id']} ({status}) (منقضي: {_fmt_duration(elapsed)})")
            self.root.after(0, self._refresh_usage_label)

        self._is_running = False
        self.translated_chunks = out_list
        self.audit_results = audit_rows
        self.quarantined_ids = quarantined_ids
        done_cnt = len(self.translated_chunks)

        if quarantined_ids:
            try:
                (self.work_dir / "retranslate_queue.json").write_text(
                    _json.dumps({"file": self.file_var.get(), "failed_chunk_ids": quarantined_ids}, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass

        if _V2_GUARDS_READY and audit_rows:
            try:
                rep_path = AuditDiffReporter().generate(
                    work_dir=self.work_dir,
                    results=audit_rows,
                    book_title=self.parsed_book.get("file_name", "ArabicBookStudio"),
                )
                self._append_log(f"✓ تم توليد تقرير التدقيق المصنّف: {rep_path}")
            except Exception as ex:
                self._append_log(f"⚠️ تعذر توليد audit_diff.html: {ex}")

        if done_cnt == total and not quarantined_ids:
            self._set_progress(100.0, f"اكتملت الترجمة ({done_cnt}/{total})", f"المدة: {_fmt_duration(time.time() - self._start_ts)}")
        elif quarantined_ids:
            self._set_progress(
                done_cnt / total * 100.0,
                f"بوابة النشر موقوفة: {len(quarantined_ids)} مقطع حرج يحتاج إعادة ترجمة",
                "راجع audit_diff.html",
            )
        self._append_log(f"انتهت الجلسة — المقاطع المعالجة: {done_cnt} / {total} | المقاطع المحجورة: {len(quarantined_ids)}")

    def _on_export(self):
        if not self.translated_chunks:
            messagebox.showwarning("تنبيه", "لا توجد مقاطع مترجمة جاهزة للتصدير بعد.")
            return
        blocked = [r["chunk_id"] for r in (self.audit_results or []) if r.get("status") == "fn_missing"]
        if blocked:
            messagebox.showerror(
                "بوابة النشر موقوفة",
                f"يُمنع تصدير نسخة النشر لوجود {len(blocked)} مقطع حرج (تسرّب وسوم أو بتر أو نقص هوامش):\n"
                + ", ".join(blocked[:15])
                + "\n\nيرجى إعادة ترجمة المقاطع المذكورة ومراجعة audit_diff.html أولاً.",
            )
            return
        out_dir = filedialog.askdirectory(title="اختر مجلد حفظ المخرجات (Word + EPUB3)")
        if not out_dir:
            return
        direction = self.dir_var.get()
        meta = (self.parsed_book or {}).get("metadata") or {}
        stem = Path(self.file_var.get()).stem + ("_EN" if direction == "ar_to_en" else "_AR")
        book_title = (meta.get("title") or "").strip() or stem
        author = (meta.get("author") or "").strip()
        editor = (meta.get("editor") or "").strip()
        try:
            d_out = export_translated_docx(
                self.translated_chunks, Path(out_dir) / f"{stem}.docx", direction, book_title,
                author=author, editor=editor,
            )
            e_out = export_translated_epub3(
                self.translated_chunks, Path(out_dir) / f"{stem}.epub", direction, book_title,
                author=author, editor=editor,
            )
            extra_msg = ""
            if _V2_GUARDS_READY and self.audit_results:
                a_out = AuditDiffReporter().generate(
                    work_dir=Path(out_dir),
                    results=self.audit_results,
                    book_title=stem,
                    filename=f"{stem}_audit_diff.html",
                    word_filename=f"{stem}.docx",
                )
                extra_msg = f"\n  - {a_out}"
            self._append_log(f"تم التصدير بنجاح:\n  - {d_out}\n  - {e_out}{extra_msg}")
            messagebox.showinfo("اكتمل التصدير", f"تم تصدير:\n{d_out.name}\n{e_out.name}" + (f"\n{stem}_audit_diff.html" if extra_msg else ""))
        except Exception as ex:
            messagebox.showerror("خطأ التصدير", str(ex))


def launch_translation_studio(master=None):
    app = TranslationStudioWindow(master)
    if master is None:
        app.root.mainloop()
    return app