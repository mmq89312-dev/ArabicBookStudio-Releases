# -*- coding: utf-8 -*-
import html
import mimetypes
import re
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

_EMPTY_FN_PREFIX_RE = re.compile(r"^[\(\[]\s*[\)\]]\s*[-–—:.\s]*")
_INLINE_TOKEN_RE = re.compile(r"(<(?:b|strong)>.*?</(?:b|strong)>|\[\[FN_[A-Za-z0-9_\-]+\]\])", re.I | re.S)
_BOLD_INNER_RE = re.compile(r"^<(?:b|strong)>(.*)</(?:b|strong)>$", re.I | re.S)
_FN_TOKEN_RE = re.compile(r"^\[\[FN_([A-Za-z0-9_\-]+)\]\]$")
_STRAY_BOLD_TAG_RE = re.compile(r"</?(?:b|strong)>", re.I)


def _clean_fn_text(text: str) -> str:
    return _EMPTY_FN_PREFIX_RE.sub("", (text or "").strip()).strip()


def _fn_seq_maps(chunks: list[dict]) -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """
    Assigns sequential display numbers (1, 2, 3...) to footnote chunks and returns:
    (id_to_display_num, [(fn_id, disp_num, clean_text), ...])
    """
    id_to_disp: dict[str, str] = {}
    ordered_fns: list[tuple[str, str, str]] = []
    seq = 0
    for c in chunks:
        if c.get("kind") != "footnote":
            continue
        raw_txt = (c.get("dst_text") or c.get("text") or "").strip()
        clean_ft = _clean_fn_text(raw_txt)
        if not clean_ft:
            continue
        seq += 1
        fn_id = str(c.get("fn_id") or re.sub(r"^FN_", "", str(c.get("chunk_id") or seq))).strip()
        disp = str(seq)
        id_to_disp[fn_id] = disp
        ordered_fns.append((fn_id, disp, clean_ft))
    return id_to_disp, ordered_fns


def _add_rich_runs_docx(paragraph, raw_text: str, id_to_disp: dict[str, str]) -> None:
    """Renders preserved <b>/<strong> spans as Word bold runs and [[FN_id]] as superscript numbers."""
    for part in _INLINE_TOKEN_RE.split(raw_text or ""):
        if not part:
            continue
        mb = _BOLD_INNER_RE.match(part)
        if mb:
            inner = _STRAY_BOLD_TAG_RE.sub("", mb.group(1))
            if inner:
                r = paragraph.add_run(inner)
                r.bold = True
            continue
        mf = _FN_TOKEN_RE.match(part)
        if mf:
            fid = mf.group(1)
            disp = id_to_disp.get(fid, fid)
            r = paragraph.add_run(f"({disp})")
            r.font.superscript = True
            r.bold = True
            continue
        clean_part = _STRAY_BOLD_TAG_RE.sub("", part)
        if clean_part:
            paragraph.add_run(clean_part)


def _render_inline_xhtml(raw_text: str, id_to_disp: dict[str, str], linked_ids: set[str]) -> str:
    """Safely renders <b>/<strong> as valid XHTML <strong> and [[FN_id]] as clickable EPUB3 noterefs."""
    out: list[str] = []
    for part in _INLINE_TOKEN_RE.split(raw_text or ""):
        if not part:
            continue
        mb = _BOLD_INNER_RE.match(part)
        if mb:
            inner = _STRAY_BOLD_TAG_RE.sub("", mb.group(1))
            if inner:
                out.append(f"<strong>{html.escape(inner)}</strong>")
            continue
        mf = _FN_TOKEN_RE.match(part)
        if mf:
            fid = mf.group(1)
            safe_fid = re.sub(r"[^A-Za-z0-9_\-]", "_", fid)
            disp = id_to_disp.get(fid, fid)
            if fid in id_to_disp:
                linked_ids.add(fid)
                out.append(
                    f'<a epub:type="noteref" role="doc-noteref" class="noteref" '
                    f'id="fnref_{safe_fid}" href="#fn_{safe_fid}"><sup>({html.escape(disp)})</sup></a>'
                )
            else:
                out.append(f"<sup>({html.escape(disp)})</sup>")
            continue
        clean_part = _STRAY_BOLD_TAG_RE.sub("", part)
        if clean_part:
            out.append(html.escape(clean_part))
    return "".join(out)


