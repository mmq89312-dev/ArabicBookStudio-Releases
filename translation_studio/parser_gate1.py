# -*- coding: utf-8 -*-
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

_PARENT_DIR = str(Path(__file__).resolve().parent.parent)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)

try:
    from symbol_font_decoder import sanitize_docx_runs_in_place, predecode_arabic_honorifics
except Exception:
    sanitize_docx_runs_in_place = None
    predecode_arabic_honorifics = lambda s: s

SUPPORTED_EXTENSIONS = (".docx", ".epub")

_AUTHOR_LINE_RE = re.compile(r"^(?:تأليف|المؤلف|بقلم|كتبه|Author|By)\s*[:\-–—]\s*(.+)$", re.I)
_EDITOR_LINE_RE = re.compile(
    r"^(?:تحقيق(?:\s+وتعليق|\s+وتخريج|\s+ودراسة|\s+وتحشية)?|حقّقه|حققه|المحقق|المحقّق|Edited\s+by|Editor)\s*[:\-–—]?\s*(.+)$",
    re.I,
)
_EMPTY_FN_PREFIX_RE = re.compile(r"^[\(\[]\s*[\)\]]\s*[-–—:.\s]*")


def _heading_level_from_style(style_name: str) -> int:
    s = (style_name or "").strip().lower()
    if not s:
        return 0
    m = re.search(r"heading\s*([1-6])|عنوان\s*([1-6])", s)
    if m:
        return int(m.group(1) or m.group(2))
    return 0


def _extract_docx_core_metadata(z: zipfile.ZipFile) -> dict:
    meta = {"title": "", "author": "", "editor": ""}
    if "docProps/core.xml" not in z.namelist():
        return meta
    try:
        root = ET.fromstring(z.read("docProps/core.xml"))
        dc = "{http://purl.org/dc/elements/1.1/}"
        t_el = root.find(f".//{dc}title")
        c_el = root.find(f".//{dc}creator")
        if t_el is not None and (t_el.text or "").strip():
            meta["title"] = t_el.text.strip()
        if c_el is not None and (c_el.text or "").strip():
            cand = c_el.text.strip()
            if len(cand) >= 2 and cand.lower() not in ("user", "admin", "owner", "microsoft"):
                meta["author"] = cand
    except Exception:
        pass
    return meta


def _scan_front_lines_for_meta(texts: list[str], meta: dict) -> None:
    """Conservatively extracts explicit Author / Editor lines from front matter only. Never fabricates."""
    for raw in texts[:6]:
        ln = re.sub(r"</?b>|\[\[FN_[A-Za-z0-9_\-]+\]\]", "", raw or "")
        ln = re.sub(r"\s+", " ", ln).strip()
        if not ln or len(ln) > 140:
            continue
        if not meta.get("author"):
            ma = _AUTHOR_LINE_RE.match(ln)
            if ma and ma.group(1).strip():
                meta["author"] = ma.group(1).strip()
                continue
        if not meta.get("editor"):
            me = _EDITOR_LINE_RE.match(ln)
            if me and me.group(1).strip():
                meta["editor"] = me.group(1).strip()


def _is_run_bold(r_el: ET.Element, W: str) -> bool:
    rPr = r_el.find(f"{W}rPr")
    if rPr is None:
        return False
    for tag in ("b", "bCs"):
        el = rPr.find(f"{W}{tag}")
        if el is not None:
            val = str(el.attrib.get(f"{W}val", "1")).strip().lower()
            if val not in ("0", "false", "off", "none"):
                return True
    return False


