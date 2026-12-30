# -*- coding: utf-8 -*-
"""
ArabicBookStudio v2.7.0 — OCR Precision Layer (Package 2)
Provides:
1) Pre-OCR image enhancement (safe dark scanner border trim, adaptive autocontrast & gentle sharpening)
2) Double-page spread detector
3) High-DPI (330 DPI) Crop-and-Zoom footnote-zone renderer for visual escalation
4) Cross-page sliding context builder (prevents split paragraphs/poetry/false headings)
5) Deterministic zero-hallucination Arabic OCR integrity validator
"""
from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter, ImageOps, ImageStat

_FN_REF_RE = re.compile(r"\(([٠-٩0-9]{1,3})\)")
_EN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_CORRUPT_HIJRI_RE = re.compile(r"[٠-٩0-9]{2,4}\s*هـ?\s+هـ?")


def _trim_dark_scanner_borders(img: Image.Image, max_trim_ratio: float = 0.08, dark_thresh: float = 38.0) -> Image.Image:
    """Safely trims solid dark scanner shadows from page margins without ever cropping text."""
    w, h = img.size
    if w < 200 or h < 200:
        return img
    gray = img.convert("L")
    max_x = max(1, int(w * max_trim_ratio))
    max_y = max(1, int(h * max_trim_ratio))

    left, right, top, bottom = 0, w, 0, h

    while left < max_x:
        strip = gray.crop((left, int(h * 0.1), left + 2, int(h * 0.9)))
        if ImageStat.Stat(strip).mean[0] < dark_thresh:
            left += 2
        else:
            break

    while w - right < max_x:
        strip = gray.crop((right - 2, int(h * 0.1), right, int(h * 0.9)))
        if ImageStat.Stat(strip).mean[0] < dark_thresh:
            right -= 2
        else:
            break

    while top < max_y:
        strip = gray.crop((int(w * 0.1), top, int(w * 0.9), top + 2))
        if ImageStat.Stat(strip).mean[0] < dark_thresh:
            top += 2
        else:
            break

    while h - bottom < max_y:
        strip = gray.crop((int(w * 0.1), bottom - 2, int(w * 0.9), bottom))
        if ImageStat.Stat(strip).mean[0] < dark_thresh:
            bottom -= 2
        else:
            break

    if left > 0 or top > 0 or right < w or bottom < h:
        if (right - left) >= int(w * 0.8) and (bottom - top) >= int(h * 0.8):
            return img.crop((left, top, right, bottom))
    return img


def enhance_page_image_for_ocr(img: Image.Image) -> Image.Image:
    """
    Pre-OCR image cleanup:
    - Trims dark scanner edges safely
    - Enhances faded/low-contrast scans via gentle autocontrast + unsharp mask
    - Preserves crisp diacritics and small superscript footnote numerals
    """
    work = img.convert("RGB")
    work = _trim_dark_scanner_borders(work)
    gray = work.convert("L")
    std = ImageStat.Stat(gray).stddev[0]
    if std < 52.0:
        work = ImageOps.autocontrast(work, cutoff=1)
        work = work.filter(ImageFilter.UnsharpMask(radius=1.1, percent=115, threshold=3))
    else:
        work = work.filter(ImageFilter.UnsharpMask(radius=0.9, percent=65, threshold=4))
    return work


def detect_double_page_spread(img: Image.Image) -> bool:
    """Returns True when the scanned image is likely a two-page landscape book spread."""
    w, h = img.size
    return bool(h > 0 and (w / float(h)) > 1.28)


