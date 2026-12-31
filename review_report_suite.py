# -*- coding: utf-8 -*-
"""
ArabicBookStudio v2.8.1 — Unified Self-Contained Review & Alignment Report Suite
================================================================================
Generates clean, luxury, reviewer-friendly HTML5 audit & alignment reports for:
  1. Digitization (الرقمنة من PDF إلى Word/EPUB) — with original PDF page previews
  2. Translation (الترجمة العربية/الإنجليزية) — with full side-by-side original <-> Word mapping
  3. Scientific Study Notes (المذكرات العلمية للمنصات) — with MathML rendering & Q&A checks

Design goal:
  Completely eliminates the need to reopen the original book/PDF to locate which
  original page corresponds to which paragraph in the exported Word (.docx) file.
"""

from __future__ import annotations

import base64
import datetime as _dt
import html as _html
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# 1. Plain Arabic Reviewer Catalog (No Cryptic Technical Jargon)
# ---------------------------------------------------------------------------

# code -> (Arabic Title, Category Key, Action Hint for Reviewer)
HUMAN_ISSUE_CATALOG: Dict[str, Tuple[str, str, str]] = {
    # Translation & Gate Guards
    "TAG_MISSING": ("نقص في وسم أو رقم حاشية", "footnotes", "تأكد من وجود رقم الحاشية في النص المترجم ومطابقته للأصل."),
    "TAG_LEAK": ("تسرّب رمز تنسيق داخل النص", "translation", "أعد ترجمة المقطع أو احذف الرمز البرمجي المتسرب من ملف Word."),
    "TAG_DUP": ("تكرار رقم حاشية أو وسم", "footnotes", "احذف التكرار الزائد وتأكد من تسلسل أرقام الحواشي."),
    "FN_MISSING": ("نقص حاشية سفلية أو إحالة", "footnotes", "أضف الحاشية المفقودة أو اربط الإحالة بالهامش الصحيح في Word."),
    "fn_missing": ("فشل حرج (نقص حاشية أو تسرّب أو بتر)", "footnotes", "أعد ترجمة هذا المقطع قبل اعتماد ملف النشر النهائي."),
    "TRUNCATED": ("انقطاع أو بتر في النص المُترجَم", "translation", "قارن النص بالأصل وأكمل الجزء المبتور أو أعد ترجمة المقطع."),
    "SYSTEM_LEAK": ("عبارة نظامية متسللة من الذكاء الاصطناعي", "translation", "احذف العبارة المتسللة وأعد ترجمة المقطع من الأصل."),
    "UNTRANSLATED_AR": ("عبارة عربية بقيت دون ترجمة", "translation", "ترجم العبارة المتبقية بما يناسب السياق العلمي للكتاب."),
    "NUM_MISMATCH": ("اختلاف في الأرقام أو التواريخ عن الأصل", "text", "طابق الأرقام والتواريخ والنسب المئوية مع النص الأصلي بدقة."),
    "TERM_DRIFT": ("تباين في المصطلح المعتمد", "translation", "وحّد المصطلح وفق معجم الكتاب المعتمد."),
    "LENGTH_ANOMALY": ("تفاوت ملحوظ في طول الترجمة", "translation", "تحقق من عدم وجود حذف أو زيادة غير مبررة مقارنة بالأصل."),
    "AI_AUDIT_WARN": ("ملاحظة تدقيق تحريري آلي", "translation", "راجع الصياغة السياقية وتأكد من سلاسة الأسلوب ودقته."),
    # Digitization / OCR Scholarly Checks
    "contextual_guess": ("تقدير سياقي يحتاج تأكيداً", "text", "قارن الكلمة بصورة الصفحة الأصلية المعروضة بجانبها."),
    "visual_check": ("تحقق بصري وتصحيح OCR", "text", "تأكد من مطابقة التصحيح البصري للصورة الأصلية."),
    "footnote_mismatch": ("تباين بين إحالات المتن والحواشي", "footnotes", "راجع أرقام الحواشي في الصفحة وتأكد من اكتمال نص كل حاشية."),
    "typo_fix": ("تصحيح إملائي أو طباعي", "text", "اطّلع سريعاً على التعديل للتأكد من مطابقته للأصل."),
    "ocr_integrity": ("تنبيه سلامة تفريغ الصفحة", "text", "افحص صورة الصفحة الأصلية وتأكد من عدم سقوط سطر أو فقرة."),
    # Scientific Notes / EdTech Checks
    "UNBALANCED_MATH_DELIMITER": ("علامة معادلة رياضية ($) غير مغلقة", "math", "أغلق علامة المعادلة وتحقق من ظهورها بشكل سليم في Word."),
    "UNBALANCED_LATEX_BRACES": ("أقواس معادلة رياضية غير متوازنة", "math", "راجع البسط والمقام والأسس في المعادلة داخل Word."),
    "ARABIC_INSIDE_EXPONENT": ("احتمال التباس قراءة في أس المعادلة", "math", "طابق الأس أو الرمز الرياضي مع الصفحة الأصلية."),
    "MISSING_ANSWER_KEY": ("سؤال بدون مفتاح إجابة مرتبط", "math", "أضف الإجابة النموذجية ليظهر السؤال مكتملًا في بنك الأسئلة."),
    "LOW_DPI_ASSET": ("صورة أو رسم بدقة منخفضة", "images", "يُنصح باستبدال الشكل بنسخة أوضح عالية الدقة قبل النشر."),
}

CATEGORY_LABELS: Dict[str, str] = {
    "all": "كل التصنيفات",
    "footnotes": "الهوامش والحواشي",
    "math": "المعادلات والأسئلة العلمية",
    "translation": "الترجمة والاكتمال",
    "text": "التدقيق اللغوي والرقمنة",
    "images": "الصور والرسوم",
}

SEVERITY_META: Dict[str, Tuple[str, str, str, int]] = {
    # key -> (Arabic Label, Accent Color, Soft BG, Sort Order)
    "critical": ("حرج — يوقف النشر", "#B91C1C", "#FEF2F2", 0),
    "warning": ("تنبيه يحتاج مراجعة", "#B45309", "#FFFBEB", 1),
    "info": ("تعديل / ملاحظة مرجعية", "#1D4ED8", "#EFF6FF", 2),
    "ok": ("سليم وجاهز", "#15803D", "#F0FDF4", 3),
}


def humanize_issue_code(code: str, fallback_msg: str = "") -> Tuple[str, str, str]:
    """Returns (Arabic human title, category key, reviewer action hint)."""
    raw = (code or "").strip()
    if raw in HUMAN_ISSUE_CATALOG:
        return HUMAN_ISSUE_CATALOG[raw]
    low = raw.lower()
    for k, val in HUMAN_ISSUE_CATALOG.items():
        if k.lower() == low:
            return val
    # Keyword heuristics for legacy Arabic digitization kinds
    if any(w in raw for w in ("هامش", "حاشية", "إحالة", "footnote")):
        return (raw or "ملاحظة في الحواشي السفلية", "footnotes", "تحقق من تطابق رقم الإحالة مع نص الحاشية في Word.")
    if any(w in raw for w in ("معادلة", "رياضي", "كيمي", "math", "formula")):
        return (raw or "ملاحظة في المعادلات والرموز", "math", "طابق الرموز والأرقام والإشارات والوحدات مع الأصل.")
    if any(w in raw for w in ("صورة", "رسم", "شكل", "dpi", "image")):
        return (raw or "ملاحظة في الصور والرسوم", "images", "افحص وضوح الشكل وموقعه بجانب التعليق.")
    if any(w in raw for w in ("بصر", "تخمين", "سياق", "إملاء", "طباع", "تصحيح")):
        return (raw, "text", "قارن العبارة بصورة الصفحة الأصلية المعروضة بجانبها.")
    return (raw or fallback_msg[:55] or "ملاحظة مراجعة", "text", "راجع الموضع المحدد في Word باستخدام زر نسخ عبارة البحث.")