def _extract_paragraph_rich(p_el: ET.Element, W: str, is_heading: bool) -> tuple[str, str, list[str]]:
    """
    Extracts paragraph text preserving:
    - Inline footnote references as [[FN_<id>]]
    - Bold spans as <b>...</b> (for non-heading paragraphs, merged cleanly across adjacent bold runs)
    Returns: (rich_text, plain_text, referenced_fn_ids)
    """
    tokens: list[tuple[str, str]] = []  # ("text"|"bold"|"fn", value)
    fn_ids: list[str] = []

    def _walk_run(r_el: ET.Element) -> None:
        bold = (not is_heading) and _is_run_bold(r_el, W)
        for child in r_el:
            tag = child.tag
            if tag == f"{W}t" and child.text:
                tokens.append(("bold" if bold else "text", child.text))
            elif tag == f"{W}tab":
                tokens.append(("text", " "))
            elif tag == f"{W}footnoteReference":
                fid = str(child.attrib.get(f"{W}id", "")).strip()
                if fid and fid not in ("-1", "0"):
                    fn_ids.append(fid)
                    tokens.append(("fn", f"[[FN_{fid}]]"))
            elif tag == f"{W}endnoteReference":
                eid = str(child.attrib.get(f"{W}id", "")).strip()
                if eid and eid not in ("-1", "0"):
                    fn_ids.append(f"E{eid}")
                    tokens.append(("fn", f"[[FN_E{eid}]]"))

    for child in p_el:
        if child.tag == f"{W}r":
            _walk_run(child)
        elif child.tag == f"{W}hyperlink":
            for sub_r in child.findall(f"{W}r"):
                _walk_run(sub_r)

    # Merge adjacent tokens of the same type so bold doesn't fragment into <b>a</b><b>b</b>
    merged: list[tuple[str, str]] = []
    for kind, val in tokens:
        if merged and merged[-1][0] == kind and kind in ("text", "bold"):
            merged[-1] = (kind, merged[-1][1] + val)
        else:
            merged.append((kind, val))

    # Avoid wrapping the entire paragraph in <b>...</b> (only preserve selective inline bold emphasis)
    text_kinds = {k for k, v in merged if k in ("text", "bold") and v.strip()}
    all_bold = text_kinds == {"bold"}

    rich_parts: list[str] = []
    plain_parts: list[str] = []
    for kind, val in merged:
        if kind == "fn":
            rich_parts.append(val)
        elif kind == "bold" and not all_bold and val.strip():
            # Keep leading/trailing whitespace outside <b>...</b>
            lead = val[: len(val) - len(val.lstrip())]
            trail = val[len(val.rstrip()) :]
            core = val.strip()
            rich_parts.append(f"{lead}<b>{core}</b>{trail}")
            plain_parts.append(val)
        else:
            rich_parts.append(val)
            plain_parts.append(val)

    rich_text = re.sub(r"[ \t]{2,}", " ", "".join(rich_parts)).strip()
    plain_text = re.sub(r"[ \t]{2,}", " ", "".join(plain_parts)).strip()
    rich_text = predecode_arabic_honorifics(rich_text)
    plain_text = predecode_arabic_honorifics(plain_text)
    return rich_text, plain_text, fn_ids