def export_translated_docx(
    chunks: list[dict],
    out_path: Path,
    direction: str = "ar_to_en",
    book_title: str = "Translated Book",
    max_image_width_inches: float = 4.6,
    author: str = "",
    editor: str = "",
) -> Path:
    """تصدير ملف Word مضبوط الاتجاه (LTR/RTL) مع صفحة هوية مشروطة وحفظ الخط العريض وإحالات الهوامش."""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    is_ltr = (direction == "ar_to_en")
    final_title = (book_title or "").strip() or ("Translated Book" if is_ltr else "كتاب مترجم")
    final_author = (author or "").strip()
    final_editor = (editor or "").strip()
    id_to_disp, ordered_fns = _fn_seq_maps(chunks)
    doc = Document()

    sectPr = doc.sections[0]._sectPr
    bidi = OxmlElement("w:bidi")
    bidi.set(qn("w:val"), "0" if is_ltr else "1")
    sectPr.append(bidi)

    def _set_p_dir(p, align_center: bool = False):
        pPr = p._p.get_or_add_pPr()
        pb = OxmlElement("w:bidi")
        pb.set(qn("w:val"), "0" if is_ltr else "1")
        pPr.append(pb)
        if align_center:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        else:
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if is_ltr else WD_ALIGN_PARAGRAPH.RIGHT

    def _add_id_line(text: str, size_pt: float, bold: bool = False, color=None, space_before: float = 8):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before)
        _set_p_dir(p, align_center=True)
        r = p.add_run(text)
        r.bold = bold
        r.font.size = Pt(size_pt)
        r.font.name = "Georgia" if is_ltr else "Traditional Arabic"
        if color:
            r.font.color.rgb = RGBColor(*color)
        return p

    # Conditional Identity Page: Title + Author (only if present) + Editor/Muhaqqiq (only if present)
    _add_id_line("❖ ──────── ❖", 12, False, (154, 138, 98), space_before=64)
    _add_id_line(final_title, 22 if is_ltr else 24, True, (18, 61, 48), space_before=16)
    if final_author:
        _add_id_line(final_author, 14 if is_ltr else 17, True, (44, 62, 53), space_before=12)
    if final_editor:
        ed_lbl = f"Edited by {final_editor}" if is_ltr else f"تحقيق: {final_editor}"
        _add_id_line(ed_lbl, 12 if is_ltr else 14.5, False, (74, 93, 84), space_before=8)
    _add_id_line("❖ ──────── ❖", 12, False, (154, 138, 98), space_before=16)
    doc.add_page_break()

    # جدول محتويات تلقائي من العناوين Heading 1/2/3
    toc_entries = [
        (
            int(c.get("level", 1) or 1),
            _STRAY_BOLD_TAG_RE.sub("", re.sub(r"\[\[FN_[A-Za-z0-9_\-]+\]\]", "", (c.get("dst_text") or c.get("text") or ""))).strip(),
        )
        for c in chunks
        if c.get("kind") == "heading"
        and int(c.get("level", 0) or 0) in (1, 2, 3)
        and (c.get("dst_text") or c.get("text") or "").strip()
    ]
    if toc_entries:
        th = doc.add_heading("Table of Contents" if is_ltr else "فهرس المحتويات", level=1)
        th.paragraph_format.keep_with_next = True
        _set_p_dir(th)
        for lvl, htxt in toc_entries:
            indent = "    " * max(0, lvl - 1)
            tp = doc.add_paragraph(f"{indent}• {htxt}")
            tp.paragraph_format.line_spacing = 1.15
            _set_p_dir(tp)
        doc.add_page_break()

    for c in chunks:
        kind = c.get("kind", "body")
        lvl = int(c.get("level", 0) or 0)
        txt = (c.get("dst_text") or c.get("text") or "").strip()

        if kind == "figure":
            img_raw = c.get("image_path")
            cap = _STRAY_BOLD_TAG_RE.sub("", txt or (c.get("caption") or "").strip())
            p_img = doc.add_paragraph()
            p_img.paragraph_format.keep_with_next = True
            _set_p_dir(p_img, align_center=True)
            if img_raw and Path(img_raw).is_file():
                p_img.add_run().add_picture(str(img_raw), width=Inches(max_image_width_inches))
            else:
                p_img.add_run(f"[صورة مفقودة: {Path(img_raw).name if img_raw else 'figure'}]")
            if cap:
                p_cap = doc.add_paragraph(cap)
                _set_p_dir(p_cap, align_center=True)
                for r in p_cap.runs:
                    r.font.size = Pt(11)
                    r.italic = True
            continue

        if not txt or kind == "footnote":
            continue
        if kind == "heading" and lvl in (1, 2, 3):
            clean_h = _STRAY_BOLD_TAG_RE.sub("", re.sub(r"\[\[FN_[A-Za-z0-9_\-]+\]\]", "", txt)).strip()
            hp = doc.add_heading(clean_h, level=lvl)
            hp.paragraph_format.keep_with_next = True
            _set_p_dir(hp)
        else:
            bp = doc.add_paragraph()
            bp.paragraph_format.line_spacing = 1.15
            _set_p_dir(bp)
            _add_rich_runs_docx(bp, txt, id_to_disp)

    if ordered_fns:
        doc.add_page_break()
        fh = doc.add_heading("Footnotes" if is_ltr else "الهوامش", level=1)
        fh.paragraph_format.keep_with_next = True
        _set_p_dir(fh)
        for _fid, disp_num, ftxt in ordered_fns:
            fp = doc.add_paragraph()
            fp.paragraph_format.line_spacing = 1.15
            _set_p_dir(fp)
            r_num = fp.add_run(f"[{disp_num}] ")
            r_num.bold = True
            _add_rich_runs_docx(fp, ftxt, id_to_disp)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))
    return out_path