def extract_word_search_phrase(text: str, max_words: int = 7) -> str:
    """
    Extracts a clean, searchable phrase (5-7 words) from exported text so the
    reviewer can paste it into Word's Ctrl+F and jump straight to the paragraph.
    """
    if not text:
        return ""
    s = str(text)
    # Strip HTML tags, lock markers, and display math delimiters
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\[\[[^\]]+\]\]", " ", s)
    s = re.sub(r"\$\$[\s\S]+?\$\$|\$[^$]+\$", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        s = re.sub(r"\s+", " ", str(text)).strip()
    words = s.split(" ")
    phrase = " ".join(words[:max_words]).strip(" ،,:;.-()[]\"'")
    if len(phrase) > 75:
        phrase = phrase[:75].rsplit(" ", 1)[0]
    return phrase


def _safe_render_content(text: str, render_mathml: bool = False) -> str:
    if not text:
        return '<span class="empty-txt">—</span>'
    if render_mathml:
        try:
            import edtech_scientific_suite as _eds
            return _eds.render_text_with_mathml(text).replace("\n", "<br/>")
        except Exception:
            pass
    return _html.escape(str(text)).replace("\n", "<br/>")


# ---------------------------------------------------------------------------
# 2. Unified Self-Contained HTML5 Review & Alignment Report Renderer
# ---------------------------------------------------------------------------

def render_unified_review_report(
    output_path: Path,
    *,
    mode: str,  # "digitization" | "translation" | "scientific"
    book_title: str,
    word_filename: str = "",
    issues: Sequence[Dict[str, Any]] = (),
    alignment_items: Sequence[Dict[str, Any]] = (),
    discourse_map: Optional[Dict[str, Any]] = None,
    blocked_ids: Sequence[str] = (),
    brand_primary: str = "#12382D",
    brand_accent: str = "#C89B3C",
    extra_meta_badges: Sequence[str] = (),
) -> Path:
    """
    Renders a single unified, clean, self-contained HTML5 Review & Alignment Report.

    `issues` items schema (flexible):
      {
        "id": "ISS_001",
        "severity": "critical" | "warning" | "info",
        "code": "...",
        "title_ar": "...",         # optional override
        "category": "...",         # optional override
        "message": "...",
        "action_hint": "...",      # optional override
        "orig_page": 14,
        "word_ref": "فقرة Word #32",
        "section": "الوحدة الأولى",
        "source_text": "...",
        "exported_text": "...",
        "search_phrase": "...",
        "image_data_uri": "data:image/jpeg;base64,...",
      }

    `alignment_items` items schema (Full Page/Paragraph Map — Original <-> Word):
      {
        "index": 1,
        "orig_page": 1,
        "word_ref": "فقرات Word #1 – #6",
        "section": "الفصل الأول",
        "kind_label": "صفحة كتاب" | "فقرة مترجمة" | "قانون" | ...,
        "status": "ok" | "warning" | "critical",
        "source_text": "...",
        "exported_text": "...",
        "footnotes_text": "...",
        "search_phrase": "...",
        "image_data_uri": "data:image/jpeg;base64,...",
        "issue_count": 0,
      }
    """
    mode_titles = {
        "digitization": ("تقرير المراجعة والمطابقة الشامل — بعد الرقمنة", "مطابقة مباشرة بين صفحات الكتاب الأصلي (PDF) وملف Word المُصدّر"),
        "translation": ("تقرير المراجعة والمطابقة الشامل — بعد الترجمة", "مقارنة كاملة جنباً إلى جنب بين النص الأصلي والنص المُترجَم في Word دون فتح الملف الأصلي"),
        "scientific": ("تقرير التدقيق والمطابقة الشامل — المذكرات العلمية", "تحقق كامل للمعادلات والوحدات وبنك الأسئلة مع مطابقة صفحات الأصل وملف Word"),
    }
    report_title, report_subtitle = mode_titles.get(mode, mode_titles["digitization"])
    render_math = (mode == "scientific")

    # Normalize and sort issues by priority then original page
    norm_issues: List[Dict[str, Any]] = []
    for idx, raw in enumerate(issues or [], start=1):
        sev = str(raw.get("severity") or "info").lower().strip()
        if sev not in ("critical", "warning", "info"):
            sev = "info"
        code = str(raw.get("code") or "").strip()
        h_title, h_cat, h_hint = humanize_issue_code(code, str(raw.get("message") or ""))
        title_ar = str(raw.get("title_ar") or h_title)
        cat = str(raw.get("category") or h_cat)
        hint = str(raw.get("action_hint") or h_hint)
        orig_pg = raw.get("orig_page") or raw.get("page_number") or raw.get("page") or 0
        try:
            orig_pg_int = int(re.sub(r"[^\d]", "", str(orig_pg)) or 0)
        except Exception:
            orig_pg_int = 0
        exp_txt = str(raw.get("exported_text") or raw.get("target_excerpt") or raw.get("after") or "")
        src_txt = str(raw.get("source_text") or raw.get("source_excerpt") or raw.get("before") or "")
        search_ph = str(raw.get("search_phrase") or extract_word_search_phrase(exp_txt or src_txt))

        norm_issues.append({
            "id": str(raw.get("id") or f"ISS_{idx:04d}"),
            "severity": sev,
            "code": code,
            "title_ar": title_ar,
            "category": cat,
            "message": str(raw.get("message") or title_ar),
            "action_hint": hint,
            "orig_page": orig_pg_int,
            "orig_page_label": str(orig_pg) if str(orig_pg).strip() not in ("", "0") else "—",
            "word_ref": str(raw.get("word_ref") or (f"المقطع {raw.get('chunk_id')}" if raw.get("chunk_id") else "راجع عبر البحث السريع")),
            "section": str(raw.get("section") or ""),
            "source_text": src_txt,
            "exported_text": exp_txt,
            "search_phrase": search_ph,
            "image_data_uri": str(raw.get("image_data_uri") or ""),
        })

    norm_issues.sort(key=lambda x: (SEVERITY_META.get(x["severity"], ("", "", "", 2))[3], x["orig_page"]))

    crit_cnt = sum(1 for x in norm_issues if x["severity"] == "critical")
    warn_cnt = sum(1 for x in norm_issues if x["severity"] == "warning")
    info_cnt = sum(1 for x in norm_issues if x["severity"] == "info")
    total_aligned = len(alignment_items or [])
    clean_aligned = sum(1 for a in (alignment_items or []) if str(a.get("status") or "ok") == "ok")
    qa_score = max(0, 100 - crit_cnt * 12 - warn_cnt * 2) if (crit_cnt or warn_cnt) else 100

    if crit_cnt > 0 or blocked_ids:
        overall_badge = '<span class="pub-badge pub-block">⛔ يتطلب معالجة حرجة قبل النشر</span>'
    elif warn_cnt > 0:
        overall_badge = '<span class="pub-badge pub-warn">⚠️ جاهز بعد مراجعة التنبيهات السريعة</span>'
    else:
        overall_badge = '<span class="pub-badge pub-ok">✅ سليم وجاهز للنشر بنسبة 100%</span>'

    stop_banner = ""
    if crit_cnt > 0 or blocked_ids:
        b_list = ", ".join(_html.escape(str(x)) for x in list(blocked_ids)[:25])
        extra_b = f" (+{len(blocked_ids) - 25} أخرى)" if len(blocked_ids) > 25 else ""
        b_line = f'<div class="blocked-chips">المواضع الموقوفة: <code>{b_list}{extra_b}</code></div>' if b_list else ""
        stop_banner = f"""
        <div class="stop-banner" data-status="Export Blocked">
          <strong>⛔ بوابة النشر موقوفة (Export Blocked):</strong> توجد <b>{max(crit_cnt, len(blocked_ids))}</b> ملاحظة حرجة يجب معالجتها قبل اعتماد النسخة النهائية للنشر.
          استخدم فلتر <b>«حرج»</b> بالأسفل ثم اضغط <b>«🔍 نسخ للبحث في Word»</b> للوصول المباشر لكل موضع في ثوانٍ.
          {b_line}
        </div>"""

    # Build Tab 1: Issues & Edits Cards
    issue_cards_html: List[str] = []
    for idx, iss in enumerate(norm_issues, start=1):
        sev_lbl, sev_fg, sev_bg, _ = SEVERITY_META.get(iss["severity"], SEVERITY_META["info"])
        cat_lbl = CATEGORY_LABELS.get(iss["category"], "مراجعة عامة")
        img_html = ""
        if iss["image_data_uri"]:
            img_html = (
                f'<div class="img-col">'
                f'<div class="col-lbl">📷 صورة الموضع من الأصل (انقر للتكبير)</div>'
                f'<img src="{iss["image_data_uri"]}" class="thumb-img" alt="صورة الأصل ص {iss["orig_page_label"]}" onclick="openLightbox(this.src, \'صفحة الأصل {iss["orig_page_label"]}\')" />'
                f'</div>'
            )
        sec_pill = f'<span class="loc-pill loc-sec">📂 {_html.escape(iss["section"])}</span>' if iss["section"] else ""
        src_col_title = "النص الأصلي (قبل المراجعة)" if mode != "translation" else "النص الأصلي (قبل الترجمة)"
        dst_col_title = "النص المُصدّر في ملف Word"
        s_phrase_attr = _html.escape(iss["search_phrase"], quote=True)
        copy_full_attr = _html.escape(iss["exported_text"] or iss["source_text"], quote=True)
        search_blob = _html.escape(
            f"{iss['orig_page_label']} {iss['word_ref']} {iss['section']} {iss['title_ar']} {iss['message']} {iss['source_text']} {iss['exported_text']}".lower(),
            quote=True,
        )

        grid_cls = "cmp-grid has-img" if img_html else "cmp-grid"
        issue_cards_html.append(f"""
        <article class="rev-card" data-tab="issues" data-id="{_html.escape(iss['id'])}" data-sev="{iss['severity']}" data-cat="{iss['category']}" data-search="{search_blob}">
          <div class="card-head" style="border-right-color:{sev_fg}; background:{sev_bg};">
            <div class="head-right">
              <span class="sev-pill" style="background:{sev_fg};">#{idx} • {sev_lbl}</span>
              <span class="cat-pill">{cat_lbl}</span>
              <strong class="iss-title">{_html.escape(iss['title_ar'])}</strong>
            </div>
            <label class="done-toggle" title="تأشير بعد الانتهاء من مراجعة هذا البند">
              <input type="checkbox" class="rev-check" data-check-id="iss_{_html.escape(iss['id'])}" onchange="onCheckToggle(this)" />
              <span>تمت المراجعة</span>
            </label>
          </div>
          <div class="loc-strip">
            <span class="loc-pill loc-orig">📄 صفحة الأصل: <b>{_html.escape(iss['orig_page_label'])}</b></span>
            <span class="loc-pill loc-word">📝 الموضع في Word: <b>{_html.escape(iss['word_ref'])}</b></span>
            {sec_pill}
            <div class="loc-actions">
              <button type="button" class="act-btn primary" data-copy="{s_phrase_attr}" onclick="copyFromAttr(this, 'تم نسخ عبارة البحث — اضغط Ctrl+F في Word وألصقها')">🔍 نسخ للبحث في Word (Ctrl+F)</button>
              <button type="button" class="act-btn" data-copy="{copy_full_attr}" onclick="copyFromAttr(this, 'تم نسخ النص بالكامل')">📋 نسخ النص</button>
            </div>
          </div>
          <div class="iss-body">
            <div class="iss-msg">{_html.escape(iss['message'])}</div>
            <div class="hint-line">💡 <b>ماذا تفعل؟</b> {_html.escape(iss['action_hint'])}</div>
            <div class="{grid_cls}">
              {img_html}
              <div class="txt-col">
                <div class="col-lbl">{src_col_title}</div>
                <div class="txt-box src-box" dir="auto">{_safe_render_content(iss['source_text'], render_mathml=render_math)}</div>
              </div>
              <div class="txt-col">
                <div class="col-lbl">{dst_col_title}</div>
                <div class="txt-box dst-box" dir="auto">{_safe_render_content(iss['exported_text'], render_mathml=render_math)}</div>
              </div>
            </div>
          </div>
        </article>""")

    if not issue_cards_html:
        issue_cards_html.append(
            '<div class="empty-state">🎉 <strong>لا توجد أي أخطاء أو ملاحظات معلّقة!</strong><br/>'
            'يمكنك استعراض <b>«فهرس مطابقة الصفحات الشامل (الأصل ↔ Word)»</b> من التبويب الثاني للاطمئنان على كل صفحة دون الحاجة لفتح الملف الأصلي.</div>'
        )

    # Build Tab 2: Complete Original <-> Word Page/Paragraph Alignment Map
    align_cards_html: List[str] = []
    page_jump_opts: List[str] = ['<option value="">الانتقال السريع إلى صفحة الأصل...</option>']
    seen_jump_pages = set()

    for idx, item in enumerate(alignment_items or [], start=1):
        st_key = str(item.get("status") or "ok").lower()
        if st_key not in SEVERITY_META:
            st_key = "ok"
        st_lbl, st_fg, st_bg, _ = SEVERITY_META[st_key]
        orig_pg = str(item.get("orig_page") or idx)
        word_ref = str(item.get("word_ref") or f"فقرة Word #{idx}")
        section = str(item.get("section") or "")
        kind_lbl = str(item.get("kind_label") or ("صفحة" if mode == "digitization" else "مقطع"))
        src_txt = str(item.get("source_text") or "")
        exp_txt = str(item.get("exported_text") or "")
        fn_txt = str(item.get("footnotes_text") or "")
        img_uri = str(item.get("image_data_uri") or "")
        s_phrase = str(item.get("search_phrase") or extract_word_search_phrase(exp_txt or src_txt))

        anchor_id = f"align-p-{orig_pg}-{idx}"
        if orig_pg not in seen_jump_pages:
            seen_jump_pages.add(orig_pg)
            sec_short = f" — {section[:28]}" if section else ""
            page_jump_opts.append(f'<option value="{anchor_id}">صفحة الأصل {orig_pg} ({word_ref}){_html.escape(sec_short)}</option>')

        img_html = ""
        if img_uri:
            img_html = (
                f'<div class="img-col">'
                f'<div class="col-lbl">📷 صورة صفحة الأصل ({_html.escape(orig_pg)}) — انقر للتكبير</div>'
                f'<img src="{img_uri}" class="thumb-img page-thumb" loading="lazy" alt="صفحة الأصل {_html.escape(orig_pg)}" onclick="openLightbox(this.src, \'صفحة الأصل {_html.escape(orig_pg)} — {_html.escape(word_ref)}\')" />'
                f'</div>'
            )

        fn_html = ""
        if fn_txt.strip():
            fn_html = f'<div class="fn-strip"><b>📌 الحواشي والهوامش السفلية في هذه الصفحة:</b><div dir="auto">{_safe_render_content(fn_txt, render_mathml=render_math)}</div></div>'

        sec_pill = f'<span class="loc-pill loc-sec">📂 {_html.escape(section)}</span>' if section else ""
        s_phrase_attr = _html.escape(s_phrase, quote=True)
        copy_exp_attr = _html.escape(exp_txt or src_txt, quote=True)
        search_blob = _html.escape(
            f"{orig_pg} {word_ref} {section} {kind_lbl} {src_txt} {exp_txt} {fn_txt}".lower(),
            quote=True,
        )

        # For digitization: show Original Page Image (if available) + Exported Word Text (and source if distinct)
        if mode == "digitization" and img_html and (not src_txt or src_txt.strip() == exp_txt.strip()):
            cols_html = (
                f'<div class="cmp-grid two-img">'
                f'{img_html}'
                f'<div class="txt-col"><div class="col-lbl">📝 النص المُفرّغ والمُصدّر في ملف Word ({_html.escape(word_ref)})</div>'
                f'<div class="txt-box dst-box" dir="auto">{_safe_render_content(exp_txt, render_mathml=render_math)}</div>'
                f'{fn_html}</div></div>'
            )
        else:
            grid_cls = "cmp-grid has-img" if img_html else "cmp-grid"
            l_title = "النص الأصلي" if mode == "translation" else "الأصل / المسودة"
            r_title = f"النص المُصدّر في ملف Word ({_html.escape(word_ref)})"
            cols_html = (
                f'<div class="{grid_cls}">'
                f'{img_html}'
                f'<div class="txt-col"><div class="col-lbl">{l_title}</div>'
                f'<div class="txt-box src-box" dir="auto">{_safe_render_content(src_txt or exp_txt, render_mathml=render_math)}</div></div>'
                f'<div class="txt-col"><div class="col-lbl">{r_title}</div>'
                f'<div class="txt-box dst-box" dir="auto">{_safe_render_content(exp_txt, render_mathml=render_math)}</div>'
                f'{fn_html}</div></div>'
            )

        align_cards_html.append(f"""
        <article class="rev-card align-card" id="{anchor_id}" data-tab="alignment" data-id="AL_{idx}" data-sev="{st_key}" data-cat="all" data-search="{search_blob}">
          <div class="card-head" style="border-right-color:{st_fg}; background:{st_bg};">
            <div class="head-right">
              <span class="sev-pill" style="background:{st_fg};">{st_lbl}</span>
              <span class="cat-pill">{_html.escape(kind_lbl)}</span>
              <strong class="iss-title">صفحة الأصل {_html.escape(orig_pg)} ⇄ {_html.escape(word_ref)}</strong>
            </div>
            <label class="done-toggle">
              <input type="checkbox" class="rev-check" data-check-id="al_{idx}" onchange="onCheckToggle(this)" />
              <span>تمت المطابقة</span>
            </label>
          </div>
          <div class="loc-strip">
            <span class="loc-pill loc-orig">📄 صفحة الأصل: <b>{_html.escape(orig_pg)}</b></span>
            <span class="loc-pill loc-word">📝 الموضع في Word: <b>{_html.escape(word_ref)}</b></span>
            {sec_pill}
            <div class="loc-actions">
              <button type="button" class="act-btn primary" data-copy="{s_phrase_attr}" onclick="copyFromAttr(this, 'تم نسخ عبارة البحث — اضغط Ctrl+F في Word وألصقها')">🔍 نسخ للبحث في Word (Ctrl+F)</button>
              <button type="button" class="act-btn" data-copy="{copy_exp_attr}" onclick="copyFromAttr(this, 'تم نسخ نص الصفحة بالكامل')">📋 نسخ النص</button>
            </div>
          </div>
          <div class="iss-body">{cols_html}</div>
        </article>""")

    if not align_cards_html:
        align_cards_html.append('<div class="empty-state">لا تتوفر بيانات مطابقة صفحات مفصّلة لهذه الجلسة.</div>')

    # Optional Discourse / Entity Map accordion (only for translation when populated)
    discourse_html = ""
    if discourse_map:
        d_json = _html.escape(json.dumps(discourse_map, ensure_ascii=False, indent=2))
        discourse_html = f"""
        <details class="discourse-box">
          <summary>🗺️ خريطة الضمائر والمصطلحات الموحدة للكتاب (للمرجعية التحريرية)</summary>
          <pre dir="ltr">{d_json}</pre>
        </details>"""

    word_chip = f'<span class="meta-chip">📝 ملف Word المطابق: <b>{_html.escape(word_filename)}</b></span>' if word_filename else ""
    extra_chips = "".join(f'<span class="meta-chip">{_html.escape(b)}</span>' for b in extra_meta_badges if b)
    now_str = _dt.datetime.now().strftime("%Y-%m-%d  %H:%M")
    storage_key = f"abs_review_v281_{re.sub(r'[^a-zA-Z0-9_]+', '_', book_title)[:45]}"
    default_tab = "issues" if norm_issues else "alignment"

    doc_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl" data-theme="light">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{_html.escape(report_title)} — {_html.escape(book_title)}</title>
<style>
:root {{
  --primary: {brand_primary};
  --accent: {brand_accent};
  --bg: #F4F6F5;
  --surface: #FFFFFF;
  --surface-alt: #F9FBFA;
  --text: #182320;
  --muted: #5A6B65;
  --border: #DEE5E1;
  --font-sz: 15px;
}}
[data-theme="dark"] {{
  --bg: #0E1519;
  --surface: #172128;
  --surface-alt: #1E2A33;
  --text: #EFF4F7;
  --muted: #98A9B5;
  --border: #2C3B46;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; font-family: 'Segoe UI', Tahoma, Arial, sans-serif;
  background: var(--bg); color: var(--text); font-size: var(--font-sz); line-height: 1.75;
}}
.topbar {{
  background: linear-gradient(135deg, var(--primary) 0%, #1C5442 65%, var(--accent) 100%);
  color: #fff; padding: 20px 24px; box-shadow: 0 6px 24px rgba(0,0,0,.14);
}}
.topbar-inner {{ max-width: 1260px; margin: 0 auto; display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 14px; }}
.topbar h1 {{ margin: 0 0 4px; font-size: 1.4rem; }}
.topbar .sub {{ opacity: .9; font-size: .92rem; }}
.meta-row {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }}
.meta-chip {{ background: rgba(255,255,255,.15); border: 1px solid rgba(255,255,255,.28); padding: 3px 11px; border-radius: 999px; font-size: .82rem; }}
.top-controls {{ display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }}
.ctrl-row {{ display: flex; gap: 6px; flex-wrap: wrap; }}
.ctrl-btn {{
  background: rgba(255,255,255,.16); color: #fff; border: 1px solid rgba(255,255,255,.35);
  border-radius: 8px; padding: 5px 11px; cursor: pointer; font-weight: 700; font-size: .83rem; font-family: inherit;
}}
.ctrl-btn:hover {{ background: rgba(255,255,255,.28); }}
.pub-badge {{ display: inline-block; padding: 6px 14px; border-radius: 999px; font-weight: 800; font-size: .88rem; }}
.pub-ok {{ background: #DCFCE7; color: #14532D; }}
.pub-warn {{ background: #FEF3C7; color: #92400E; }}
.pub-block {{ background: #FEE2E2; color: #991B1B; }}

.container {{ max-width: 1260px; margin: 0 auto; padding: 20px 18px 60px; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 12px; margin-bottom: 16px; }}
.kpi {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  padding: 13px 15px; text-align: center; box-shadow: 0 2px 8px rgba(0,0,0,.03);
}}
.kpi .val {{ font-size: 1.55rem; font-weight: 800; color: var(--primary); }}
[data-theme="dark"] .kpi .val {{ color: #7DD3FC; }}
.kpi.crit .val {{ color: #DC2626; }}
.kpi.warn .val {{ color: #D97706; }}
.kpi.ok .val {{ color: #16A34A; }}
.kpi .lbl {{ font-size: .83rem; color: var(--muted); }}

.stop-banner {{
  background: #FEF2F2; border: 2px solid #DC2626; color: #7F1D1D;
  border-radius: 14px; padding: 14px 18px; margin-bottom: 16px; font-size: .95rem;
}}
.blocked-chips {{ margin-top: 8px; background: #fff; padding: 7px 11px; border-radius: 8px; border: 1px solid #FCA5A5; direction: ltr; text-align: left; font-size: .86rem; word-break: break-word; }}

.guide-strip {{
  background: var(--surface); border: 1px solid var(--border); border-right: 5px solid var(--accent);
  border-radius: 14px; padding: 12px 16px; margin-bottom: 16px; font-size: .9rem;
  display: flex; flex-wrap: wrap; gap: 14px; align-items: center; justify-content: space-between;
}}
.prog-wrap {{ display: flex; align-items: center; gap: 10px; min-width: 240px; }}
.prog-track {{ flex: 1; height: 9px; background: var(--border); border-radius: 999px; overflow: hidden; }}
.prog-fill {{ height: 100%; width: 0%; background: #16A34A; transition: width .25s; }}

.tabs-bar {{ display: flex; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }}
.tab-btn {{
  flex: 1; min-width: 240px; padding: 12px 18px; border-radius: 12px; border: 1px solid var(--border);
  background: var(--surface); color: var(--text); font-weight: 800; font-size: .96rem;
  cursor: pointer; font-family: inherit; transition: .15s;
}}
.tab-btn.active {{ background: var(--primary); color: #fff; border-color: var(--primary); box-shadow: 0 4px 14px rgba(18,56,45,.2); }}

.sticky-tools {{
  position: sticky; top: 0; z-index: 40; background: var(--bg); padding: 10px 0 12px;
  border-bottom: 1px solid var(--border); margin-bottom: 14px;
}}
.search-row {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 9px; }}
.search-box {{
  flex: 2; min-width: 260px; padding: 10px 14px; border-radius: 11px; border: 1px solid var(--border);
  background: var(--surface); color: var(--text); font-size: .95rem; font-family: inherit;
}}
.jump-sel {{
  flex: 1; min-width: 210px; padding: 9px 12px; border-radius: 11px; border: 1px solid var(--border);
  background: var(--surface); color: var(--text); font-size: .9rem; font-family: inherit;
}}
.chip-row {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }}
.f-chip {{
  padding: 5px 12px; border-radius: 999px; border: 1px solid var(--border);
  background: var(--surface); color: var(--text); font-size: .83rem; font-weight: 700;
  cursor: pointer; font-family: inherit;
}}
.f-chip.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
.chip-sep {{ width: 1px; height: 20px; background: var(--border); margin: 0 4px; }}

.rev-card {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 15px;
  margin-bottom: 15px; overflow: hidden; box-shadow: 0 3px 12px rgba(0,0,0,.04);
  transition: opacity .2s;
}}
.rev-card.reviewed {{ opacity: .62; }}
.card-head {{
  padding: 11px 16px; border-right: 6px solid var(--primary);
  display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
}}
[data-theme="dark"] .card-head {{ background: var(--surface-alt) !important; }}
.head-right {{ display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }}
.sev-pill {{ color: #fff; padding: 3px 10px; border-radius: 999px; font-size: .78rem; font-weight: 800; }}
.cat-pill {{ background: rgba(0,0,0,.07); padding: 3px 10px; border-radius: 999px; font-size: .78rem; font-weight: 700; }}
[data-theme="dark"] .cat-pill {{ background: rgba(255,255,255,.1); }}
.iss-title {{ font-size: .98rem; }}
.done-toggle {{
  display: inline-flex; align-items: center; gap: 6px; font-size: .84rem; font-weight: 700;
  cursor: pointer; background: var(--surface); padding: 4px 10px; border-radius: 8px; border: 1px solid var(--border);
}}

.loc-strip {{
  display: flex; align-items: center; flex-wrap: wrap; gap: 8px; padding: 9px 16px;
  background: var(--surface-alt); border-top: 1px solid var(--border); border-bottom: 1px solid var(--border);
}}
.loc-pill {{ font-size: .83rem; padding: 3px 10px; border-radius: 8px; border: 1px solid var(--border); background: var(--surface); }}
.loc-orig {{ border-color: #93C5FD; }}
.loc-word {{ border-color: #86EFAC; }}
.loc-sec {{ border-color: #FCD34D; }}
.loc-actions {{ margin-right: auto; display: flex; gap: 6px; flex-wrap: wrap; }}
.act-btn {{
  border: 1px solid var(--border); background: var(--surface); color: var(--text);
  border-radius: 8px; padding: 5px 11px; font-size: .82rem; font-weight: 700; cursor: pointer; font-family: inherit;
}}
.act-btn.primary {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
.act-btn:hover {{ filter: brightness(1.06); }}

.iss-body {{ padding: 14px 16px; }}
.iss-msg {{ font-weight: 600; margin-bottom: 6px; }}
.hint-line {{ font-size: .88rem; color: var(--muted); background: var(--surface-alt); padding: 7px 11px; border-radius: 8px; margin-bottom: 12px; }}

.cmp-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
.cmp-grid.has-img {{ grid-template-columns: 260px 1fr 1fr; }}
.cmp-grid.two-img {{ grid-template-columns: 320px 1fr; }}
@media (max-width: 900px) {{
  .cmp-grid, .cmp-grid.has-img, .cmp-grid.two-img {{ grid-template-columns: 1fr; }}
}}
.col-lbl {{ font-size: .82rem; font-weight: 800; color: var(--muted); margin-bottom: 5px; }}
.txt-box {{
  background: var(--surface-alt); border: 1px solid var(--border); border-radius: 10px;
  padding: 11px 13px; white-space: normal; word-break: break-word; max-height: 360px; overflow-y: auto;
}}
.dst-box {{ border-right: 3px solid var(--primary); }}
.fn-strip {{
  margin-top: 8px; padding: 9px 12px; border-radius: 9px;
  background: rgba(200,155,60,.1); border: 1px dashed var(--accent); font-size: .88rem;
}}
.thumb-img {{
  width: 100%; max-height: 320px; object-fit: contain; border-radius: 10px;
  border: 1px solid var(--border); background: #fff; cursor: zoom-in;
}}
.page-thumb {{ max-height: 410px; }}
.sci-ltr {{ direction: ltr; unicode-bidi: isolate; display: inline-block; padding: 0 3px; }}
.sci-math-block {{ direction: ltr; text-align: center; padding: 8px; margin: 6px 0; background: rgba(100,116,139,.08); border-radius: 8px; overflow-x: auto; }}
math {{ font-family: 'Cambria Math', 'STIX Two Math', serif; color: currentColor; }}

.empty-state {{
  background: var(--surface); border: 1px dashed var(--border); border-radius: 14px;
  padding: 28px; text-align: center; color: var(--muted); font-size: 1rem;
}}
.discourse-box {{ margin-top: 20px; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px 16px; }}
.discourse-box summary {{ cursor: pointer; font-weight: 800; color: var(--primary); }}
.discourse-box pre {{ background: #182026; color: #E2E8F0; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: .84rem; }}
.hidden {{ display: none !important; }}

.toast {{
  position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%);
  background: #111827; color: #fff; padding: 10px 20px; border-radius: 999px;
  font-size: .88rem; font-weight: 700; box-shadow: 0 8px 24px rgba(0,0,0,.25);
  z-index: 200; opacity: 0; pointer-events: none; transition: opacity .22s;
}}
.toast.show {{ opacity: 1; }}

.lightbox {{
  position: fixed; inset: 0; background: rgba(0,0,0,.86); z-index: 300;
  display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 20px;
}}
.lightbox img {{ max-width: 95vw; max-height: 85vh; border-radius: 10px; background: #fff; box-shadow: 0 12px 40px rgba(0,0,0,.5); }}
.lightbox-cap {{ color: #fff; margin-top: 10px; font-weight: 700; }}
.lightbox-close {{
  position: fixed; top: 18px; left: 22px; background: #fff; color: #111; border: none;
  border-radius: 999px; padding: 8px 16px; font-weight: 800; cursor: pointer;
}}
@media print {{
  .sticky-tools, .top-controls .ctrl-row, .loc-actions, .done-toggle {{ display: none !important; }}
  .rev-card {{ break-inside: avoid; }}
}}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div>
      <h1>{_html.escape(report_title)}</h1>
      <div class="sub">{_html.escape(book_title)} — {_html.escape(report_subtitle)}</div>
      <div class="meta-row">
        {word_chip}
        <span class="meta-chip">🕒 تاريخ التقرير: {now_str}</span>
        {extra_chips}
      </div>
    </div>
    <div class="top-controls">
      {overall_badge}
      <div class="ctrl-row">
        <button class="ctrl-btn" onclick="zoomFont(-1)">A-</button>
        <button class="ctrl-btn" onclick="zoomFont(1)">A+</button>
        <button class="ctrl-btn" onclick="toggleTheme()">🌙 ليلي/نهاري</button>
        <button class="ctrl-btn" onclick="window.print()">🖨 طباعة / PDF</button>
      </div>
    </div>
  </div>
</header>

<main class="container">
  <section class="kpi-grid">
    <div class="kpi ok"><div class="val">{qa_score}%</div><div class="lbl">نسبة السلامة والجودة</div></div>
    <div class="kpi"><div class="val">{total_aligned}</div><div class="lbl">صفحات / مقاطع مطابقة</div></div>
    <div class="kpi crit"><div class="val">{crit_cnt}</div><div class="lbl">ملاحظات حرجة</div></div>
    <div class="kpi warn"><div class="val">{warn_cnt}</div><div class="lbl">تنبيهات تحتاج تحقق</div></div>
    <div class="kpi"><div class="val">{info_cnt}</div><div class="lbl">تعديلات مرجعية</div></div>
    <div class="kpi ok"><div class="val">{clean_aligned}</div><div class="lbl">صفحات سليمة 100%</div></div>
  </section>

  {stop_banner}

  <div class="guide-strip">
    <div>
      <strong>🧭 كيف تراجع دون فتح الكتاب الأصلي؟</strong>
      كل بطاقة تعرض <b>رقم صفحة الأصل</b> و<b>موضعها الدقيق في Word</b>؛ اضغط <b>«🔍 نسخ للبحث في Word»</b> ثم الصقها في <code>Ctrl+F</code> داخل Word للوصول الفوري.
    </div>
    <div class="prog-wrap">
      <span id="progText" style="font-weight:800;font-size:.86rem;">تقدّم المراجعة: 0%</span>
      <div class="prog-track"><div id="progFill" class="prog-fill"></div></div>
    </div>
  </div>

  <div class="tabs-bar">
    <button type="button" class="tab-btn {'active' if default_tab == 'issues' else ''}" id="tabBtnIssues" onclick="switchTab('issues')">
      📋 الملاحظات والتعديلات للمراجعة السريعة ({len(norm_issues)})
    </button>
    <button type="button" class="tab-btn {'active' if default_tab == 'alignment' else ''}" id="tabBtnAlign" onclick="switchTab('alignment')">
      📑 فهرس مطابقة الصفحات الشامل — الأصل ⇄ Word ({total_aligned})
    </button>
  </div>

  <div class="sticky-tools">
    <div class="search-row">
      <input id="searchInput" class="search-box" type="search" placeholder="ابحث برقم صفحة الأصل، أو رقم فقرة Word، أو اسم الفصل، أو أي كلمة من النص..." oninput="applyFilters()" />
      <select id="pageJump" class="jump-sel" onchange="jumpToPage(this.value)">
        {''.join(page_jump_opts)}
      </select>
    </div>
    <div class="chip-row" id="filterRow">
      <button type="button" class="f-chip active" data-fsev="all" onclick="setSevFilter(this)">الكل</button>
      <button type="button" class="f-chip" data-fsev="critical" onclick="setSevFilter(this)">🔴 حرج ({crit_cnt})</button>
      <button type="button" class="f-chip" data-fsev="warning" onclick="setSevFilter(this)">🟠 تنبيه ({warn_cnt})</button>
      <button type="button" class="f-chip" data-fsev="info" onclick="setSevFilter(this)">🔵 تعديل ({info_cnt})</button>
      <button type="button" class="f-chip" data-fsev="ok" onclick="setSevFilter(this)">🟢 سليم ({clean_aligned})</button>
      <button type="button" class="f-chip" data-fsev="unreviewed" onclick="setSevFilter(this)">⏳ لم يُراجع بعد</button>
      <span class="chip-sep"></span>
      <button type="button" class="f-chip active" data-fcat="all" onclick="setCatFilter(this)">كل التصنيفات</button>
      <button type="button" class="f-chip" data-fcat="footnotes" onclick="setCatFilter(this)">الهوامش والحواشي</button>
      <button type="button" class="f-chip" data-fcat="math" onclick="setCatFilter(this)">المعادلات والأسئلة</button>
      <button type="button" class="f-chip" data-fcat="translation" onclick="setCatFilter(this)">الترجمة</button>
      <button type="button" class="f-chip" data-fcat="text" onclick="setCatFilter(this)">التدقيق والرقمنة</button>
      <button type="button" class="f-chip" data-fcat="images" onclick="setCatFilter(this)">الصور</button>
    </div>
  </div>

  <section id="panelIssues" class="{'hidden' if default_tab != 'issues' else ''}">
    {''.join(issue_cards_html)}
  </section>

  <section id="panelAlign" class="{'hidden' if default_tab != 'alignment' else ''}">
    {''.join(align_cards_html)}
  </section>

  {discourse_html}
</main>

<div id="toast" class="toast"></div>
<div id="lightbox" class="lightbox hidden" onclick="closeLightbox()">
  <button type="button" class="lightbox-close" onclick="closeLightbox()">✕ إغلاق</button>
  <img id="lbImg" src="" alt="" onclick="event.stopPropagation()" />
  <div id="lbCap" class="lightbox-cap"></div>
</div>

<script>
const STORAGE_KEY = "{storage_key}";
let activeTab = "{default_tab}";
let sevFilter = "all";
let catFilter = "all";
let fontSz = 15;

function showToast(msg) {{
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(window._tTimer);
  window._tTimer = setTimeout(() => t.classList.remove("show"), 2600);
}}

function copyFromAttr(btn, okMsg) {{
  const val = btn.getAttribute("data-copy") || "";
  if (!val) {{ showToast("لا يوجد نص للنسخ في هذا البند"); return; }}
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(val).then(() => showToast(okMsg)).catch(() => fallbackCopy(val, okMsg));
  }} else {{
    fallbackCopy(val, okMsg);
  }}
}}
function fallbackCopy(txt, okMsg) {{
  const ta = document.createElement("textarea");
  ta.value = txt; document.body.appendChild(ta); ta.select();
  try {{ document.execCommand("copy"); showToast(okMsg); }} catch (e) {{}}
  document.body.removeChild(ta);
}}

function zoomFont(d) {{
  fontSz = Math.min(22, Math.max(12, fontSz + d));
  document.documentElement.style.setProperty("--font-sz", fontSz + "px");
}}
function toggleTheme() {{
  const r = document.documentElement;
  r.setAttribute("data-theme", r.getAttribute("data-theme") === "dark" ? "light" : "dark");
}}
function openLightbox(src, cap) {{
  document.getElementById("lbImg").src = src;
  document.getElementById("lbCap").textContent = cap || "";
  document.getElementById("lightbox").classList.remove("hidden");
}}
function closeLightbox() {{
  document.getElementById("lightbox").classList.add("hidden");
}}

function switchTab(tab) {{
  activeTab = tab;
  document.getElementById("panelIssues").classList.toggle("hidden", tab !== "issues");
  document.getElementById("panelAlign").classList.toggle("hidden", tab !== "alignment");
  document.getElementById("tabBtnIssues").classList.toggle("active", tab === "issues");
  document.getElementById("tabBtnAlign").classList.toggle("active", tab === "alignment");
  applyFilters();
}}
function jumpToPage(anchorId) {{
  if (!anchorId) return;
  switchTab("alignment");
  const el = document.getElementById(anchorId);
  if (el) {{
    el.classList.remove("hidden");
    el.scrollIntoView({{ behavior: "smooth", block: "start" }});
  }}
}}
function setSevFilter(btn) {{
  document.querySelectorAll("[data-fsev]").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  sevFilter = btn.getAttribute("data-fsev");
  applyFilters();
}}
function setCatFilter(btn) {{
  document.querySelectorAll("[data-fcat]").forEach(b => b.classList.remove("active"));
  btn.classList.add("active");
  catFilter = btn.getAttribute("data-fcat");
  applyFilters();
}}
function applyFilters() {{
  const q = (document.getElementById("searchInput").value || "").trim().toLowerCase();
  const rootSel = activeTab === "issues" ? "#panelIssues .rev-card" : "#panelAlign .rev-card";
  document.querySelectorAll(rootSel).forEach(card => {{
    const sev = card.getAttribute("data-sev") || "";
    const cat = card.getAttribute("data-cat") || "all";
    const txt = card.getAttribute("data-search") || "";
    const isRev = card.classList.contains("reviewed");
    let okSev = true;
    if (sevFilter === "unreviewed") okSev = !isRev;
    else if (sevFilter !== "all") okSev = (sev === sevFilter);
    const okCat = (activeTab !== "issues") || (catFilter === "all") || (cat === catFilter);
    const okQ = !q || txt.includes(q);
    card.classList.toggle("hidden", !(okSev && okCat && okQ));
  }});
}}

function loadChecks() {{
  let saved = {{}};
  try {{ saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{{}}"); }} catch (e) {{}}
  document.querySelectorAll(".rev-check").forEach(cb => {{
    const k = cb.getAttribute("data-check-id");
    if (saved[k]) {{
      cb.checked = true;
      cb.closest(".rev-card").classList.add("reviewed");
    }}
  }});
  updateProgress();
}}
function onCheckToggle(cb) {{
  const card = cb.closest(".rev-card");
  card.classList.toggle("reviewed", cb.checked);
  let saved = {{}};
  try {{ saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "{{}}"); }} catch (e) {{}}
  saved[cb.getAttribute("data-check-id")] = cb.checked;
  try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(saved)); }} catch (e) {{}}
  updateProgress();
  if (sevFilter === "unreviewed") applyFilters();
}}
function updateProgress() {{
  const all = document.querySelectorAll(".rev-check");
  if (!all.length) return;
  let done = 0;
  all.forEach(c => {{ if (c.checked) done++; }});
  const pct = Math.round((done / all.length) * 100);
  document.getElementById("progText").textContent = "تقدّم المراجعة: " + done + " / " + all.length + " (" + pct + "%)";
  document.getElementById("progFill").style.width = pct + "%";
}}
window.addEventListener("DOMContentLoaded", () => {{ loadChecks(); applyFilters(); }});
document.addEventListener("keydown", e => {{ if (e.key === "Escape") closeLightbox(); }});
</script>
</body>
</html>"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(doc_html, encoding="utf-8")
    return output_path


# ---------------------------------------------------------------------------
# 3. Digitization Self-Contained Report Builder (PDF Page Previews <-> Word)
# ---------------------------------------------------------------------------

def _render_pdf_page_thumb_uri(pdf_doc, page_number: int, max_width: int = 680) -> str:
    """Renders an original PDF page (1-indexed) into an optimized JPEG data URI."""
    try:
        idx = int(page_number) - 1
        if idx < 0 or idx >= len(pdf_doc):
            return ""
        page = pdf_doc[idx]
        rect = page.rect
        scale = min(1.5, max(0.65, max_width / max(1.0, rect.width)))
        pix = page.get_pixmap(matrix=pdf_doc_matrix(scale), alpha=False)
        img_bytes = pix.tobytes("jpeg", jpg_quality=72)
        b64 = base64.b64encode(img_bytes).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return ""


def pdf_doc_matrix(scale: float):
    import pymupdf
    return pymupdf.Matrix(scale, scale)


def build_digitization_unified_report(
    output_path: Path,
    *,
    book_title: str,
    word_filename: str = "",
    pages_data: Sequence[Dict[str, Any]] = (),
    diffs: Sequence[Dict[str, Any]] = (),
    visual_checks: Sequence[Dict[str, Any]] = (),
    fn_issues: Sequence[Dict[str, Any]] = (),
    pdf_path: Optional[Path] = None,
    max_embedded_thumbs: int = 80,
) -> Path:
    """
    Builds a self-contained Digitization Review & Alignment Report combining:
      - All diffs, visual checks, and footnote mismatches (with plain Arabic titles)
      - Exact Original PDF Page <-> Exported Word Paragraph Range mapping
      - Embedded zoomable original PDF page previews (eliminating need to open PDF)
    """
    pdf_doc = None
    if pdf_path and Path(pdf_path).is_file():
        try:
            import pymupdf
            pdf_doc = pymupdf.open(str(pdf_path))
        except Exception:
            pdf_doc = None

    thumb_cache: Dict[int, str] = {}

    def _get_thumb(pnum: int) -> str:
        if pdf_doc is None or pnum <= 0:
            return ""
        if pnum in thumb_cache:
            return thumb_cache[pnum]
        if len(thumb_cache) >= max_embedded_thumbs:
            return ""
        uri = _render_pdf_page_thumb_uri(pdf_doc, pnum)
        thumb_cache[pnum] = uri
        return uri

    # 1. Index pages_data & compute exact Word paragraph ranges per original page
    page_word_map: Dict[int, str] = {}
    page_section_map: Dict[int, str] = {}
    alignment_items: List[Dict[str, Any]] = []
    issue_pages_sev: Dict[int, str] = {}

    # Pre-scan severities per page from issues
    for fi in (fn_issues or []):
        p = int(fi.get("page") or 0)
        if p:
            issue_pages_sev[p] = "critical"
    for d in (diffs or []):
        p = int(d.get("page") or 0)
        if p and issue_pages_sev.get(p) != "critical":
            k_str = str(d.get("kind") or "")
            issue_pages_sev[p] = "warning" if ("تخمين" in k_str or "تحقق" in k_str or "حرج" in k_str) else "info"
    for v in (visual_checks or []):
        p = int(v.get("page") or 0)
        if p and issue_pages_sev.get(p) != "critical":
            issue_pages_sev[p] = "warning"

    para_cursor = 1
    cur_section = ""
    for p_idx, page in enumerate(pages_data or [], start=1):
        if not isinstance(page, dict):
            continue
        pnum = int(page.get("page_number") or p_idx)
        blocks = [b for b in (page.get("blocks") or []) if isinstance(b, dict) and str(b.get("text") or "").strip()]
        start_p = para_cursor
        body_lines: List[str] = []
        for b in blocks:
            bt = str(b.get("type") or "p").lower()
            txt = str(b.get("text") or "").strip()
            if bt in ("h1", "h2", "h3", "heading", "title"):
                cur_section = txt
            body_lines.append(txt)
            para_cursor += 1
        end_p = max(start_p, para_cursor - 1)
        w_ref = f"فقرة Word #{start_p}" if start_p == end_p else f"فقرات Word #{start_p} – #{end_p}"
        page_word_map[pnum] = w_ref
        page_section_map[pnum] = cur_section

        fn_list = page.get("footnotes") or []
        fn_lines: List[str] = []
        for fn in fn_list:
            if isinstance(fn, dict):
                num = fn.get("number") or fn.get("id") or ""
                ft = str(fn.get("text") or "").strip()
                if ft:
                    fn_lines.append(f"({num}) {ft}" if num else ft)
            elif str(fn).strip():
                fn_lines.append(str(fn).strip())

        full_body = "\n".join(body_lines)
        full_fn = "\n".join(fn_lines)
        st_key = issue_pages_sev.get(pnum, "ok")

        alignment_items.append({
            "index": p_idx,
            "orig_page": pnum,
            "word_ref": w_ref,
            "section": cur_section,
            "kind_label": "صفحة كتاب" if str(page.get("page_type", "body")) == "body" else str(page.get("page_type")),
            "status": st_key,
            "source_text": full_body,
            "exported_text": full_body,
            "footnotes_text": full_fn,
            "search_phrase": extract_word_search_phrase(full_body),
            "image_data_uri": _get_thumb(pnum),
        })

    # 2. Convert diffs, visual checks, and footnote issues into unified issue cards
    unified_issues: List[Dict[str, Any]] = []
    iss_i = 0

    for fi in (fn_issues or []):
        iss_i += 1
        pnum = int(fi.get("page") or 0)
        parts = []
        if fi.get("missing_footnotes"):
            parts.append("إحالة في المتن بلا هامش سفلي: " + "، ".join(str(x) for x in fi["missing_footnotes"]))
        if fi.get("orphan_footnotes"):
            parts.append("هامش سفلي بلا إحالة في المتن: " + "، ".join(str(x) for x in fi["orphan_footnotes"]))
        msg = " | ".join(parts) or "تباين في ترقيم الحواشي السفلية"
        unified_issues.append({
            "id": f"FN_{iss_i:03d}",
            "severity": "critical",
            "code": "footnote_mismatch",
            "message": msg,
            "orig_page": pnum,
            "word_ref": page_word_map.get(pnum, f"صفحة {pnum} في Word"),
            "section": page_section_map.get(pnum, ""),
            "source_text": msg,
            "exported_text": msg,
            "image_data_uri": _get_thumb(pnum),
        })

    for v in (visual_checks or []):
        iss_i += 1
        pnum = int(v.get("page") or 0)
        fixes = v.get("fixes") or {}
        before_s = " ، ".join(str(k) for k in fixes.keys())
        after_s = " ، ".join(str(val) for val in fixes.values())
        unified_issues.append({
            "id": f"VIS_{iss_i:03d}",
            "severity": "warning",
            "code": "visual_check",
            "message": f"تحقق بصري إضافي تم تطبيقه على الصفحة ({len(fixes)} موضع).",
            "orig_page": pnum,
            "word_ref": page_word_map.get(pnum, f"صفحة {pnum} في Word"),
            "section": page_section_map.get(pnum, ""),
            "source_text": before_s,
            "exported_text": after_s,
            "image_data_uri": _get_thumb(pnum),
        })

    for d in (diffs or []):
        iss_i += 1
        pnum = int(d.get("page") or 0)
        kind_s = str(d.get("kind") or "تعديل تحريري")
        sev = "warning" if any(w in kind_s for w in ("تخمين", "سياق", "تقدير", "حرج", "مراجعة")) else "info"
        bef = str(d.get("before") or "")
        aft = str(d.get("after") or "")
        unified_issues.append({
            "id": f"DIFF_{iss_i:03d}",
            "severity": sev,
            "code": kind_s,
            "message": f"تعديل مُسجّل ({kind_s}) — قارن العبارة بصورة الأصل بجانبها للتأكيد.",
            "orig_page": pnum,
            "word_ref": page_word_map.get(pnum, f"صفحة {pnum} في Word"),
            "section": page_section_map.get(pnum, ""),
            "source_text": bef,
            "exported_text": aft,
            "image_data_uri": _get_thumb(pnum),
        })

    if pdf_doc is not None:
        try:
            pdf_doc.close()
        except Exception:
            pass

    return render_unified_review_report(
        output_path,
        mode="digitization",
        book_title=book_title,
        word_filename=word_filename,
        issues=unified_issues,
        alignment_items=alignment_items,
    )