def parse_docx_structure(docx_path: Path) -> dict:
    """قراءة Word المنسّق مع فك خطوط الرموز الإسلامية وحفظ إحالات الهوامش [[FN_id]] والخط العريض وربط سياق الهوامش."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    body_chunks: list[dict] = []
    fn_chunks: list[dict] = []
    footnotes: list[dict] = []
    headings_count = {1: 0, 2: 0, 3: 0}
    fn_contexts: dict[str, str] = {}
    sym_replaced = 0

    tmp_path: Path | None = None
    read_path = Path(docx_path)
    if callable(sanitize_docx_runs_in_place):
        try:
            fd, tmp_str = tempfile.mkstemp(suffix=".docx", prefix="abs_tr_sym_")
            os.close(fd)
            shutil.copy2(read_path, tmp_str)
            stats = sanitize_docx_runs_in_place(tmp_str) or {}
            sym_replaced = int(stats.get("replaced", 0) or 0)
            tmp_path = Path(tmp_str)
            read_path = tmp_path
        except Exception:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
                tmp_path = None
            read_path = Path(docx_path)

    metadata = {"title": "", "author": "", "editor": ""}
    try:
        with zipfile.ZipFile(read_path, "r") as z:
            metadata = _extract_docx_core_metadata(z)

            # 1) قراءة المتن والعناوين أولاً لتوثيق مواضع الإحالات [[FN_id]] وسياق كل هامش
            doc_root = ET.fromstring(z.read("word/document.xml"))
            p_idx = 0
            front_samples: list[str] = []
            for p in doc_root.findall(f".//{W}body/{W}p"):
                style_el = p.find(f"{W}pPr/{W}pStyle")
                style_val = style_el.attrib.get(f"{W}val", "") if style_el is not None else ""
                lvl = _heading_level_from_style(style_val)
                rich_txt, plain_txt, ref_ids = _extract_paragraph_rich(p, W, is_heading=(lvl in (1, 2, 3)))
                if not rich_txt:
                    continue
                if len(front_samples) < 6:
                    front_samples.append(plain_txt)
                for rid in ref_ids:
                    if rid not in fn_contexts:
                        fn_contexts[rid] = plain_txt[:260]
                p_idx += 1
                if lvl in (1, 2, 3):
                    headings_count[lvl] += 1
                    body_chunks.append({"chunk_id": f"H{lvl}_{p_idx}", "kind": "heading", "level": lvl, "text": rich_txt})
                else:
                    body_chunks.append({"chunk_id": f"P_{p_idx}", "kind": "body", "level": 0, "text": rich_txt})

            _scan_front_lines_for_meta(front_samples, metadata)

            # 2) قراءة الهوامش وربط كل هامش بسياق جملته في المتن
            if "word/footnotes.xml" in z.namelist():
                froot = ET.fromstring(z.read("word/footnotes.xml"))
                for fn in froot.findall(f".//{W}footnote"):
                    fn_id = str(fn.attrib.get(f"{W}id", "")).strip()
                    if fn_id in ("", "-1", "0"):
                        continue
                    txt = "".join(t.text or "" for t in fn.findall(f".//{W}t")).strip()
                    txt = _EMPTY_FN_PREFIX_RE.sub("", txt).strip()
                    txt = predecode_arabic_honorifics(txt)
                    if txt:
                        footnotes.append({"id": fn_id, "text": txt})
                        fn_chunks.append({
                            "chunk_id": f"FN_{fn_id}",
                            "fn_id": fn_id,
                            "kind": "footnote",
                            "level": 0,
                            "text": txt,
                            "context": fn_contexts.get(fn_id, ""),
                        })

            if "word/endnotes.xml" in z.namelist():
                eroot = ET.fromstring(z.read("word/endnotes.xml"))
                for en in eroot.findall(f".//{W}endnote"):
                    en_id = str(en.attrib.get(f"{W}id", "")).strip()
                    if en_id in ("", "-1", "0"):
                        continue
                    txt = "".join(t.text or "" for t in en.findall(f".//{W}t")).strip()
                    txt = _EMPTY_FN_PREFIX_RE.sub("", txt).strip()
                    txt = predecode_arabic_honorifics(txt)
                    if txt:
                        fid = f"E{en_id}"
                        footnotes.append({"id": fid, "text": txt})
                        fn_chunks.append({
                            "chunk_id": f"FN_{fid}",
                            "fn_id": fid,
                            "kind": "footnote",
                            "level": 0,
                            "text": txt,
                            "context": fn_contexts.get(fid, ""),
                        })
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass

    chunks = body_chunks + fn_chunks
    if not metadata.get("title"):
        metadata["title"] = Path(docx_path).stem

    total_words = sum(len(c["text"].split()) for c in chunks)
    has_headings = sum(headings_count.values()) > 0
    return {
        "source_type": "docx",
        "file_name": Path(docx_path).name,
        "chunks": chunks,
        "headings_count": headings_count,
        "footnotes_count": len(footnotes),
        "total_words": total_words,
        "symbol_decoded_count": sym_replaced,
        "metadata": metadata,
        "warning": "" if has_headings else "تنبيه: لم يُرصد أي نمط Heading 1/2/3 داخل ملف Word؛ يُفضّل تنسيق العناوين لضمان مطابقة الفهرس بعد الترجمة.",
    }


def _extract_epub_opf_metadata(z: zipfile.ZipFile) -> dict:
    meta = {"title": "", "author": "", "editor": ""}
    opf_name = next((n for n in z.namelist() if n.lower().endswith(".opf")), None)
    if not opf_name:
        return meta
    try:
        root = ET.fromstring(z.read(opf_name))
        dc = "{http://purl.org/dc/elements/1.1/}"
        t_el = root.find(f".//{dc}title")
        if t_el is not None and (t_el.text or "").strip():
            meta["title"] = t_el.text.strip()
        c_el = root.find(f".//{dc}creator")
        if c_el is not None and (c_el.text or "").strip():
            cand = c_el.text.strip()
            if cand not in ("غير محدد", "Unknown"):
                meta["author"] = cand
        for contrib in root.findall(f".//{dc}contributor"):
            val = (contrib.text or "").strip()
            if val and val not in ("غير محدد", "Unknown"):
                meta["editor"] = val
                break
    except Exception:
        pass
    return meta


_EPUB_NOTEREF_RE = re.compile(
    r'<a\b[^>]*?(?:epub:type=["\']noteref["\']|class=["\'][^"\']*noteref[^"\']*["\'])[^>]*href=["\'][^"\']*#([^"\']+)["\'][^>]*>.*?</a>',
    re.I | re.S,
)
_EPUB_STRONG_RE = re.compile(r"<(strong|b)\b[^>]*>(.*?)</\1>", re.I | re.S)


def parse_epub_structure(epub_path: Path) -> dict:
    """قراءة EPUB المنسّق مع حفظ إحالات الهوامش [[FN_id]] والخط العريض وربط سياق الهوامش."""
    body_chunks: list[dict] = []
    fn_chunks: list[dict] = []
    fn_contexts: dict[str, str] = {}
    headings_count = {1: 0, 2: 0, 3: 0}
    fn_count = 0
    idx = 0
    metadata = {"title": "", "author": "", "editor": ""}
    with zipfile.ZipFile(epub_path, "r") as z:
        metadata = _extract_epub_opf_metadata(z)
        for nm in sorted(z.namelist()):
            if not nm.lower().endswith((".xhtml", ".html", ".htm")):
                continue
            if nm.lower().endswith(("nav.xhtml", "toc_page.xhtml", "title_page.xhtml")):
                continue
            raw = z.read(nm).decode("utf-8", errors="replace")
            for m in re.finditer(r"<(h1|h2|h3|p|aside)\b([^>]*)>([\s\S]*?)</\1>", raw, re.I):
                tag = m.group(1).lower()
                attrs = m.group(2) or ""
                inner_html = m.group(3)
                if tag == "aside" or "footnote" in attrs.lower():
                    fn_count += 1
                    id_m = re.search(r'\bid=["\']([^"\']+)["\']', attrs, re.I)
                    raw_id = id_m.group(1) if id_m else str(fn_count)
                    clean_id = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_id)
                    inner = re.sub(r'<a\b[^>]*class=["\'][^"\']*fn-back[^"\']*["\'][^>]*>.*?</a>', " ", inner_html, flags=re.I | re.S)
                    inner = re.sub(r"<[^>]+>", " ", inner)
                    inner = re.sub(r"\s+", " ", inner).strip()
                    inner = _EMPTY_FN_PREFIX_RE.sub("", inner).strip()
                    inner = predecode_arabic_honorifics(inner)
                    if inner:
                        fn_chunks.append({
                            "chunk_id": f"FN_{clean_id}",
                            "fn_id": clean_id,
                            "kind": "footnote",
                            "level": 0,
                            "text": inner,
                            "context": fn_contexts.get(clean_id, ""),
                        })
                    continue

                ref_ids: list[str] = []
                def _sub_noteref(nm_m: re.Match) -> str:
                    tid = re.sub(r"[^A-Za-z0-9_\-]", "_", nm_m.group(1))
                    ref_ids.append(tid)
                    return f" [[FN_{tid}]] "

                work = _EPUB_NOTEREF_RE.sub(_sub_noteref, inner_html)
                if tag == "p":
                    work = _EPUB_STRONG_RE.sub(lambda bm: f"<b>{re.sub(r'<[^>]+>', ' ', bm.group(2)).strip()}</b>", work)
                # Strip all other tags except <b> / </b>
                work = re.sub(r"<(?!/?b\b)[^>]+>", " ", work)
                work = re.sub(r"\s+", " ", work).strip()
                work = predecode_arabic_honorifics(work)
                if not work:
                    continue
                plain = re.sub(r"</?b>|\[\[FN_[A-Za-z0-9_\-]+\]\]", "", work).strip()
                for rid in ref_ids:
                    if rid not in fn_contexts:
                        fn_contexts[rid] = plain[:260]
                idx += 1
                if tag in ("h1", "h2", "h3"):
                    lvl = int(tag[1])
                    headings_count[lvl] += 1
                    body_chunks.append({"chunk_id": f"H{lvl}_{idx}", "kind": "heading", "level": lvl, "text": work})
                else:
                    body_chunks.append({"chunk_id": f"P_{idx}", "kind": "body", "level": 0, "text": work})

    # Attach contexts discovered after asides if any
    for fc in fn_chunks:
        if not fc.get("context") and fc.get("fn_id") in fn_contexts:
            fc["context"] = fn_contexts[fc["fn_id"]]

    chunks = body_chunks + fn_chunks
    if not metadata.get("title"):
        metadata["title"] = Path(epub_path).stem

    total_words = sum(len(c["text"].split()) for c in chunks)
    has_headings = sum(headings_count.values()) > 0
    return {
        "source_type": "epub",
        "file_name": Path(epub_path).name,
        "chunks": chunks,
        "headings_count": headings_count,
        "footnotes_count": len(fn_chunks),
        "total_words": total_words,
        "symbol_decoded_count": 0,
        "metadata": metadata,
        "warning": "" if has_headings else "تنبيه: لم تُرصد وسوم <h1>/<h2>/<h3> في ملف EPUB؛ يُفضّل تنسيق العناوين لضمان مطابقة الفهرس بعد الترجمة.",
    }


def parse_input_book(file_path: str | Path) -> dict:
    p = Path(file_path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return parse_docx_structure(p)
    if ext == ".epub":
        return parse_epub_structure(p)
    raise ValueError("صيغة غير مدعومة حالياً. الميزة تقبل ملفات Word (.docx) و EPUB (.epub) المنسّقة فقط.")