def export_translated_epub3(
    chunks: list[dict],
    out_path: Path,
    direction: str = "ar_to_en",
    book_title: str = "Translated Book",
    author: str = "",
    editor: str = "",
) -> Path:
    """تصدير EPUB3 Reflowable نظيف مع صفحة هوية مشروطة وروابط حواشٍ منبثقة حقيقية وحفظ الخط العريض."""
    is_ltr = (direction == "ar_to_en")
    lang = "en" if is_ltr else "ar"
    dir_attr = "ltr" if is_ltr else "rtl"
    align = "left" if is_ltr else "right"
    final_title = (book_title or "").strip() or ("Translated Book" if is_ltr else "كتاب مترجم")
    final_author = (author or "").strip()
    final_editor = (editor or "").strip()
    id_to_disp, ordered_fns = _fn_seq_maps(chunks)

    body_parts, toc_items, fn_parts = [], [], []
    linked_fn_ids: set[str] = set()
    embedded_images: list[tuple[str, str, Path, str]] = []
    h_idx = 0
    fig_idx = 0

    for c in chunks:
        kind = c.get("kind", "body")
        lvl = int(c.get("level", 0) or 0)
        raw_txt = (c.get("dst_text") or c.get("text") or "").strip()

        if kind == "figure":
            img_raw = c.get("image_path")
            cap = html.escape(_STRAY_BOLD_TAG_RE.sub("", raw_txt or (c.get("caption") or "").strip()))
            if img_raw and Path(img_raw).is_file():
                fig_idx += 1
                src_p = Path(img_raw)
                mtype = mimetypes.guess_type(src_p.name)[0] or "image/png"
                href = f"images/fig_{fig_idx:03d}{src_p.suffix.lower() or '.png'}"
                embedded_images.append((f"img_{fig_idx:03d}", href, src_p, mtype))
                body_parts.append(
                    f'<figure class="abs-figure">\n'
                    f'  <img src="{href}" alt="{cap or f"Figure {fig_idx}"}" />\n'
                    f'  <figcaption>{cap}</figcaption>\n'
                    f'</figure>'
                )
            elif cap:
                body_parts.append(f'<p class="fig-fallback">{cap}</p>')
            continue

        if not raw_txt or kind == "footnote":
            continue
        if kind == "heading" and lvl in (1, 2, 3):
            h_idx += 1
            hid = f"h_{h_idx}"
            clean_h = html.escape(_STRAY_BOLD_TAG_RE.sub("", re.sub(r"\[\[FN_[A-Za-z0-9_\-]+\]\]", "", raw_txt)).strip())
            body_parts.append(f'<h{lvl} id="{hid}">{clean_h}</h{lvl}>')
            toc_items.append((lvl, hid, clean_h))
        else:
            rich_html = _render_inline_xhtml(raw_txt, id_to_disp, linked_fn_ids)
            body_parts.append(f"<p>{rich_html}</p>")

    if ordered_fns:
        fn_title = "Footnotes" if is_ltr else "الهوامش"
        rlm = "" if is_ltr else "&#x200F;"
        back_aria = "Back to text" if is_ltr else "العودة إلى المتن"
        for fn_id, disp_num, clean_ft in ordered_fns:
            safe_fid = re.sub(r"[^A-Za-z0-9_\-]", "_", fn_id)
            ft_html = _render_inline_xhtml(clean_ft, {}, set())
            if fn_id in linked_fn_ids:
                prefix = f'<a class="fn-back" role="doc-backlink" href="#fnref_{safe_fid}" aria-label="{back_aria}">({html.escape(disp_num)})</a>'
            else:
                prefix = f'<strong>[{html.escape(disp_num)}]</strong>'
            fn_parts.append(
                f'<aside epub:type="footnote" role="doc-footnote" id="fn_{safe_fid}" dir="{dir_attr}">'
                f'<p>{rlm}{prefix} {ft_html}</p></aside>'
            )
        body_parts.append(f'<section epub:type="footnotes" role="doc-endnotes"><h2>{fn_title}</h2>\n' + "\n".join(fn_parts) + "\n</section>")

    css = f"""/* ArabicBookStudio v2.7.0 - Clean Reflowable EPUB3 Stylesheet (No Forced Colors) */
html, body {{
  direction: {dir_attr};
  text-align: {align};
  margin: 0;
  padding: 0.8em;
  line-height: 1.75;
  font-size: 1em;
}}

.identity-page {{
  text-align: center;
  margin-top: 18%;
  padding: 1.5em 1em;
}}
.identity-ornament {{ opacity: 0.7; margin: 1em 0; text-align: center; }}
.identity-title {{ font-size: 1.7em; font-weight: bold; text-align: center; margin: 0.5em 0; }}
.identity-author {{ font-size: 1.2em; font-weight: bold; text-align: center; margin: 0.6em 0 0.3em; }}
.identity-editor {{ font-size: 1.0em; text-align: center; margin: 0.3em 0; opacity: 0.9; }}

p {{
  margin: 0.6em 0;
  text-align: justify;
}}

h1, h2, h3 {{
  line-height: 1.35;
  margin-top: 1.2em;
  margin-bottom: 0.5em;
  break-after: avoid;
  page-break-after: avoid;
}}

a.noteref {{
  text-decoration: none;
  font-weight: bold;
  padding: 0 0.08em;
}}
a.noteref sup {{ font-size: 0.75em; }}
a.fn-back {{
  text-decoration: none;
  font-weight: bold;
  {"margin-right" if is_ltr else "margin-left"}: 0.3em;
}}

figure.abs-figure {{
  margin: 1.1em auto;
  padding: 0;
  text-align: center;
  break-inside: avoid;
  page-break-inside: avoid;
}}

figure.abs-figure img {{
  max-width: 100%;
  height: auto;
  display: block;
  margin: 0 auto;
}}

figure.abs-figure figcaption {{
  margin-top: 0.45em;
  font-size: 0.9em;
  opacity: 0.85;
  text-align: center;
}}

.sci-ltr {{
  direction: ltr;
  unicode-bidi: isolate;
  display: inline-block;
}}

table {{
  width: 100%;
  border-collapse: collapse;
  margin: 1em 0;
  font-size: 0.95em;
}}

tr {{
  break-inside: avoid;
  page-break-inside: avoid;
}}

th, td {{
  border: 1px solid currentColor;
  padding: 0.4em 0.6em;
}}

aside[epub\\:type="footnote"] {{
  font-size: 0.92em;
  border-top: 1px solid currentColor;
  opacity: 0.9;
  margin-top: 0.6em;
  padding-top: 0.4em;
  direction: {dir_attr};
  text-align: {align};
}}
"""

    id_parts = [
        '<div class="identity-page">',
        '  <p class="identity-ornament">❖ ──────── ❖</p>',
        f'  <h1 class="identity-title">{html.escape(final_title)}</h1>',
    ]
    if final_author:
        id_parts.append(f'  <p class="identity-author">{html.escape(final_author)}</p>')
    if final_editor:
        ed_lbl = f"Edited by {final_editor}" if is_ltr else f"تحقيق: {final_editor}"
        id_parts.append(f'  <p class="identity-editor">{html.escape(ed_lbl)}</p>')
    id_parts.append('  <p class="identity-ornament">❖ ──────── ❖</p>')
    id_parts.append('</div>')

    title_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}" dir="{dir_attr}">
