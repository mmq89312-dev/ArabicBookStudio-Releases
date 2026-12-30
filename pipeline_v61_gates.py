# -*- coding: utf-8 -*-
r"""
ArabicBookStudio V61 — Verification Gates (Stages 4, 5, 6) & Reverse Sync
- Stage 4: Fast / Comprehensive Audit & Diff (PDF/PageMap vs Word RTL)
- Stage 5: Finalize Word (Single Source of Truth) -> Derive EPUB3 + Clean CSS + EPUBCheck
- Stage 6: Tri-Sync Validation (PageMap + Word + EPUB3) + Reverse Sync from Word
"""
from __future__ import annotations

import datetime
import html
import json
import re
import threading
import zipfile
from pathlib import Path
from typing import Any

import epub_pro_suite as _eps
import pipeline_v60_core as _p60

_LATIN_LEAK_RE = re.compile(r"(?<=[\u0600-\u06FF])[A-Za-z]+|(?=[A-Za-z]+[\u0600-\u06FF])[A-Za-z]+")
_PERSIAN_CHARS_RE = re.compile(r"[یک]")
_FOOTNOTE_REF_RE = re.compile(r"[\(\[]([0-9٠-٩]{1,3})[\)\]]")
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def _norm_num(s: str) -> str:
    return str(s).strip().translate(_ARABIC_DIGITS)


# ==============================================================================
# المرحلة 4: التدقيق والمراجعة والمطابقة (وضع سريع / وضع شامل)
# ==============================================================================
def stage4_audit_and_diff(
    session: _p60.BookProjectSession,
    mode: str = "fast",
) -> dict[str, Any]:
    """
    Audits pages_map.json against quality & footnote rules.
    mode: 'fast' (footnotes + suspicious + sampled pages) or 'comprehensive' (all pages).
    """
    pages_map: list[dict[str, Any]] = []
    if session.pagemap_file.exists():
        pages_map = json.loads(session.pagemap_file.read_text(encoding="utf-8"))

    total_pages = len(pages_map)
    if mode == "fast" and total_pages > 20:
        # Always check first 5, last 5, every 5th page, plus ANY page with footnotes
        selected = [
            pg for i, pg in enumerate(pages_map)
            if i < 5 or i >= total_pages - 5 or (i % 5 == 0) or bool(pg.get("footnote_items"))
        ]
    else:
        selected = pages_map

    footnote_alerts: list[dict[str, Any]] = []
    quality_alerts: list[dict[str, Any]] = []

    for pg in selected:
        pnum = pg.get("page_number", 0)
        blocks = pg.get("blocks") or []
        body_text = "\n".join(str(b.get("text", "")) for b in blocks)

        # 1) Footnote reference vs footnote item parity
        ref_nums = {_norm_num(m) for m in _FOOTNOTE_REF_RE.findall(body_text)}
        fn_nums = {_norm_num(fn.get("num", "")) for fn in (pg.get("footnote_items") or []) if str(fn.get("num", "")).strip()}

        missing_fn = sorted(ref_nums - fn_nums)
        orphan_fn = sorted(fn_nums - ref_nums)
        if missing_fn or orphan_fn:
            footnote_alerts.append({
                "page": pnum,
                "refs_without_footnote": missing_fn,
                "footnotes_without_ref": orphan_fn,
            })

        # 2) Text quality checks (Latin leaks, Persian ی/ک, unbalanced « »)
        for m in _LATIN_LEAK_RE.finditer(body_text):
            s = max(0, m.start() - 18)
            e = min(len(body_text), m.end() + 18)
            quality_alerts.append({
                "page": pnum,
                "type": "حرف لاتيني دخيل",
                "snippet": body_text[s:e].replace("\n", " "),
            })

        if _PERSIAN_CHARS_RE.search(body_text):
            quality_alerts.append({
                "page": pnum,
                "type": "حرف فارسي/أردي غير موحّد (ی/ک)",
                "snippet": body_text[:70].replace("\n", " "),
            })

        if body_text.count("«") != body_text.count("»"):
            quality_alerts.append({
                "page": pnum,
                "type": "قوس تنصيص غير متوازن (« »)",
                "snippet": body_text[:70].replace("\n", " "),
            })

    report = {
        "mode": mode,
        "audited_pages": len(selected),
        "total_pages": total_pages,
        "footnote_alerts_count": len(footnote_alerts),
        "quality_alerts_count": len(quality_alerts),
        "footnote_alerts": footnote_alerts,
        "quality_alerts": quality_alerts,
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
    }

    session.diff_report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    session.mark_stage_done(4, {
        "audit_mode": mode,
        "footnote_alerts": len(footnote_alerts),
        "quality_alerts": len(quality_alerts),
    })
    return report