def render_footnote_crop_b64(doc: Any, page_index: int, dpi: int = 330, bottom_fraction: float = 0.44) -> str:
    """
    Renders a high-resolution (330 DPI) enhanced crop of the lower footnote zone of a PDF page
    for accurate visual escalation without guessing.
    """
    import pymupdf as fitz

    page = doc[page_index]
    rect = page.rect
    y_start = rect.y0 + rect.height * max(0.25, min(0.75, 1.0 - bottom_fraction))
    clip = fitz.Rect(rect.x0, y_start, rect.x1, rect.y1)
    pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=fitz.csRGB)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    img = enhance_page_image_for_ocr(img)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def build_prev_page_ocr_context(prev_page: dict | None, max_chars: int = 220) -> str:
    """Extracts the last 2 lines of the previous page body for cross-page OCR continuity."""
    if not isinstance(prev_page, dict):
        return ""
    blocks = prev_page.get("blocks") or []
    lines: list[str] = []
    for b in reversed(blocks):
        if not isinstance(b, dict):
            continue
        bt = str(b.get("type") or "").lower()
        if bt in ("footnote", "footnote_continuation", "page_number"):
            continue
        txt = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
        if txt:
            lines.append(txt)
        if len(lines) >= 2:
            break
    if not lines:
        return ""
    tail = " / ".join(reversed(lines))
    return tail[-max_chars:].strip()


def load_prev_page_context_from_cache(cache_dir: Path | None, page_number: int) -> str:
    """Reads previous page JSON from json_cache if already extracted."""
    if cache_dir is None or page_number <= 1:
        return ""
    prev_file = Path(cache_dir) / f"page_{page_number - 1:04d}.json"
    if not prev_file.is_file():
        return ""
    try:
        prev_data = json.loads(prev_file.read_text(encoding="utf-8"))
        return build_prev_page_ocr_context(prev_data)
    except Exception:
        return ""


def validate_ocr_page_integrity(page_dict: dict) -> list[str]:
    """
    Zero-Hallucination deterministic checks on an OCR'd Arabic page:
    - Balanced Quranic brackets ﴿ ﴾, guillemets « », and editorial brackets [ ]
    - Corrupt Hijri 'هـ ه' artifacts
    - Body vs Footnotes reference alignment
    """
    if not isinstance(page_dict, dict):
        return []
    if str(page_dict.get("page_type") or "").lower() in ("blank", "cover", "cataloging", "toc"):
        return []

    warnings: list[str] = []
    body_texts = [
        str(b.get("text") or "")
        for b in (page_dict.get("blocks") or [])
        if isinstance(b, dict) and str(b.get("type") or "").lower() != "footnote_continuation"
    ]
    fn_items = [f for f in (page_dict.get("footnote_items") or []) if isinstance(f, dict)]
    full_text = "\n".join(body_texts + [str(f.get("text") or "") for f in fn_items])

    for open_ch, close_ch, lbl in (("﴿", "﴾", "أقواس الآيات ﴿﴾"), ("«", "»", "علامات التنصيص «»"), ("[", "]", "المعقوفتان [...]")):
        c_open = full_text.count(open_ch)
        c_close = full_text.count(close_ch)
        if c_open != c_close:
            warnings.append(f"عدم توازن {lbl} (فتح: {c_open}، إغلاق: {c_close}).")

    if _CORRUPT_HIJRI_RE.search(full_text):
        warnings.append("رُصد التباس محتمل بين الرقم «٥» ورمز «هـ» (مثل: هـ ه).")

    body_refs = {
        re.sub(r"[^\d]", "", m.group(1).translate(_EN_DIGITS))
        for t in body_texts
        for m in _FN_REF_RE.finditer(t)
    }
    body_refs.discard("")
    fn_nums = {
        re.sub(r"[^\d]", "", str(f.get("num") or "").translate(_EN_DIGITS))
        for f in fn_items
        if not str(f.get("text") or "").strip().startswith("(*)")
    }
    fn_nums.discard("")
    missing_fns = sorted(body_refs - fn_nums, key=lambda x: int(x))
    orphan_fns = sorted(fn_nums - body_refs, key=lambda x: int(x))
    if missing_fns:
        warnings.append(f"إحالات في المتن بلا نص هامش: {', '.join(missing_fns)}")
    if orphan_fns:
        warnings.append(f"هوامش سفلية بلا إحالة في المتن: {', '.join(orphan_fns)}")

    if warnings:
        page_dict["_v27_integrity_warnings"] = warnings
    return warnings