<head>
  <meta charset="utf-8"/>
  <title>{html.escape(final_title)}</title>
  <link rel="stylesheet" type="text/css" href="style/book.css"/>
</head>
<body>
  {chr(10).join(id_parts)}
</body>
</html>"""

    chapter_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}" dir="{dir_attr}">
<head>
  <meta charset="utf-8"/>
  <title>{html.escape(final_title)}</title>
  <link rel="stylesheet" type="text/css" href="style/book.css"/>
</head>
<body>
  {chr(10).join(body_parts)}
</body>
</html>"""

    lbl_identity = "Title Page" if is_ltr else "صفحة الهوية"
    nav_lis = f'<li><a href="title_page.xhtml">{lbl_identity}</a></li>\n' + "\n".join(
        f'<li><a href="chapter_001.xhtml#{hid}">{t}</a></li>' for _, hid, t in toc_items
    )
    if not toc_items:
        nav_lis += f'\n<li><a href="chapter_001.xhtml">{html.escape(final_title)}</a></li>'

    nav_xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="{lang}" lang="{lang}" dir="{dir_attr}">
<head><meta charset="utf-8"/><title>TOC</title></head>
<body>
  <nav epub:type="toc" id="toc" role="doc-toc">
    <h1>{"Contents" if is_ltr else "الفهرس"}</h1>
    <ol>{nav_lis}</ol>
  </nav>
