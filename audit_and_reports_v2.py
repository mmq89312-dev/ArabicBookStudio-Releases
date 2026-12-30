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
    """Generates priority-sorted audit_diff.html with readiness & coreference notes."""

    def generate(
        self,
        work_dir: Path,
        results: List[dict],
        discourse_map: Optional[dict] = None,
        book_title: str = "ArabicBookStudio Report",
        filename: str = "audit_diff.html",
    ) -> Path:
        all_issues: List[dict] = []
        counts = {"ready": 0, "term_review": 0, "fn_missing": 0}
        blocked_chunk_ids: List[str] = []

        for r in results:
            st = r.get("status", "ready")
            counts[st] = counts.get(st, 0) + 1
            if st == "fn_missing":
                cid = str(r.get("chunk_id", "")).strip()
                if cid and cid not in blocked_chunk_ids:
                    blocked_chunk_ids.append(cid)
            for iss in r.get("issues", []):
                item = dict(iss)
                item["page_number"] = r.get("page_number", 0)
                all_issues.append(item)

        # Sort from highest priority (critical) to lowest (info), then by page number
        all_issues.sort(key=lambda x: (SEVERITY_ORDER.get(x.get("severity", "info"), 2), x.get("page_number", 0)))

        overall_status = (
            "fn_missing" if counts["fn_missing"] > 0
            else "term_review" if counts["term_review"] > 0
            else "ready"
        )
        badge_text, badge_fg, badge_bg = STATUS_BADGES[overall_status]

        export_stop_banner = ""
        if counts["fn_missing"] > 0:
            ids_preview = ", ".join(html.escape(c) for c in blocked_chunk_ids[:25])
            extra_n = f" (+{len(blocked_chunk_ids) - 25})" if len(blocked_chunk_ids) > 25 else ""
            export_stop_banner = f"""
            <div class="stop-banner">
              <strong>⛔ بوابة النشر موقوفة (Export Blocked):</strong>
              توجد <b>{counts['fn_missing']}</b> مقاطع حرجة (نقص وسم/هامش، تسرّب وسوم، أو بتر في الترجمة) لم تُحفظ في الكاش.
              يُمنع اعتماد النسخة للنشر قبل إعادة ترجمة المقاطع التالية ومعالجتها:
              <div class="blocked-ids"><code>{ids_preview}{extra_n}</code></div>
            </div>
            """

        rows_html = []
        for idx, iss in enumerate(all_issues, 1):
            sev = iss.get("severity", "info")
            sev_label, fg, bg = SEVERITY_LABELS.get(sev, SEVERITY_LABELS["info"])
            chunk_id = html.escape(str(iss.get("chunk_id", "")))
            code = html.escape(str(iss.get("code", "")))
            msg = html.escape(str(iss.get("message", "")))
            src = html.escape(str(iss.get("source_excerpt", "")))
            tgt = html.escape(str(iss.get("target_excerpt", "")))
            page = iss.get("page_number", "-")

            rows_html.append(f"""
            <div class="issue-card" style="border-right: 5px solid {fg}; background: {bg};">
                <div class="issue-head">
                    <span class="pill" style="background:{fg}; color:#fff;">#{idx} {sev_label}</span>
                    <span class="meta">الكود: <b>{code}</b> | الصفحة: <b>{page}</b> | المقطع: <code>{chunk_id}</code></span>
                    <button class="jump-btn" onclick="copyChunkId('{chunk_id}')">نسخ معرّف المقطع للقفز</button>
                </div>
                <p class="msg">{msg}</p>
                <div class="diff-grid">
                    <div><b>الأصل:</b><div class="box">{src}</div></div>
                    <div><b>المترجم/النهائي:</b><div class="box">{tgt}</div></div>
                </div>
            </div>
            """)

        # Coreference & Discourse Map section
        coref_html = "<p>لا توجد ملاحظات ضمائر مسجلة في هذه الجلسة.</p>"
        if discourse_map:
            coref_json = html.escape(json.dumps(discourse_map, ensure_ascii=False, indent=2))
            coref_html = f"<pre class='code-box'>{coref_json}</pre>"

        doc = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<title>تقرير التدقيق — {html.escape(book_title)}</title>
<style>
  body {{ font-family: 'Segoe UI', Tahoma, sans-serif; background:#f7f8fa; color:#222; margin:0; padding:24px; line-height:1.6; }}
  .container {{ max-width: 1100px; margin: auto; }}
  .header {{ background:#fff; padding:20px; border-radius:10px; box-shadow:0 2px 6px rgba(0,0,0,0.06); margin-bottom:20px; }}
  .badge {{ display:inline-block; padding:6px 14px; border-radius:20px; font-weight:bold; color:{badge_fg}; background:{badge_bg}; }}
  .stop-banner {{ margin-top:14px; padding:14px 16px; border-radius:8px; background:#ffebee; border:2px solid #c62828; color:#7f0000; font-size:14px; }}
  .blocked-ids {{ margin-top:8px; direction:ltr; text-align:left; background:#fff; padding:8px 10px; border-radius:6px; border:1px solid #ef9a9a; word-break:break-word; }}
  .stats {{ display:flex; gap:16px; margin-top:12px; flex-wrap:wrap; }}
  .stat {{ background:#f1f3f5; padding:8px 14px; border-radius:8px; font-size:14px; }}
  .issue-card {{ padding:14px 16px; border-radius:8px; margin-bottom:14px; }}
  .issue-head {{ display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; }}
  .pill {{ padding:3px 10px; border-radius:12px; font-size:12px; font-weight:bold; }}
  .jump-btn {{ background:#263238; color:#fff; border:none; padding:6px 12px; border-radius:6px; cursor:pointer; font-size:12px; }}
  .jump-btn:hover {{ background:#37474f; }}
  .diff-grid {{ display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:8px; }}
  .box {{ background:#fff; padding:10px; border-radius:6px; border:1px solid #ddd; font-size:14px; white-space:pre-wrap; }}
  .code-box {{ background:#1e1e1e; color:#dcdcdc; padding:14px; border-radius:8px; overflow:auto; direction:ltr; text-align:left; font-size:13px; }}
</style>
<script>
  function copyChunkId(id) {{
    navigator.clipboard.writeText(id);
    alert("تم نسخ معرّف المقطع: " + id + " — ابحث عنه مباشرة في working_copy.");
  }}
</script>
</head>
<body>
<div class="container">
  <div class="header">
    <h2>تقرير التدقيق المصنّف بالأولوية (audit_diff) — {html.escape(book_title)}</h2>
    <div class="badge">مؤشر الجاهزية: {badge_text}</div>
    {export_stop_banner}
    <div class="stats">
      <div class="stat">جاهز (ready): <b>{counts['ready']}</b></div>
      <div class="stat">مراجعة (term_review): <b>{counts['term_review']}</b></div>
      <div class="stat">نقص وسم/هامش (fn_missing): <b>{counts['fn_missing']}</b></div>
      <div class="stat">إجمالي الملاحظات: <b>{len(all_issues)}</b></div>
    </div>
  </div>

  <h3>1. الملاحظات المرتّبة حسب الأولوية</h3>
  {''.join(rows_html) if rows_html else '<p>لا توجد أي ملاحظات أو أخطاء — جميع المقاطع جاهزة.</p>'}

  <h3>2. خريطة الضمائر والإحالات (book_discourse_map)</h3>
  {coref_html}
</div>
</body>
</html>"""

        out_path = work_dir / filename
        out_path.write_text(doc, encoding="utf-8")
        return out_path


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