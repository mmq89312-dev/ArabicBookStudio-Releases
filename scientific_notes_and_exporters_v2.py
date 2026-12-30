# -*- coding: utf-8 -*-
"""
ArabicBookStudio - Stage 3: Scientific Notes Preset & Stable Word/EPUB3 Exporters
Handles:
- Visual asset registration & LOW_DPI_ASSET detection (assets/fig_XX.png)
- Equation / Chemical / Unit isolation against RTL reversal
- Word (.docx) Inline images + Keep-with-Next captions
- EPUB3 Reflowable <figure>/<figcaption> + clean CSS (no forced Quran verse colors)
"""

from __future__ import annotations
import hashlib
import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from audit_and_reports_v2 import FigureRef, PageMapBuilder

BETA_UNLOCK_ALL = True

# ---------------------------------------------------------------------------
# 1. Scientific Symbols, Equations & Asset DPI Guard
# ---------------------------------------------------------------------------

# Matches inline LaTeX ($...$), chemical formulas (H2O, CO2, H2SO4), or SI units
SCI_FORMULA_RE = re.compile(
    r"(\$[^$]+\$|\\\[[^\]]+\\\]|\b[A-Z][a-z]?\d+(?:[A-Z][a-z]?\d*)*\b|\b\d+(?:\.\d+)?\s?(?:m/s²|m/s\^2|km/h|mol/L|kg/m³|°C|Hz|kHz|MHz|GHz|Ω)\b)"
)


@dataclass
class ScientificAsset:
    fig_id: str
    page_number: int
    file_path: Path
    caption: str = ""
    bbox: Optional[List[float]] = None
    width_px: int = 0
    height_px: int = 0
    low_dpi: bool = False


class ScientificNotesProcessor:
    """
    Preset 'مذكرة علمية' inside Digitization:
    - Isolates formulas/units with [[EQ_...]] so RTL does not reverse them
    - Registers extracted figures in assets/fig_XX.png & page_map.json
    - Flags LOW_DPI_ASSET instead of letting AI hallucinate blurry diagram labels
    """

    def __init__(self, work_dir: Path, min_width_px: int = 400, min_height_px: int = 250):
        self.work_dir = work_dir
        self.assets_dir = work_dir / "assets"
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.min_width_px = min_width_px
        self.min_height_px = min_height_px

    def isolate_scientific_tokens(self, text: str) -> Tuple[str, Dict[str, str]]:
        """Replaces equations/formulas/units with [[EQ_n]] tags to protect against RTL flip."""
        vault: Dict[str, str] = {}
        idx = 0

        def _repl(match: re.Match) -> str:
            nonlocal idx
            token = f"[[EQ_{idx}]]"
            vault[token] = match.group(0)
            idx += 1
            return token

        protected = SCI_FORMULA_RE.sub(_repl, text)
        return protected, vault

    def restore_scientific_tokens(self, text: str, vault: Dict[str, str], for_html: bool = False) -> str:
        """Restores isolated tokens wrapped in LTR bidi isolation for HTML/EPUB3."""
        out = text
        for token, raw in vault.items():
            if for_html:
                replacement = f'<span class="sci-ltr" dir="ltr">{html.escape(raw)}</span>'
            else:
                # LRI ... PDI Unicode isolates keep formulas LTR inside RTL Word paragraphs
                replacement = f"\u2066{raw}\u2069"
            out = out.replace(token, replacement)
        return out

    def inspect_and_register_figure(
        self,
        page_map: PageMapBuilder,
        page_number: int,
        fig_index: int,
        image_path: Path,
        caption: str = "",
        bbox: Optional[List[float]] = None,
    ) -> ScientificAsset:
        """
        Checks image pixel dimensions (via Pillow if installed) and flags LOW_DPI_ASSET
        when below threshold so the teacher can swap in a crisp original image.
        """
        width, height = 0, 0
        low_dpi = False
        try:
            from PIL import Image  # optional dependency
            with Image.open(image_path) as img:
                width, height = img.size
                if width < self.min_width_px or height < self.min_height_px:
                    low_dpi = True
        except Exception:
            # If Pillow is unavailable or unreadable, flag conservatively if file is tiny (< 12 KB)
            if image_path.exists() and image_path.stat().st_size < 12_000:
                low_dpi = True

        fig_id = f"FIG_{fig_index:02d}"
        rel_path = f"assets/{image_path.name}"
        final_caption = caption or f"شكل ({fig_index})"
        if low_dpi and "LOW_DPI_ASSET" not in final_caption:
            final_caption = f"{final_caption} [LOW_DPI_ASSET]"

        page_map.add_figure(
            page_number,
            FigureRef(
                fig_id=fig_id,
                image_path=rel_path,
                caption=final_caption,
                bbox=bbox,
                low_dpi=low_dpi,
            ),
        )
        return ScientificAsset(
            fig_id=fig_id,
            page_number=page_number,
            file_path=image_path,
            caption=final_caption,
            bbox=bbox,
            width_px=width,
            height_px=height,
            low_dpi=low_dpi,
        )

    def compute_assets_hash(self) -> str:
        """Computes a stable hash of all files in assets/ for VersionedCache."""
        h = hashlib.sha256()
        if not self.assets_dir.exists():
            return "none"
        for p in sorted(self.assets_dir.glob("*")):
            if p.is_file():
                h.update(p.name.encode("utf-8"))
                h.update(p.read_bytes())
        return h.hexdigest()[:12]