# ==============================================================================
# المرحلة 5: اعتماد Word النهائي + اشتقاق EPUB3 النظيف + فحص EPUBCheck
# ==============================================================================
def _sanitize_epub_css(epub_path: Path) -> None:
    """Ensures EPUB3 CSS is strictly reflowable RTL without forced verse colors."""
    if not epub_path.exists():
        return
    tmp_p = epub_path.with_suffix(".css_tmp.epub")
    clean_css_append = (
        "\n/* ArabicBookStudio V61 Unified Reflowable Rules */\n"
        "body { direction: rtl; text-align: justify; line-height: 1.9; }\n"
        ".quran, .ayah, span[class*='quran'] { color: inherit !important; background: transparent !important; }\n"
    )
    with zipfile.ZipFile(epub_path, "r") as zin:
        with zipfile.ZipFile(tmp_p, "w") as zout:
            if "mimetype" in zin.namelist():
                zout.writestr("mimetype", zin.read("mimetype"), compress_type=zipfile.ZIP_STORED)
            for item in zin.infolist():
                if item.filename == "mimetype":
                    continue
                raw = zin.read(item.filename)
                if item.filename.lower().endswith(".css"):
                    css_txt = raw.decode("utf-8", errors="replace")
                    if "ArabicBookStudio V61 Unified Reflowable Rules" not in css_txt:
                        css_txt = css_txt + clean_css_append
                    zout.writestr(item.filename, css_txt.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
                else:
                    zout.writestr(item, raw)
    tmp_p.replace(epub_path)


def _apply_safe_fixes_to_word(docx_path: Path) -> int:
    """Applies deterministic safe character normalization (ی->ي, ک->ك) to Word paragraphs."""
    from docx import Document

    if not docx_path.exists():
        return 0
    doc = Document(str(docx_path))
    fixes = 0
    for p in doc.paragraphs:
        for r in p.runs:
            if r.text and ("ی" in r.text or "ک" in r.text):
                r.text = r.text.replace("ی", "ي").replace("ک", "ك")
                fixes += 1
    if fixes > 0:
        doc.save(str(docx_path))
    return fixes


def stage5_finalize_and_export(
    session: _p60.BookProjectSession,
    auto_fix_word: bool = True,
) -> dict[str, Any]:
    """
    Finalizes Word (RTL) as Single Source of Truth, derives EPUB3 from it,
    cleans CSS, injects metadata & transparency card, and runs EPUBCheck.
    """
    meta = {}
    if session.metadata_file.exists():
        meta = json.loads(session.metadata_file.read_text(encoding="utf-8"))

    # Ensure final Word exists (copy from draft if needed)
    if not session.word_final_file.exists():
        if session.word_draft_file.exists():
            shutil.copy2(session.word_draft_file, session.word_final_file)
        else:
            _p60.stage3_build_word_rtl(session, export_final=True)

    word_fixes = _apply_safe_fixes_to_word(session.word_final_file) if auto_fix_word else 0

    # Derive EPUB3 from Word Final
    title = str(meta.get("book_title") or session.book_stem)
    author = str(meta.get("author") or "")

    derived_epub: Path | None = None
    try:
        import docx_to_epub as d2e
        out_p = d2e.convert_docx_to_epub(
            str(session.word_final_file),
            book_title=title,
            author=author,
        )
        derived_epub = Path(out_p)
        if derived_epub.resolve() != session.epub_final_file.resolve():
            shutil.copy2(derived_epub, session.epub_final_file)
            derived_epub = session.epub_final_file
    except Exception:
        # Built-in minimal EPUB3 fallback if docx_to_epub is unavailable
        derived_epub = _fallback_build_epub3_from_word(session.word_final_file, session.epub_final_file, title, author)

    _sanitize_epub_css(derived_epub)
    _eps.inject_metadata_into_epub(derived_epub, {
        "title": title,
        "author": author,
        "publisher": str(meta.get("publisher", "")),
        "isbn": str(meta.get("isbn", "")),
        "description": str(meta.get("description", "")),
    })
    _eps.inject_transparency_card(derived_epub, meta=meta)

    is_valid, vstats, issues = _eps.validate_epub3(derived_epub)
    session.mark_stage_done(5, {
        "word_final": str(session.word_final_file),
        "epub_final": str(derived_epub),
        "word_auto_fixes": word_fixes,
        "epubcheck_passed": is_valid,
        "epubcheck_issues": len(issues),
    })
    return {
        "word_final": str(session.word_final_file),
        "epub_final": str(derived_epub),
        "word_auto_fixes": word_fixes,
        "epubcheck_passed": is_valid,
        "epubcheck_stats": vstats,
        "epubcheck_issues": issues,
    }


def _fallback_build_epub3_from_word(word_path: Path, epub_path: Path, title: str, author: str) -> Path:
    """Minimal valid EPUB3 builder used only if docx_to_epub is unavailable."""
    from docx import Document

    doc = Document(str(word_path))
    body_parts: list[str] = []
    for p in doc.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        st = (p.style.name or "").lower() if p.style else ""
        if "heading 1" in st:
            body_parts.append(f"<h1>{html.escape(t)}</h1>")
        elif "heading 2" in st:
            body_parts.append(f"<h2>{html.escape(t)}</h2>")
        elif "heading 3" in st:
            body_parts.append(f"<h3>{html.escape(t)}</h3>")
        else:
            body_parts.append(f"<p>{html.escape(t)}</p>")

    ch_xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" lang="ar" dir="rtl">\n'
        f'<head><meta charset="utf-8"/><title>{html.escape(title)}</title>'
        '<link rel="stylesheet" type="text/css" href="style.css"/></head>\n'
        f'<body>{"".join(body_parts)}</body></html>'
    )
    nav_xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="ar" dir="rtl">\n'
        f'<head><meta charset="utf-8"/><title>الفهرس</title></head>\n'
        f'<body><nav epub:type="toc"><h1>الفهرس</h1><ol><li><a href="chapter_001.xhtml">{html.escape(title)}</a></li></ol></nav></body></html>'
    )
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        '    <dc:identifier id="bookid">urn:uuid:abs-v61-fallback</dc:identifier>\n'
        f'    <dc:title>{html.escape(title)}</dc:title>\n'
        f'    <dc:creator>{html.escape(author or "غير محدد")}</dc:creator>\n'
        '    <dc:language>ar</dc:language>\n'
        '  </metadata>\n'
        '  <manifest>\n'
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>\n'
        '    <item id="css" href="style.css" media-type="text/css"/>\n'
        '    <item id="ch1" href="chapter_001.xhtml" media-type="application/xhtml+xml"/>\n'
        '  </manifest>\n'
        '  <spine page-progression-direction="rtl"><itemref idref="ch1"/></spine>\n'
        '</package>'
    )
    container = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '  <rootfiles><rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/></rootfiles>\n'
        '</container>'
    )
    with zipfile.ZipFile(epub_path, "w") as zf:
        zf.writestr("mimetype", b"application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", container.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/content.opf", opf.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/style.css", b"body { direction: rtl; line-height: 1.9; }\n", compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/nav.xhtml", nav_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/chapter_001.xhtml", ch_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    return epub_path


# ==============================================================================
# المرحلة 6: التحقق الثلاثي (PageMap + Word + EPUB3) والمزامنة العكسية
# ==============================================================================
def stage6_tri_sync_verify(session: _p60.BookProjectSession) -> dict[str, Any]:
    """Compares headings, footnotes, and word counts across PageMap, Word Final, and EPUB3."""
    from docx import Document

    # 1) PageMap metrics (if exists)
    pm_words = 0
    pm_headings = 0
    pm_footnotes = 0
    if session.pagemap_file.exists():
        pm = json.loads(session.pagemap_file.read_text(encoding="utf-8"))
        for pg in pm:
            for b in pg.get("blocks") or []:
                t = str(b.get("text", ""))
                pm_words += len(t.split())
                if str(b.get("type", "")).lower() in ("h1", "h2", "h3"):
                    pm_headings += 1
            pm_footnotes += len(pg.get("footnote_items") or [])

    # 2) Word Final metrics
    word_words = 0
    word_headings = 0
    if session.word_final_file.exists():
        doc = Document(str(session.word_final_file))
        for p in doc.paragraphs:
            t = p.text.strip()
            if not t:
                continue
            word_words += len(t.split())
            st = (p.style.name or "").lower() if p.style else ""
            if "heading" in st:
                word_headings += 1

    # 3) EPUB3 metrics
    epub_words = 0
    epub_headings = 0
    epub_has_rtl = False
    if session.epub_final_file.exists():
        with zipfile.ZipFile(session.epub_final_file, "r") as zf:
            for n in zf.namelist():
                if n.lower().endswith(".opf"):
                    opf_txt = zf.read(n).decode("utf-8", errors="replace")
                    epub_has_rtl = 'page-progression-direction="rtl"' in opf_txt
                elif n.lower().endswith(".xhtml") and "nav" not in n.lower():
                    raw = zf.read(n).decode("utf-8", errors="replace")
                    epub_headings += len(re.findall(r"<h[1-3][^>]*>", raw, re.IGNORECASE))
                    plain = re.sub(r"<[^>]+>", " ", raw)
                    epub_words += len(plain.split())

    parity_ratio = round((epub_words / max(word_words, 1)) * 100.0, 1) if word_words else 100.0
    status = "SYNCED_OK" if (parity_ratio >= 85.0 and epub_has_rtl) else "NEEDS_REVIEW"

    tri_report = {
        "status": status,
        "pagemap_words": pm_words,
        "word_final_words": word_words,
        "epub_words": epub_words,
        "word_to_epub_coverage_pct": parity_ratio,
        "pagemap_headings": pm_headings,
        "word_headings": word_headings,
        "epub_headings": epub_headings,
        "pagemap_footnotes": pm_footnotes,
        "epub_has_rtl": epub_has_rtl,
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
    }

    tri_file = session.project_dir / "tri_sync_report.json"
    tri_file.write_text(json.dumps(tri_report, ensure_ascii=False, indent=2), encoding="utf-8")
    session.mark_stage_done(6, {
        "tri_sync_status": status,
        "word_to_epub_coverage_pct": parity_ratio,
    })
    return tri_report


def resync_from_word(session: _p60.BookProjectSession) -> dict[str, Any]:
    """Reverse Sync: Re-derives EPUB3 from the manually edited Word file and re-runs Tri-Sync."""
    s5 = stage5_finalize_and_export(session, auto_fix_word=False)
    s6 = stage6_tri_sync_verify(session)
    return {"stage5": s5, "stage6": s6}


# ==============================================================================
# نافذة إدارة الـ 6 مراحل + الاستئناف (Resume) + المزامنة العكسية
# ==============================================================================
def open_pipeline_gates_dialog(parent) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    dlg = tk.Toplevel(parent)
    dlg.title("بوابات التحقق والمزامنة الثلاثية (V61 — 6 مراحل)")
    dlg.geometry("580x470")
    dlg.configure(bg="#f8f6f0")
    dlg.transient(parent)

    tk.Label(
        dlg,
        text="خط الإنتاج ذو الـ 6 مراحل — التحقق والمزامنة العكسية (Word ← EPUB3)",
        bg="#1b4332",
        fg="white",
        font=("Segoe UI", 11, "bold"),
        pady=11,
    ).pack(fill="x")

    body = tk.Frame(dlg, bg="#f8f6f0", padx=16, pady=12)
    body.pack(fill="both", expand=True)

    path_var = tk.StringVar()
    mode_var = tk.StringVar(value="fast")

    row1 = tk.Frame(body, bg="#f8f6f0")
    row1.pack(fill="x", pady=(0, 8))
    tk.Label(row1, text="ملف Word أو JSON (المشروع):", bg="#f8f6f0", fg="#1b4332", font=("Segoe UI", 9, "bold")).pack(side="right")
    tk.Entry(row1, textvariable=path_var, font=("Segoe UI", 9), relief="solid", bd=1).pack(side="right", fill="x", expand=True, padx=8, ipady=3)

    def _pick():
        f = filedialog.askopenfilename(
            parent=dlg,
            title="اختر ملف Word (.docx) أو ملف تفريغ (_review_flags.json)",
            filetypes=[("Word or JSON", "*.docx *.json")],
        )
        if f:
            path_var.set(f)

    tk.Button(row1, text="اختيار...", bg="#2d6a4f", fg="white", relief="flat", padx=10, pady=4, cursor="hand2", command=_pick).pack(side="left")

    row2 = tk.Frame(body, bg="#f8f6f0")
    row2.pack(fill="x", pady=(0, 8))
    tk.Label(row2, text="وضع التدقيق (المرحلة 4):", bg="#f8f6f0", fg="#333", font=("Segoe UI", 9, "bold")).pack(side="right", padx=(8, 0))
    tk.Radiobutton(row2, text="فحص سريع (مواضع الشك والحواشي)", variable=mode_var, value="fast", bg="#f8f6f0", font=("Segoe UI", 9)).pack(side="right", padx=8)
    tk.Radiobutton(row2, text="فحص شامل (كل الصفحات)", variable=mode_var, value="comprehensive", bg="#f8f6f0", font=("Segoe UI", 9)).pack(side="right", padx=8)

    log_box = tk.Text(body, height=13, font=("Segoe UI", 9), bg="white", relief="solid", bd=1, wrap="word")
    log_box.pack(fill="both", expand=True, pady=(4, 10))

    def _log(msg: str) -> None:
        log_box.insert("end", msg + "\n")
        log_box.see("end")

    def _run_pipeline(reverse_only: bool = False) -> None:
        src_str = path_var.get().strip()
        if not src_str or not Path(src_str).exists():
            messagebox.showwarning("تنبيه", "الرجاء اختيار ملف Word (.docx) أو ملف JSON أولاً.", parent=dlg)
            return
        src_p = Path(src_str)
        log_box.delete("1.0", "end")
        _log(f"بدء تشغيل المسار للملف: {src_p.name} ...")

        def _worker():
            try:
                sess = _p60.BookProjectSession(src_p)
                if src_p.suffix.lower() == ".json":
                    raw_pages = json.loads(src_p.read_text(encoding="utf-8"))
                    if isinstance(raw_pages, list):
                        meta = _p60.stage1_extract_metadata(sess, initial_pages=raw_pages)
                        dlg.after(0, lambda: _log(f"[مرحلة 1] تم حفظ الميتاداتا: {meta.get('book_title')}"))
                        pm = _p60.stage2_build_page_map(sess, raw_pages)
                        dlg.after(0, lambda: _log(f"[مرحلة 2] تم بناء خريطة الصفحات ({len(pm)} صفحة)"))
                        wf = _p60.stage3_build_word_rtl(sess, pages_map=pm, meta=meta, export_final=True)
                        dlg.after(0, lambda: _log(f"[مرحلة 3] تم بناء Word (RTL): {wf.name}"))
                elif src_p.suffix.lower() == ".docx":
                    shutil.copy2(src_p, sess.word_final_file)
                    _p60.stage1_extract_metadata(sess)

                if not reverse_only:
                    s4 = stage4_audit_and_diff(sess, mode=mode_var.get())
                    dlg.after(0, lambda: _log(f"[مرحلة 4] التدقيق ({s4['mode']}): {s4['footnote_alerts_count']} تنبيه هامش | {s4['quality_alerts_count']} تنبيه جودة"))

                s5 = stage5_finalize_and_export(sess, auto_fix_word=not reverse_only)
                badge = "اجتاز EPUBCheck ✅" if s5["epubcheck_passed"] else f"ملاحظات EPUBCheck: {len(s5['epubcheck_issues'])}"
                dlg.after(0, lambda: _log(f"[مرحلة 5] تم اشتقاق EPUB3 من Word -> {badge}"))

                s6 = stage6_tri_sync_verify(sess)
                dlg.after(0, lambda: _log(
                    f"[مرحلة 6] التحقق الثلاثي: {s6['status']} | تغطية النص: {s6['word_to_epub_coverage_pct']}% | العناوين (Word: {s6['word_headings']} / EPUB: {s6['epub_headings']})"
                ))
                dlg.after(0, lambda: _log(f"\n✅ اكتملت المراحل بنجاح. المخرجات:\n- {sess.word_final_file}\n- {sess.epub_final_file}"))
                dlg.after(0, lambda: _eps.launch_pro_epub_simulator(sess.epub_final_file))
            except Exception as exc:
                dlg.after(0, lambda e=exc: _log(f"❌ خطأ أثناء التنفيذ: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    btns = tk.Frame(body, bg="#f8f6f0")
    btns.pack(fill="x")
    tk.Button(btns, text="تشغيل المراحل (4 ← 6)", bg="#1b4332", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=14, pady=6, cursor="hand2", command=lambda: _run_pipeline(False)).pack(side="right", padx=(6, 0))
    tk.Button(btns, text="مزامنة عكسية (Word ← EPUB3)", bg="#bc6c25", fg="white", font=("Segoe UI", 9, "bold"), relief="flat", padx=14, pady=6, cursor="hand2", command=lambda: _run_pipeline(True)).pack(side="right", padx=6)
    tk.Button(btns, text="إغلاق", bg="#cccccc", fg="#222", font=("Segoe UI", 9), relief="flat", padx=12, pady=6, cursor="hand2", command=dlg.destroy).pack(side="left")
