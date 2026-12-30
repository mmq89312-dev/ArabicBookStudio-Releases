# -*- coding: utf-8 -*-
r"""
ArabicBookStudio V60 — 6-Stage Publishing Pipeline Core (Stages 1-3 + Session Resume)
Single Source of Truth: Word (RTL) -> Derived EPUB3
"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path
from typing import Any

import deterministic_cleaner as _dc


class BookProjectSession:
    """Manages local project folder and stage checkpoints for seamless Resume."""

    def __init__(self, source_path: str | Path, output_dir: str | Path | None = None) -> None:
        self.source_path = Path(source_path)
        base_out = Path(output_dir) if output_dir else self.source_path.parent
        self.book_stem = self.source_path.stem
        self.project_dir = base_out / f"{self.book_stem}_ABS_Project"
        self.project_dir.mkdir(parents=True, exist_ok=True)

        self.state_file = self.project_dir / "state.json"
        self.metadata_file = self.project_dir / "metadata.json"
        self.pagemap_file = self.project_dir / "pages_map.json"
        self.word_draft_file = self.project_dir / f"{self.book_stem}_draft_rtl.docx"
        self.word_final_file = base_out / f"{self.book_stem}.docx"
        self.epub_final_file = base_out / f"{self.book_stem}.epub"
        self.diff_report_file = self.project_dir / "diff_report.json"

        self.state = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {
            "source": str(self.source_path),
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "completed_stages": [],
            "last_page_processed": 0,
            "status": "initialized",
        }

    def mark_stage_done(self, stage_num: int, extra: dict[str, Any] | None = None) -> None:
        done = set(self.state.get("completed_stages", []))
        done.add(stage_num)
        self.state["completed_stages"] = sorted(done)
        self.state["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        if extra:
            self.state.update(extra)
        self.state_file.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), encoding="utf-8")

    def is_stage_done(self, stage_num: int) -> bool:
        return stage_num in self.state.get("completed_stages", [])


# ==============================================================================
# المرحلة 1: قراءة الغلاف ومعلومات الكتاب (metadata.json)
# ==============================================================================
def stage1_extract_metadata(
    session: BookProjectSession,
    initial_pages: list[dict[str, Any]] | None = None,
    override_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if session.is_stage_done(1) and session.metadata_file.exists() and not override_meta:
        return json.loads(session.metadata_file.read_text(encoding="utf-8"))

    meta: dict[str, Any] = {
        "book_title": session.book_stem.replace("_", " "),
        "author": "",
        "editor": "",
        "publisher": "",
        "edition": "",
        "isbn": "",
        "glossary_terms": [],
    }

    # Auto-extract from cover / title_page / cataloging pages if available
    if initial_pages:
        for pg in initial_pages[:6]:
            pg_meta = pg.get("meta") or {}
            if pg_meta.get("book_title") and len(str(pg_meta["book_title"])) > len(meta["book_title"]):
                meta["book_title"] = str(pg_meta["book_title"]).strip()
            if pg_meta.get("author") and not meta["author"]:
                meta["author"] = str(pg_meta["author"]).strip()
            if pg_meta.get("publisher") and not meta["publisher"]:
                meta["publisher"] = str(pg_meta["publisher"]).strip()

    if override_meta:
        for k, v in override_meta.items():
            if v is not None and str(v).strip():
                meta[k] = v

    session.metadata_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    session.mark_stage_done(1, {"book_title": meta["book_title"]})
    return meta


# ==============================================================================
# المرحلة 2: تفريغ النصوص والحواشي والشعر وبناء خريطة الصفحات (pages_map.json)
# ==============================================================================
def stage2_build_page_map(
    session: BookProjectSession,
    raw_pages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if session.is_stage_done(2) and session.pagemap_file.exists():
        return json.loads(session.pagemap_file.read_text(encoding="utf-8"))

    glossary = _dc.load_heritage_glossary()
    pages_map: list[dict[str, Any]] = []
    total_fixes = 0
    total_footnotes = 0

    for idx, pg in enumerate(raw_pages, start=1):
        pnum = pg.get("page_number", idx)
        ptype = pg.get("page_type", "body")
        if ptype == "blank":
            continue

        raw_blocks = pg.get("blocks") or []
        if not raw_blocks and pg.get("body"):
            raw_blocks = [{"type": "paragraph", "text": ln} for ln in str(pg["body"]).splitlines() if ln.strip()]

        clean_blocks, fixes = _dc.clean_blocks_layer1(raw_blocks)
        total_fixes += fixes

        # Clean footnote items deterministically
        fn_items: list[dict[str, str]] = []
        for fn in pg.get("footnote_items") or []:
            ftxt, ffix = _dc.clean_text_deterministic(str(fn.get("text", "")), glossary=glossary)
            total_fixes += ffix
            if ftxt:
                fn_items.append({"num": str(fn.get("num", "")).strip(), "text": ftxt})
        total_footnotes += len(fn_items)

        pages_map.append({
            "page_number": pnum,
            "page_type": ptype,
            "blocks": clean_blocks,
            "footnote_items": fn_items,
        })

    session.pagemap_file.write_text(json.dumps(pages_map, ensure_ascii=False, indent=2), encoding="utf-8")
    session.mark_stage_done(2, {
        "total_pages": len(pages_map),
        "total_footnotes": total_footnotes,
        "deterministic_fixes": total_fixes,
    })
    return pages_map


# ==============================================================================
# المرحلة 3: بناء مسودة Word (RTL) القياسية — مصدر الحقيقة الوحيد
# ==============================================================================
def _set_paragraph_rtl(paragraph) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    pPr = paragraph._p.get_or_add_pPr()
    bidi = OxmlElement("w:bidi")
    bidi.set(qn("w:val"), "1")
    pPr.append(bidi)
    for run in paragraph.runs:
        rPr = run._r.get_or_add_rPr()
        rtl = OxmlElement("w:rtl")
        rtl.set(qn("w:val"), "1")
        rPr.append(rtl)


def stage3_build_word_rtl(
    session: BookProjectSession,
    pages_map: list[dict[str, Any]] | None = None,
    meta: dict[str, Any] | None = None,
    export_final: bool = True,
) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    if pages_map is None and session.pagemap_file.exists():
        pages_map = json.loads(session.pagemap_file.read_text(encoding="utf-8"))
    if meta is None and session.metadata_file.exists():
        meta = json.loads(session.metadata_file.read_text(encoding="utf-8"))

    pages_map = pages_map or []
    meta = meta or {}

    doc = Document()
    # Set document core properties
    doc.core_properties.title = str(meta.get("book_title", session.book_stem))
    doc.core_properties.author = str(meta.get("author", ""))

    # Configure Normal style for unified Arabic body font (14pt Traditional Arabic / Amiri)
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Traditional Arabic"
    normal_style.font.size = Pt(14)

    all_footnotes: list[tuple[int, str, str]] = []

    for pg in pages_map:
        pnum = pg.get("page_number", 0)
        for blk in pg.get("blocks") or []:
            btype = str(blk.get("type", "paragraph")).lower()
            txt = str(blk.get("text", "")).strip()
            if not txt:
                continue

            if btype in ("h1", "h2", "h3"):
                lvl = int(btype[1])
                p = doc.add_heading(txt, level=lvl)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if lvl == 1 else WD_ALIGN_PARAGRAPH.RIGHT
                _set_paragraph_rtl(p)
            elif btype == "poetry" and "***" in txt:
                parts = [s.strip() for s in txt.split("***", 1)]
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = p.add_run(f"{parts[0]}    ***    {parts[1]}")
                r.font.size = Pt(14)
                _set_paragraph_rtl(p)
            else:
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                r = p.add_run(txt)
                r.font.size = Pt(14)
                _set_paragraph_rtl(p)

        for fn in pg.get("footnote_items") or []:
            all_footnotes.append((pnum, str(fn.get("num", "")), str(fn.get("text", ""))))

    # Append structured footnotes section at the end for single-source-of-truth parity
    if all_footnotes:
        doc.add_page_break()
        h = doc.add_heading("الهوامش والحواشي", level=1)
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_paragraph_rtl(h)
        for pnum, fnum, ftxt in all_footnotes:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = p.add_run(f"[ص {pnum} - ({fnum})] {ftxt}")
            r.font.size = Pt(12)
            _set_paragraph_rtl(p)

    doc.save(str(session.word_draft_file))
    if export_final:
        doc.save(str(session.word_final_file))

    session.mark_stage_done(3, {
        "word_draft": str(session.word_draft_file),
        "word_final": str(session.word_final_file) if export_final else "",
    })
    return session.word_final_file if export_final else session.word_draft_file
