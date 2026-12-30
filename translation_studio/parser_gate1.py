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
            # Avoid generic OS username placeholders if obviously invalid
            cand = c_el.text.strip()
            if len(cand) >= 2 and cand.lower() not in ("user", "admin", "owner", "microsoft"):
                meta["author"] = cand
    except Exception:
        pass
    return meta


def _scan_front_lines_for_meta(texts: list[str], meta: dict) -> None:
    """Conservatively extracts explicit Author / Editor lines from front matter only. Never fabricates."""
    for raw in texts[:6]:
        ln = re.sub(r"\s+", " ", raw or "").strip()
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


def parse_docx_structure(docx_path: Path) -> dict:
    """قراءة Word المنسّق مع فك خطوط الرموز الإسلامية وفصل العناوين (H1/H2/H3) والمتن والهوامش والبيانات التعريفية."""
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    chunks, footnotes, headings_count = [], [], {1: 0, 2: 0, 3: 0}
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

            # 1) قراءة الهوامش إن وجدت
            if "word/footnotes.xml" in z.namelist():
                froot = ET.fromstring(z.read("word/footnotes.xml"))
                for fn in froot.findall(f".//{W}footnote"):
                    fn_id = fn.attrib.get(f"{W}id", "")
                    if fn_id in ("-1", "0"):
                        continue
                    txt = "".join(t.text or "" for t in fn.findall(f".//{W}t")).strip()
                    txt = _EMPTY_FN_PREFIX_RE.sub("", txt).strip()
                    txt = predecode_arabic_honorifics(txt)
                    if txt:
                        footnotes.append({"id": fn_id, "text": txt})
                        chunks.append({"chunk_id": f"FN_{fn_id}", "kind": "footnote", "level": 0, "text": txt})

            # 2) قراءة المتن والعناوين
            doc_root = ET.fromstring(z.read("word/document.xml"))
            p_idx = 0
            front_samples: list[str] = []
            for p in doc_root.findall(f".//{W}body/{W}p"):
                style_el = p.find(f"{W}pPr/{W}pStyle")
                style_val = style_el.attrib.get(f"{W}val", "") if style_el is not None else ""
                lvl = _heading_level_from_style(style_val)
                txt = "".join(t.text or "" for t in p.findall(f".//{W}t")).strip()
                txt = predecode_arabic_honorifics(txt)
                if not txt:
                    continue
                if len(front_samples) < 6:
                    front_samples.append(txt)
                p_idx += 1
                if lvl in (1, 2, 3):
                    headings_count[lvl] += 1
                    chunks.append({"chunk_id": f"H{lvl}_{p_idx}", "kind": "heading", "level": lvl, "text": txt})
                else:
                    chunks.append({"chunk_id": f"P_{p_idx}", "kind": "body", "level": 0, "text": txt})

            _scan_front_lines_for_meta(front_samples, metadata)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except Exception:
                pass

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
        # Editor/Muhaqqiq only when explicitly present as dc:contributor
        for contrib in root.findall(f".//{dc}contributor"):
            val = (contrib.text or "").strip()
            if val and val not in ("غير محدد", "Unknown"):
                meta["editor"] = val
                break
    except Exception:
        pass
    return meta


def parse_epub_structure(epub_path: Path) -> dict:
    """قراءة EPUB المنسّق مع فصل العناوين (h1/h2/h3) والمتن والحواشي والبيانات التعريفية."""
    chunks, headings_count, fn_count = [], {1: 0, 2: 0, 3: 0}, 0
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
                inner = re.sub(r"<[^>]+>", " ", m.group(3))
                inner = re.sub(r"\s+", " ", inner).strip()
                inner = predecode_arabic_honorifics(inner)
                if not inner:
                    continue
                idx += 1
                if tag in ("h1", "h2", "h3"):
                    lvl = int(tag[1])
                    headings_count[lvl] += 1
                    chunks.append({"chunk_id": f"H{lvl}_{idx}", "kind": "heading", "level": lvl, "text": inner})
                elif tag == "aside" or "footnote" in attrs.lower():
                    fn_count += 1
                    inner = _EMPTY_FN_PREFIX_RE.sub("", inner).strip()
                    if inner:
                        chunks.append({"chunk_id": f"FN_{fn_count}", "kind": "footnote", "level": 0, "text": inner})
                else:
                    chunks.append({"chunk_id": f"P_{idx}", "kind": "body", "level": 0, "text": inner})

    if not metadata.get("title"):
        metadata["title"] = Path(epub_path).stem

    total_words = sum(len(c["text"].split()) for c in chunks)
    has_headings = sum(headings_count.values()) > 0
    return {
        "source_type": "epub",
        "file_name": Path(epub_path).name,
        "chunks": chunks,
        "headings_count": headings_count,
        "footnotes_count": fn_count,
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
