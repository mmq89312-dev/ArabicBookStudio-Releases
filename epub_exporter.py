# -*- coding: utf-8 -*-
from __future__ import annotations
import html, re, uuid, zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _build_css(is_ltr: bool = False) -> str:
    direction = "ltr" if is_ltr else "rtl"
    align = "left" if is_ltr else "right"
    pad_side = "padding-left" if is_ltr else "padding-right"
    fn_margin = "margin-right" if is_ltr else "margin-left"
    return f"""@charset "utf-8";
html, body {{ direction: {direction}; writing-mode: horizontal-tb; text-align: {align}; font-size: 100%; line-height: 1.85; margin: 0; padding: 0 4%; unicode-bidi: embed; }}
body, p, div, li, blockquote, td, th, dd, dt, section, aside {{ direction: {direction}; text-align: {align}; }}
body.identity-page {{ padding: 1.8em 1.2em; text-align: center; }}
.id-frame {{ border: 2px solid #1b4332; outline: 1px solid #c9a227; outline-offset: 6px; border-radius: 8px; padding: 3em 1.5em; margin: 2em auto; max-width: 90%; text-align: center; }}
.id-ornament {{ font-size: 1.25em; letter-spacing: 6px; margin-bottom: 1.2em; text-align: center; }}
.id-title {{ font-size: 1.85em; font-weight: bold; line-height: 1.6; margin: 0.4em 0 0.9em 0; text-align: center; }}
.id-divider {{ width: 45%; height: 2px; background-color: #c9a227; margin: 1.1em auto; border: none; }}
.id-author {{ font-size: 1.3em; font-weight: bold; margin-top: 0.5em; text-align: center; }}
.id-editor {{ font-size: 1.05em; font-weight: normal; margin-top: 0.45em; text-align: center; opacity: 0.9; }}
h1, .book-h1, .toc-title, .endnotes-title {{ font-size: 1.45em; font-weight: bold; text-align: center; margin: 1.3em 0 0.8em 0; page-break-after: avoid; }}
h2, .book-h2 {{ font-size: 1.25em; font-weight: bold; text-align: {align}; margin: 1.1em 0 0.5em 0; page-break-after: avoid; }}
h3, .book-h3 {{ font-size: 1.15em; font-weight: bold; text-align: {align}; margin: 0.9em 0 0.4em 0; page-break-after: avoid; }}
.body-paragraph, .quran-block, .hadith-block {{ font-size: 1em; font-weight: normal; background: transparent; border: none; color: inherit; text-align: {align}; text-indent: 1.2em; margin: 0 0 0.65em 0; }}
.poetry-table {{ width: 92%; margin: 0.9em auto; border-collapse: collapse; page-break-inside: avoid; break-inside: avoid; font-size: 1em; }}
.poetry-table td {{ padding: 3px 8px; line-height: 1.9; font-weight: normal; font-size: 1em; vertical-align: top; }}
.sadr {{ width: 46%; text-align: left; }} .poet-sep {{ width: 8%; text-align: center; }} .ajuz {{ width: 46%; text-align: right; }}
a.noteref {{ text-decoration: none; font-weight: bold; font-size: 0.85em; color: inherit; }}
.popup-asides {{ display: none; }}
.endnote-item {{ margin: 0.55em 0; text-align: {align}; font-size: 0.95em; }}
a.fn-back {{ text-decoration: none; font-weight: bold; {fn_margin}: 5px; }}
.toc-list {{ list-style-type: none; {pad_side}: 0.4em; margin: 0; }}
.toc-list li {{ margin: 0.4em 0; text-align: {align}; }}
.toc-list a {{ text-decoration: none; color: inherit; }}
.toc-h1 {{ font-weight: bold; margin-top: 0.7em; }} .toc-h2 {{ {pad_side}: 1.2em; }} .toc-h3 {{ {pad_side}: 2.4em; font-size: 0.95em; }}
/* Global Publishing Enhancements (Apple Books / Kobo / Kindle / Dark Mode Safe) */
p {{ widows: 2; orphans: 2; }}
"""


