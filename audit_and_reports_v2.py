# -*- coding: utf-8 -*-
"""
ArabicBookStudio - Stage 2: Page Map, Priority Audit Diff, and Visual Capture Report
Zero external dependencies (Python standard library only).
"""

from __future__ import annotations
import html
import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional


# ---------------------------------------------------------------------------
# 1. Page Map Builder (page_map.json)
# ---------------------------------------------------------------------------

@dataclass
class FigureRef:
    fig_id: str
    image_path: str
    caption: str = ""
    bbox: Optional[List[float]] = None   # [x0, y0, x1, y1]
    low_dpi: bool = False                # True -> flags LOW_DPI_ASSET


@dataclass
class PageEntry:
    page_number: int
    image_path: Optional[str] = None
    chunk_ids: List[str] = field(default_factory=list)
    footnote_ids: List[str] = field(default_factory=list)
    figures: List[FigureRef] = field(default_factory=list)


class PageMapBuilder:
    """Indexes original pages, chunks, footnotes, and figures into page_map.json."""

    def __init__(self, work_dir: Path):
        self.work_dir = work_dir
        self.pages: Dict[int, PageEntry] = {}

    def register_page(self, page_number: int, image_path: Optional[str] = None) -> PageEntry:
        if page_number not in self.pages:
            self.pages[page_number] = PageEntry(page_number=page_number, image_path=image_path)
        elif image_path:
            self.pages[page_number].image_path = image_path
        return self.pages[page_number]

    def add_chunk(self, page_number: int, chunk_id: str, is_footnote: bool = False) -> None:
        entry = self.register_page(page_number)
        target_list = entry.footnote_ids if is_footnote else entry.chunk_ids
        if chunk_id not in target_list:
            target_list.append(chunk_id)

    def add_figure(self, page_number: int, fig: FigureRef) -> None:
        entry = self.register_page(page_number)
        entry.figures.append(fig)

    def save(self, filename: str = "page_map.json") -> Path:
        ordered = [asdict(self.pages[p]) for p in sorted(self.pages.keys())]
        payload = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "total_pages": len(ordered),
            "pages": ordered,
        }
        out_path = self.work_dir / filename
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return out_path


# ---------------------------------------------------------------------------
# 2. Priority-Classified Audit Diff Report (audit_diff.html)
# ---------------------------------------------------------------------------

SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}
SEVERITY_LABELS = {
    "critical": ("حرج — يتطلب مراجعة فورية", "#c62828", "#ffebee"),
    "warning": ("تحذير — مراجعة مصطلحية/رقمية", "#ef6c00", "#fff3e0"),
    "info": ("ملاحظة مرجعية (دون تعديل قسري)", "#1565c0", "#e3f2fd"),
}
STATUS_BADGES = {
    "ready": ("جاهز للنشر (ready)", "#2e7d32", "#e8f5e9"),
    "term_review": ("يحتاج مراجعة (term_review)", "#ef6c00", "#fff3e0"),
    "fn_missing": ("نقص وسم/هامش (fn_missing)", "#c62828", "#ffebee"),
}


class AuditDiffReporter:
    """Generates unified self-contained translation review & alignment report (audit_diff.html)."""

    def generate(
        self,
        work_dir: Path,
        results: List[dict],
        discourse_map: Optional[dict] = None,
        book_title: str = "ArabicBookStudio Report",
        filename: str = "audit_diff.html",
        word_filename: str = "",
    ) -> Path:
        import review_report_suite as _rrs

        unified_issues: List[dict] = []
        alignment_items: List[dict] = []
        blocked_chunk_ids: List[str] = []

        cur_section = ""
        iss_seq = 0

        for idx, r in enumerate(results or [], start=1):
            st = str(r.get("status") or "ready")
            cid = str(r.get("chunk_id") or f"P_{idx}").strip()
            orig_pg = r.get("orig_page") or r.get("page_number") or idx
            word_idx = r.get("word_para_index") or idx
            kind = str(r.get("kind") or "body").lower()
            src_full = str(r.get("source_text") or r.get("source") or "")
            dst_full = str(r.get("target_text") or r.get("translated_text") or r.get("translated") or r.get("target") or "")
            sec = str(r.get("section") or "")

            if sec:
                cur_section = sec
            elif kind in ("h1", "h2", "h3", "heading", "title") and (dst_full or src_full):
                cur_section = (dst_full or src_full)[:80]

            if kind == "footnote":
                word_ref = f"حاشية سفلية في Word ({cid})"
                kind_lbl = "حاشية سفلية"
            elif kind in ("h1", "h2", "h3", "heading", "title"):
                word_ref = f"عنوان — فقرة Word #{word_idx}"
                kind_lbl = "عنوان فصل / قسم"
            else:
                word_ref = f"فقرة Word #{word_idx}"
                kind_lbl = "فقرة مترجمة"

            if st == "fn_missing":
                if cid and cid not in blocked_chunk_ids:
                    blocked_chunk_ids.append(cid)
                al_status = "critical"
            elif st == "term_review":
                al_status = "warning"
            else:
                al_status = "ok"

            row_issues = r.get("issues") or []
            for iss in row_issues:
                iss_seq += 1
                item = dict(iss) if isinstance(iss, dict) else getattr(iss, "__dict__", {})
                src_ex = str(item.get("source_excerpt") or src_full)
                tgt_ex = str(item.get("target_excerpt") or dst_full)
                unified_issues.append({
                    "id": f"TR_{iss_seq:04d}",
                    "severity": str(item.get("severity") or ("critical" if st == "fn_missing" else "warning")),
                    "code": str(item.get("code") or st),
                    "message": str(item.get("message") or ""),
                    "orig_page": orig_pg,
                    "word_ref": f"{word_ref} ({cid})",
                    "section": cur_section,
                    "source_text": src_ex,
                    "exported_text": tgt_ex,
                    "search_phrase": _rrs.extract_word_search_phrase(tgt_ex or src_ex),
                })

            # Fallback snippet if full text wasn't provided by legacy callers
            if not src_full and row_issues:
                first_i = row_issues[0] if isinstance(row_issues[0], dict) else getattr(row_issues[0], "__dict__", {})
                src_full = str(first_i.get("source_excerpt") or "")
                dst_full = str(first_i.get("target_excerpt") or "")

            if src_full or dst_full:
                alignment_items.append({
                    "index": idx,
                    "orig_page": orig_pg,
                    "word_ref": word_ref,
                    "section": cur_section,
                    "kind_label": kind_lbl,
                    "status": al_status,
                    "source_text": src_full,
                    "exported_text": dst_full,
                    "search_phrase": _rrs.extract_word_search_phrase(dst_full or src_full),
                })

        out_path = Path(work_dir) / filename
        inferred_word = word_filename or (f"{book_title}.docx" if not str(book_title).lower().endswith(".docx") else book_title)
        return _rrs.render_unified_review_report(
            out_path,
            mode="translation",
            book_title=book_title,
            word_filename=inferred_word,
            issues=unified_issues,
            alignment_items=alignment_items,
            discourse_map=discourse_map,
            blocked_ids=blocked_chunk_ids,
        )