</body>
</html>"""

    img_manifest = "\n    ".join(
        f'<item id="{iid}" href="{href}" media-type="{mtype}"/>'
        for iid, href, _, mtype in embedded_images
    )
    modified_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    book_uid = f"urn:uuid:{uuid.uuid4()}"
    creator_xml = f"\n    <dc:creator>{html.escape(final_author)}</dc:creator>" if final_author else ""
    contributor_xml = (
        f'\n    <dc:contributor id="edt">{html.escape(final_editor)}</dc:contributor>'
        '\n    <meta refines="#edt" property="role" scheme="marc:relators">edt</meta>'
        if final_editor else ""
    )

    opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/opf" version="3.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">{book_uid}</dc:identifier>
    <dc:title>{html.escape(final_title)}</dc:title>{creator_xml}{contributor_xml}
    <dc:language>{lang}</dc:language>
    <meta property="dcterms:modified">{modified_iso}</meta>
  </metadata>
  <manifest>
    <item id="css" href="style/book.css" media-type="text/css"/>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="title_page" href="title_page.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch1" href="chapter_001.xhtml" media-type="application/xhtml+xml"/>
    {img_manifest}
  </manifest>
  <spine page-progression-direction="{dir_attr}">
    <itemref idref="title_page"/>
    <itemref idref="ch1"/>
  </spine>
</package>"""

    container = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("EPUB/style/book.css", css, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("EPUB/title_page.xhtml", title_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("EPUB/chapter_001.xhtml", chapter_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("EPUB/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("EPUB/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
        for _, href, src_p, _ in embedded_images:
            z.write(src_p, f"EPUB/{href}", compress_type=zipfile.ZIP_DEFLATED)
    return out_path