CLEAN_CSS = _build_css(is_ltr=False)


def _norm_ws(text: str) -> str:
    return " ".join((text or "").split()).strip()


def _norm_ar(text: str) -> str:
    t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text or "")
    t = t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return _norm_ws(re.sub(r"[^\w\s]", "", t))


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


def _xhtml(title: str, body_html: str, body_class: str = "", is_ltr: bool = False) -> str:
    cls = f' class="{body_class}"' if body_class else ""
    dir_attr = "ltr" if is_ltr else "rtl"
    lang_attr = "en" if is_ltr else "ar"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" dir="{dir_attr}" lang="{lang_attr}" xml:lang="{lang_attr}">\n'
        f'<head><meta charset="utf-8"/><title>{html.escape(title)}</title><link rel="stylesheet" type="text/css" href="style/nav.css"/></head>\n'
        f'<body dir="{dir_attr}"{cls}>\n{body_html}\n</body>\n</html>\n'
    )


def analyze_and_clean_pages(
    pages_data: list[dict[str, Any]],
    book_title: str = "",
    author: str = "",
    editor: str = "",
) -> dict[str, Any]:
    detected_title = _norm_ws(book_title)
    detected_author = _norm_ws(author)
    detected_editor = _norm_ws(editor)
    for p in pages_data:
        meta = p.get("meta") or {}
        if not detected_title and _norm_ws(meta.get("book_title", "")):
            detected_title = _norm_ws(meta["book_title"])
        if not detected_author and _norm_ws(meta.get("author", "")):
            detected_author = _norm_ws(meta["author"])
        if not detected_editor:
            for ek in ("editor", "muhaqqiq", "investigator"):
                if _norm_ws(meta.get(ek, "")):
                    detected_editor = _norm_ws(meta[ek])
                    break
    norm_title = _norm_ar(detected_title)
    cleaned_blocks, footnotes, alerts = [], [], []
    fn_seq, seen_front, body_started = 0, set(), False

    for p in pages_data:
        ptype, pnum = (p.get("page_type") or "body").lower(), p.get("page_number", "")
        if ptype in ("blank", "cover"):
            continue
        if ptype == "toc" and ("...." in p.get("body", "") or "……" in p.get("body", "")):
            continue
        page_fn_map = {}
        for fn in (p.get("footnote_items") or []):
            ft = _norm_ws(fn.get("text", ""))
            ft = re.sub(r"^[\(\[]\s*[\)\]]\s*[-–—:.\s]*", "", ft).strip()
            if not ft:
                continue
            fn_seq += 1
            lnum = str(fn.get("num", fn_seq)).strip()
            page_fn_map[lnum] = fn_seq
            footnotes.append({"id": str(fn_seq), "num": lnum, "text": ft, "page": str(pnum)})
        blocks = p.get("blocks") or [{"type": "paragraph", "text": ln} for ln in p.get("body", "").splitlines() if _norm_ws(ln)]
        for b in blocks:
            btype, text = (b.get("type") or "paragraph").lower(), _norm_ws(b.get("text", ""))
            if not text or re.fullmatch(r"[\d٠-٩\-\s/]+", text):
                continue
            nt = _norm_ar(text)
            if body_started and norm_title and nt == norm_title:
                continue
            if ptype == "title_page" and not body_started:
                if (norm_title and nt == norm_title) or nt in seen_front:
                    continue
                seen_front.add(nt)
                if btype in ("h1", "h2", "h3") and len(text) < 100 and not any(k in text for k in ("إعداد", "تأليف", "دار ", "الطبعة")):
                    cleaned_blocks.append({"type": btype, "text": text, "page": pnum, "page_fn_map": {}})
                continue
            body_started = True
            if cleaned_blocks and _norm_ar(cleaned_blocks[-1]["text"]) == nt:
                continue
            cleaned_blocks.append({"type": btype, "text": text, "page": pnum, "page_fn_map": dict(page_fn_map)})
    return {
        "title": detected_title or "كتاب عربي",
        "author": detected_author,
        "editor": detected_editor,
        "blocks": cleaned_blocks,
        "footnotes": footnotes,
        "alerts": alerts,
    }