# ---------------------------------------------------------------------------
# 3. Visual Capture Report (capture_report.html — Page 1 to Last Page)
# ---------------------------------------------------------------------------

@dataclass
class CapturePageItem:
    page_number: int
    image_rel_path: Optional[str]
    source_body: str
    source_footnotes: str
    final_copyable_text: str


class CaptureReportGenerator:
    """
    Generates capture_report.html strictly ordered from Page 1 to the last page:
    Original Image -> Extracted Text & Footnotes -> Copyable Final/Translated Text.
    """

    def generate(
        self,
        work_dir: Path,
        pages: List[CapturePageItem],
        book_title: str = "Visual Capture Report",
        filename: str = "capture_report.html",
    ) -> Path:
        ordered = sorted(pages, key=lambda p: p.page_number)
        cards_html = []

        for item in ordered:
            img_block = (
                f'<img src="{html.escape(item.image_rel_path)}" alt="Page {item.page_number}" class="page-img" />'
                if item.image_rel_path
                else '<div class="no-img">لا توجد صورة أصلية لهذه الصفحة</div>'
            )
            src_body = html.escape(item.source_body)
            src_fn = html.escape(item.source_footnotes) if item.source_footnotes else "—"
            final_txt = html.escape(item.final_copyable_text)
            ta_id = f"copy_p_{item.page_number}"

            cards_html.append(f"""
            <section class="page-card" id="page-{item.page_number}">
              <div class="page-title">صفحة {item.page_number}</div>
              <div class="grid-3">
                <div class="col">
                  <h4>1) الصورة الأصلية</h4>
                  {img_block}
                </div>
                <div class="col">
                  <h4>2) النص المستخرج والهوامش</h4>
                  <div class="text-box">{src_body}</div>
                  <div class="fn-box"><b>الهوامش:</b><br>{src_fn}</div>
                </div>
                <div class="col">
                  <h4>3) العبارة/الترجمة القابلة للنسخ</h4>
                  <textarea id="{ta_id}" class="copy-area" readonly>{final_txt}</textarea>
                  <button class="copy-btn" onclick="copyText('{ta_id}')">نسخ النص</button>
                </div>
              </div>
            </section>
            """)

        doc = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<title>تقرير الكابتشر المصوّر — {html.escape(book_title)}</title>
<style>
  body {{ font-family: 'Segoe UI', Tahoma, sans-serif; background:#f4f6f8; color:#222; margin:0; padding:20px; }}
  .container {{ max-width: 1350px; margin: auto; }}
  .page-card {{ background:#fff; border-radius:10px; padding:16px; margin-bottom:20px; box-shadow:0 2px 6px rgba(0,0,0,0.06); }}
  .page-title {{ font-size:18px; font-weight:bold; color:#1565c0; border-bottom:1px solid #eee; padding-bottom:8px; margin-bottom:12px; }}
  .grid-3 {{ display:grid; grid-template-columns: 1fr 1fr 1fr; gap:14px; }}
  .page-img {{ max-width:100%; height:auto; border:1px solid #ddd; border-radius:6px; }}
  .no-img {{ background:#eee; padding:30px; text-align:center; border-radius:6px; color:#666; }}
  .text-box, .fn-box {{ background:#fafafa; border:1px solid #e0e0e0; border-radius:6px; padding:10px; white-space:pre-wrap; font-size:14px; margin-bottom:8px; }}
  .fn-box {{ background:#fffde7; font-size:13px; }}
  .copy-area {{ width:100%; min-height:220px; padding:10px; border:1px solid #cfd8dc; border-radius:6px; font-family:inherit; font-size:14px; box-sizing:border-box; }}
  .copy-btn {{ margin-top:8px; background:#2e7d32; color:#fff; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:bold; }}
  .copy-btn:hover {{ background:#1b5e20; }}
</style>
<script>
  function copyText(id) {{
    const el = document.getElementById(id);
    el.select();
    navigator.clipboard.writeText(el.value);
  }}
</script>
</head>
<body>
<div class="container">
  <h2>تقرير الكابتشر المصوّر (من الصفحة الأولى إلى الأخيرة) — {html.escape(book_title)}</h2>
  {''.join(cards_html)}
</div>
</body>
</html>"""

        out_path = work_dir / filename
        out_path.write_text(doc, encoding="utf-8")
        return out_path