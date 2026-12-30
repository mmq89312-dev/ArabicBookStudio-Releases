# -*- coding: utf-8 -*-
from __future__ import annotations
import re
from pathlib import Path
from typing import Any
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from epub_exporter import analyze_and_clean_pages


def _detect_is_ltr(lang: str, blocks: list[dict[str, Any]], title: str = "") -> bool:
    lg = (lang or "auto").strip().lower()
    if lg.startswith("en"):
        return True
    if lg.startswith("ar"):
        return False
    sample = (title or "") + " " + " ".join(str(b.get("text", "")) for b in blocks[:25])
    ar_n = sum(1 for ch in sample if "\u0600" <= ch <= "\u06FF")
    en_n = sum(1 for ch in sample if "a" <= ch.lower() <= "z")
    return en_n > ar_n


def _set_dir_p(p, is_ltr: bool = False, align=None):
    pPr = p._p.get_or_add_pPr()
    bidi = pPr.find(qn("w:bidi")) or OxmlElement("w:bidi")
    if bidi.getparent() is None:
        pPr.append(bidi)
    bidi.set(qn("w:val"), "0" if is_ltr else "1")
    if align is not None:
        p.alignment = align
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if is_ltr else WD_ALIGN_PARAGRAPH.RIGHT


def _set_rtl_p(p, align=WD_ALIGN_PARAGRAPH.RIGHT):
    _set_dir_p(p, is_ltr=False, align=align)


def _add_run(p, text: str, size_pt: float = 15, bold: bool = False, color=None, is_ltr: bool = False):
    r = p.add_run(text)
    r.bold = bold
    r.font.name = "Georgia" if is_ltr else "Traditional Arabic"
    r.font.size = Pt(size_pt)
    if color:
        r.font.color.rgb = RGBColor(*color)
    rPr = r._r.get_or_add_rPr()
    rtl = rPr.find(qn("w:rtl")) or OxmlElement("w:rtl")
    if rtl.getparent() is None:
        rPr.append(rtl)
    rtl.set(qn("w:val"), "0" if is_ltr else "1")
    return r


def build_docx(
    pages_data: list[dict[str, Any]],
    output_path: str | Path,
    book_title: str = "",
    author: str = "",
    editor: str = "",
    edition: str = "",
    lang: str = "auto",
) -> Path:
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not out_path.name.lower().endswith(".docx"):
        out_path = out_path.with_suffix(".docx")

    data = analyze_and_clean_pages(pages_data, book_title=book_title, author=author, editor=editor)
    is_ltr = _detect_is_ltr(lang, data["blocks"], data["title"])
    final_author = (data.get("author") or "").strip()
    final_editor = (data.get("editor") or "").strip()
    final_edition = (edition or "").strip()
    body_size = 11.5 if is_ltr else 15.0

    doc = Document()
    for sec in doc.sections:
        sec_bidi = sec._sectPr.find(qn("w:bidi"))
        if sec_bidi is None:
            sec_bidi = OxmlElement("w:bidi")
            sec._sectPr.append(sec_bidi)
        sec_bidi.set(qn("w:val"), "0" if is_ltr else "1")
        sec.page_width, sec.page_height = Cm(14.8), Cm(21.0)
        sec.top_margin = sec.bottom_margin = Cm(2.0)
        sec.right_margin = Cm(1.8 if is_ltr else 2.0)
        sec.left_margin = Cm(2.0 if is_ltr else 1.8)

    # Conditional Identity Page: Title + Author (if present) + Editor/Muhaqqiq (if present) + Edition (if present)
    p_t = doc.add_paragraph()
    p_t.paragraph_format.space_before = Pt(80)
    _set_dir_p(p_t, is_ltr=is_ltr, align=WD_ALIGN_PARAGRAPH.CENTER)
    _add_run(p_t, data["title"], 22 if is_ltr else 24, True, (27, 67, 50), is_ltr=is_ltr)

    if final_author:
        p_a = doc.add_paragraph()
        p_a.paragraph_format.space_before = Pt(14)
        _set_dir_p(p_a, is_ltr=is_ltr, align=WD_ALIGN_PARAGRAPH.CENTER)
        _add_run(p_a, final_author, 14 if is_ltr else 18, True, is_ltr=is_ltr)

    if final_editor:
        p_e = doc.add_paragraph()
        p_e.paragraph_format.space_before = Pt(8)
        _set_dir_p(p_e, is_ltr=is_ltr, align=WD_ALIGN_PARAGRAPH.CENTER)
        ed_lbl = f"Edited by {final_editor}" if is_ltr else f"تحقيق: {final_editor}"
        _add_run(p_e, ed_lbl, 12 if is_ltr else 15, False, (74, 93, 84), is_ltr=is_ltr)

    if final_edition:
        p_ed = doc.add_paragraph()
        p_ed.paragraph_format.space_before = Pt(8)
        _set_dir_p(p_ed, is_ltr=is_ltr, align=WD_ALIGN_PARAGRAPH.CENTER)
        _add_run(p_ed, final_edition, 11 if is_ltr else 13.5, False, (100, 100, 100), is_ltr=is_ltr)

    doc.add_page_break()

    default_align = WD_ALIGN_PARAGRAPH.LEFT if is_ltr else WD_ALIGN_PARAGRAPH.RIGHT
    for i, b in enumerate(data["blocks"]):
        bt, txt = b["type"], b["text"]
        if bt == "h1":
            if i > 0:
                doc.add_page_break()
            p = doc.add_paragraph(style="Heading 1")
            _set_dir_p(p, is_ltr=is_ltr, align=WD_ALIGN_PARAGRAPH.CENTER)
            p.paragraph_format.keep_with_next = True
            _add_run(p, txt, 17 if is_ltr else 20, True, (27, 67, 50), is_ltr=is_ltr)
        elif bt == "h2":
            p = doc.add_paragraph(style="Heading 2")
            _set_dir_p(p, is_ltr=is_ltr, align=default_align)
            p.paragraph_format.keep_with_next = True
            _add_run(p, txt, 14 if is_ltr else 17, True, is_ltr=is_ltr)
        elif bt == "h3":
            p = doc.add_paragraph(style="Heading 3")
            _set_dir_p(p, is_ltr=is_ltr, align=default_align)
            p.paragraph_format.keep_with_next = True
            _add_run(p, txt, 12.5 if is_ltr else 16, True, is_ltr=is_ltr)
        else:
            p = doc.add_paragraph()
            _set_dir_p(p, is_ltr=is_ltr, align=default_align)
            _add_run(p, txt, body_size, is_ltr=is_ltr)

    if data["footnotes"]:
        doc.add_page_break()
        ph = doc.add_paragraph(style="Heading 1")
        _set_dir_p(ph, is_ltr=is_ltr, align=WD_ALIGN_PARAGRAPH.CENTER)
        _add_run(ph, "Footnotes" if is_ltr else "الهوامش والحواشي", 16 if is_ltr else 19, True, (27, 67, 50), is_ltr=is_ltr)
        fn_size = 10.5 if is_ltr else 13.0
        for fn in data["footnotes"]:
            pf = doc.add_paragraph()
            _set_dir_p(pf, is_ltr=is_ltr, align=default_align)
            pf.paragraph_format.keep_together = True
            _add_run(pf, f"[{fn['num']}] ", fn_size, True, is_ltr=is_ltr)
            _add_run(pf, fn["text"], fn_size, is_ltr=is_ltr)

    doc.save(str(out_path))
    return out_path