def build_epub3(
    pages_data: list[dict[str, Any]],
    output_path: str | Path,
    book_title: str = "",
    author: str = "",
    include_page_markers: bool = True,
    editor: str = "",
    lang: str = "auto",
) -> Path:
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clean_name = re.sub(r"\.(v4\d|repack|polish)\.epub$", ".epub", out_path.name, flags=re.IGNORECASE)
    if not clean_name.lower().endswith(".epub"):
        clean_name += ".epub"
    out_path = out_path.parent / clean_name

    data = analyze_and_clean_pages(pages_data, book_title=book_title, author=author, editor=editor)
    title, auth, edtr = data["title"], data["author"], data.get("editor", "")
    blocks, footnotes = data["blocks"], data["footnotes"]
    is_ltr = _detect_is_ltr(lang, blocks, title)
    dir_attr = "ltr" if is_ltr else "rtl"
    lang_code = "en" if is_ltr else "ar"
    css_str = _build_css(is_ltr=is_ltr)
    fn_lookup = {int(f["id"]): f for f in footnotes}
    fn_back_href: dict[str, str] = {}

    chapters, cur = [], {"title": title, "blocks": []}
    for b in blocks:
        if b["type"] == "h1" and cur["blocks"]:
            chapters.append(cur)
            cur = {"title": b["text"], "blocks": [b]}
        else:
            if b["type"] == "h1" and not cur["blocks"]:
                cur["title"] = b["text"]
            cur["blocks"].append(b)
    if cur["blocks"]:
        chapters.append(cur)
    if not chapters:
        chapters = [{"title": title, "blocks": [{"type": "paragraph", "text": title, "page": 1, "page_fn_map": {}}]}]

    toc_entries, chapter_files, hc = [], [], 0
    for idx, ch in enumerate(chapters, 1):
        fname = f"chapter_{idx:03d}.xhtml"
        parts, asides, last_p = [f'<div class="page-wrap" dir="{dir_attr}">'], [], None
        for b in ch["blocks"]:
            pnum = b.get("page")
            if include_page_markers and pnum and pnum != last_p:
                parts.append(f'<span epub:type="pagebreak" role="doc-pagebreak" id="page_{pnum}" title="{pnum}"/>')
                last_p = pnum
            h_id = None
            if b["type"] in ("h1", "h2", "h3"):
                hc += 1
                h_id = f"h_{idx}_{hc}"
                toc_entries.append({"level": b["type"], "title": b["text"], "href": f"{fname}#{h_id}", "id": h_id})
            esc = html.escape(b["text"])
            for lnum, gid in (b.get("page_fn_map") or {}).items():
                for pat in (f"({lnum})", f"[{lnum}]"):
                    if pat in esc:
                        esc = esc.replace(
                            pat,
                            f'<a epub:type="noteref" role="doc-noteref" class="noteref" id="fnref_{gid}" href="endnotes_all.xhtml#endnote_{gid}"><sup>({lnum})</sup></a>',
                            1,
                        )
                        fn_back_href[str(gid)] = f"{fname}#fnref_{gid}"
                        if gid in fn_lookup:
                            asides.append(
                                f'<aside epub:type="footnote" role="doc-footnote" id="popup_fn_{gid}">'
                                f'<p>({html.escape(fn_lookup[gid]["num"])}) {html.escape(fn_lookup[gid]["text"])}</p></aside>'
                            )
                        break
            bt = b["type"]
            if bt in ("h1", "h2", "h3"):
                parts.append(f'<{bt} id="{h_id}" class="book-{bt}">{esc}</{bt}>')
            elif bt == "poetry" or "***" in b["text"]:
                sp = [x.strip() for x in re.split(r"\*{2,}|\t|\s{4,}", b["text"], maxsplit=1)]
                if len(sp) == 2:
                    parts.append(f'<table class="poetry-table"><tr><td class="sadr">{html.escape(sp[0])}</td><td class="poet-sep"></td><td class="ajuz">{html.escape(sp[1])}</td></tr></table>')
                else:
                    parts.append(f'<p class="body-paragraph">{esc}</p>')
            else:
                parts.append(f'<p class="body-paragraph">{esc}</p>')
        if asides:
            parts.append('<div class="popup-asides">\n' + "\n".join(asides) + '\n</div>')
        parts.append("</div>")
        chapter_files.append((fname, f"chapter_{idx}", _xhtml(ch["title"], "\n".join(parts), is_ltr=is_ltr)))

    id_meta_parts = []
    if auth:
        id_meta_parts.append(f'<div class="id-author">{html.escape(auth)}</div>')
    if edtr:
        ed_txt = f"Edited by {edtr}" if is_ltr else f"تحقيق: {edtr}"
        id_meta_parts.append(f'<div class="id-editor">{html.escape(ed_txt)}</div>')
    id_meta_html = ('<hr class="id-divider"/>' + "".join(id_meta_parts)) if id_meta_parts else ""
    title_xhtml = _xhtml(
        title,
        f'<div class="id-frame"><div class="id-ornament">❖ ❖ ❖</div><h1 class="id-title">{html.escape(title)}</h1>{id_meta_html}</div>',
        "identity-page",
        is_ltr=is_ltr,
    )

    lbl_identity = "Title Page" if is_ltr else "صفحة الهوية"
    lbl_toc = "Table of Contents" if is_ltr else "فهرس الموضوعات"
    lbl_endnotes = "Footnotes" if is_ltr else "الهوامش والحواشي"
    lbl_nav = "Navigation" if is_ltr else "التنقل"

    toc_lis = [f'<li class="toc-{e["level"]}"><a href="{e["href"]}">{html.escape(e["title"])}</a></li>' for e in toc_entries]
    if footnotes:
        toc_lis.append(f'<li class="toc-h1"><a href="endnotes_all.xhtml">{lbl_endnotes}</a></li>')
    toc_xhtml = _xhtml(
        lbl_toc,
        f'<section class="toc-page" dir="{dir_attr}"><h1 class="toc-title">{lbl_toc}</h1><ul class="toc-list">' + "".join(toc_lis) + '</ul></section>',
        is_ltr=is_ltr,
    )

    endnotes_xhtml = None
    if footnotes:
        rows = []
        for f in footnotes:
            back_href = fn_back_href.get(str(f["id"]), f'chapter_001.xhtml#fnref_{f["id"]}')
            rows.append(
                f'<aside class="endnote-item" id="endnote_{f["id"]}" epub:type="footnote" role="doc-footnote">'
                f'<a class="fn-back" role="doc-backlink" href="{back_href}">[{html.escape(f["num"])}]</a> '
                f'<span>{html.escape(f["text"])}</span></aside>'
            )
        endnotes_xhtml = _xhtml(
            lbl_endnotes,
            f'<section class="endnotes-page" dir="{dir_attr}"><h1 class="endnotes-title">{lbl_endnotes}</h1>' + "".join(rows) + '</section>',
            is_ltr=is_ltr,
        )

    nav_lis = (
        [f'<li><a href="title_page.xhtml">{lbl_identity}</a></li>']
        + [f'<li><a href="{e["href"]}">{html.escape(e["title"])}</a></li>' for e in toc_entries]
        + [f'<li><a href="toc_page.xhtml">{lbl_toc}</a></li>']
    )
    if endnotes_xhtml:
        nav_lis.append(f'<li><a href="endnotes_all.xhtml">{lbl_endnotes}</a></li>')
    nav_xhtml = _xhtml(lbl_nav, f'<nav epub:type="toc" id="toc" role="doc-toc"><h2>{lbl_toc}</h2><ol>{"".join(nav_lis)}</ol></nav>', is_ltr=is_ltr)

    uid = f"arabic-book-{uuid.uuid4().hex[:16]}"
    ncx_pts = [f'<navPoint id="np_title" playOrder="1"><navLabel><text>{lbl_identity}</text></navLabel><content src="title_page.xhtml"/></navPoint>']
    for i, e in enumerate(toc_entries, 2):
        ncx_pts.append(f'<navPoint id="np_{e["id"]}" playOrder="{i}"><navLabel><text>{html.escape(e["title"])}</text></navLabel><content src="{e["href"]}"/></navPoint>')
    ncx_pts.append(f'<navPoint id="np_toc" playOrder="{len(ncx_pts)+1}"><navLabel><text>{lbl_toc}</text></navLabel><content src="toc_page.xhtml"/></navPoint>')
    if endnotes_xhtml:
        ncx_pts.append(f'<navPoint id="np_fn" playOrder="{len(ncx_pts)+1}"><navLabel><text>{lbl_endnotes}</text></navLabel><content src="endnotes_all.xhtml"/></navPoint>')
    toc_ncx = f'<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/><meta name="dtb:depth" content="2"/></head><docTitle><text>{html.escape(title)}</text></docTitle><navMap>{"".join(ncx_pts)}</navMap></ncx>'

    mod = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    man = ['<item id="style_nav" href="style/nav.css" media-type="text/css"/>', '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>', '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>', '<item id="title_page" href="title_page.xhtml" media-type="application/xhtml+xml"/>']
    spn = ['<itemref idref="title_page"/>']
    for fn, cid, _ in chapter_files:
        man.append(f'<item id="{cid}" href="{fn}" media-type="application/xhtml+xml"/>')
        spn.append(f'<itemref idref="{cid}"/>')
    man.append('<item id="toc_page" href="toc_page.xhtml" media-type="application/xhtml+xml"/>')
    spn.append('<itemref idref="toc_page"/>')
    if endnotes_xhtml:
        man.append('<item id="endnotes_all" href="endnotes_all.xhtml" media-type="application/xhtml+xml"/>')
        spn.append('<itemref idref="endnotes_all"/>')

    creator_xml = f'<dc:creator>{html.escape(auth)}</dc:creator>' if auth else ""
    contributor_xml = (
        f'<dc:contributor id="edt">{html.escape(edtr)}</dc:contributor>'
        f'<meta refines="#edt" property="role" scheme="marc:relators">edt</meta>'
        if edtr else ""
    )

    opf = (
        f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/opf" unique-identifier="bookid" version="3.0" prefix="rendition: http://www.idpf.org/vocab/rendition/#">'
        f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="bookid">{uid}</dc:identifier><dc:title>{html.escape(title)}</dc:title>{creator_xml}{contributor_xml}<dc:language>{lang_code}</dc:language><meta property="dcterms:modified">{mod}</meta><meta property="rendition:layout">reflowable</meta></metadata>'
        f'<manifest>{"".join(man)}</manifest><spine toc="ncx" page-progression-direction="{dir_attr}">{"".join(spn)}</spine></package>'
    )
    cont = '<?xml version="1.0" encoding="utf-8"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="EPUB/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>'

    tmp = out_path.with_suffix(".v50tmp.epub")
    with zipfile.ZipFile(tmp, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", cont.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/content.opf", opf.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/style/nav.css", css_str.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/title_page.xhtml", title_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        for fn, _, xh in chapter_files:
            zf.writestr(f"EPUB/{fn}", xh.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/toc_page.xhtml", toc_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        if endnotes_xhtml:
            zf.writestr("EPUB/endnotes_all.xhtml", endnotes_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/nav.xhtml", nav_xhtml.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("EPUB/toc.ncx", toc_ncx.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
    if out_path.exists():
        out_path.unlink()
    tmp.replace(out_path)
    return out_path