# ---------------------------------------------------------------------------
# 2. Word (.docx) Exporter — Inline Figures + Keep-with-Next Captions
# ---------------------------------------------------------------------------

class ScientificDocxExporter:
    """
    Exports clean Word documents with:
    - Inline images inside dedicated paragraphs (never floating)
    - Numbered caption immediately below with keep_with_next=True on the image paragraph
    - Strict RTL/LTR paragraph alignment
    """

    def build_docx(
        self,
        output_path: Path,
        blocks: List[dict],
        rtl: bool = True,
        max_image_width_inches: float = 4.6,
    ) -> Path:
        """
        `blocks` items:
          {"type": "heading", "text": "...", "level": 1}
          {"type": "paragraph", "text": "..."}
          {"type": "figure", "image_path": Path(...), "caption": "شكل (1): ..."}
        """
        try:
            from docx import Document
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn
            from docx.shared import Inches, Pt
        except ImportError as exc:
            raise RuntimeError("مكتبة python-docx غير مثبتة. ثبّتها عبر: pip install python-docx") from exc

        doc = Document()

        def _set_rtl(paragraph) -> None:
            if not rtl:
                return
            pPr = paragraph._p.get_or_add_pPr()
            bidi = OxmlElement("w:bidi")
            pPr.append(bidi)
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT

        for blk in blocks:
            btype = blk.get("type", "paragraph")

            if btype == "heading":
                p = doc.add_heading(blk.get("text", ""), level=int(blk.get("level", 1)))
                p.paragraph_format.keep_with_next = True
                _set_rtl(p)

            elif btype == "figure":
                img_path = Path(blk["image_path"])
                caption = blk.get("caption", "")

                # Dedicated paragraph for Inline image, glued to caption via keep_with_next
                p_img = doc.add_paragraph()
                p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p_img.paragraph_format.keep_with_next = True
                if img_path.exists():
                    run = p_img.add_run()
                    run.add_picture(str(img_path), width=Inches(max_image_width_inches))
                else:
                    p_img.add_run(f"[صورة مفقودة: {img_path.name}]")

                if caption:
                    p_cap = doc.add_paragraph(caption)
                    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for r in p_cap.runs:
                        r.font.size = Pt(11)
                        r.italic = True

            else:
                p = doc.add_paragraph(blk.get("text", ""))
                p.paragraph_format.line_spacing = 1.15
                _set_rtl(p)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output_path))
        return output_path


# ---------------------------------------------------------------------------
# 3. EPUB3 Reflowable CSS & Figure Markup (Thorium-Safe, Zero Forced Colors)
# ---------------------------------------------------------------------------

REFLOWABLE_EPUB3_CSS = """/* ArabicBookStudio - Clean Reflowable EPUB3 Stylesheet
 * - Zoom-safe (150% - 200% in Thorium Reader)
 * - Zero forced colors on Quranic verses or body text (respects reader Dark/Sepia themes)
 */

html, body {
  margin: 0;
  padding: 0;
  line-height: 1.75;
  font-size: 1em;
}

p {
  margin: 0.6em 0;
  text-align: justify;
}

h1, h2, h3 {
  line-height: 1.35;
  break-after: avoid;
  page-break-after: avoid;
  margin-top: 1.2em;
  margin-bottom: 0.5em;
}

/* Stable Figures & Diagrams */
figure.abs-figure {
  margin: 1.1em auto;
  padding: 0;
  text-align: center;
  break-inside: avoid;
  page-break-inside: avoid;
}

figure.abs-figure img {
  max-width: 100%;
  height: auto;
  display: block;
  margin: 0 auto;
}

figure.abs-figure figcaption {
  margin-top: 0.45em;
  font-size: 0.9em;
  opacity: 0.85;
  text-align: center;
}

/* Scientific LTR isolation inside RTL Arabic text */
.sci-ltr {
  direction: ltr;
  unicode-bidi: isolate;
  display: inline-block;
}

/* Tables protected from ugly row splits */
table {
  width: 100%;
  border-collapse: collapse;
  margin: 1em 0;
  font-size: 0.95em;
}

tr {
  break-inside: avoid;
  page-break-inside: avoid;
}

th, td {
  border: 1px solid currentColor;
  padding: 0.4em 0.6em;
}

/* Pop-up Footnotes (EPUB3 epub:type="footnote") */
aside.footnote {
  font-size: 0.9em;
  margin-top: 0.8em;
}
"""


class ReflowableEpub3Helper:
    """Generates Thorium-safe EPUB3 CSS and <figure> XHTML fragments."""

    @staticmethod
    def write_stylesheet(css_path: Path) -> Path:
        css_path.parent.mkdir(parents=True, exist_ok=True)
        css_path.write_text(REFLOWABLE_EPUB3_CSS, encoding="utf-8")
        return css_path

    @staticmethod
    def render_figure_xhtml(image_rel_href: str, caption: str, alt_text: str = "") -> str:
        safe_href = html.escape(image_rel_href)
        safe_alt = html.escape(alt_text or caption)
        safe_cap = html.escape(caption)
        return (
            f'<figure class="abs-figure">\n'
            f'  <img src="{safe_href}" alt="{safe_alt}" />\n'
            f'  <figcaption>{safe_cap}</figcaption>\n'
            f'</figure>'
        )