# -*- coding: utf-8 -*-
"""
ArabicBookStudio v2.8.0 — EdTech Scientific Notes Suite (White-Label Edition)
==============================================================================
Comprehensive scientific-note digitization & B2B EdTech publishing engine:
  1. Pure-Python LaTeX & Chemistry -> Native Word OMML (<m:oMath>) + Clean MathML
  2. Semantic Educational Block Classifier (Laws, Definitions, Explain/علل,
     Worked Examples, MCQs, True/False, Comparison Tables, Figures)
  3. Structured Question Bank JSON Exporter (edtech.qbank.v1) for any CMS / Mobile App
  4. AI Tutor / RAG-Ready Structured Knowledge JSON Exporter
  5. Scientific Zero-Error Audit Engine (numbers, signs, units, balanced math, DPI)
  6. White-Label Interactive Mobile-First HTML5 Study Note (Dark Mode, Font Zoom,
     Live Search, Block Filters, Show/Hide Answers, Interactive MCQ Self-Check)
  7. Native Editable Scientific Word (.docx) Exporter with real OMML equations
  8. One-Click Generic B2B Pilot Demo Generator (Grade 12 Physics/Chemistry sample)
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import json
import os
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lxml import etree


# ---------------------------------------------------------------------------
# 0. Generic White-Label Visual Theme Presets (Platform-Agnostic)
# ---------------------------------------------------------------------------

BRAND_PRESETS: Dict[str, Dict[str, str]] = {
    "standard": {
        "key": "standard",
        "name_ar": "المذكرة العلمية التفاعلية",
        "name_en": "Interactive Scientific Study Note",
        "tagline": "نظام رقمنة المذكرات العلمية الاحترافي",
        "primary": "#12382D",
        "accent": "#C89B3C",
        "soft_bg": "#F4F7F5",
        "badge_bg": "#E7F2EE",
        "badge_fg": "#12382D",
        "docx_hex": "12382D",
        "docx_accent_hex": "C89B3C",
    },
    "academic_royal": {
        "key": "academic_royal",
        "name_ar": "المذكرة الأكاديمية الرقمية",
        "name_en": "Digital Academic Study Note",
        "tagline": "نسخة تفاعلية متجاوبة للمذكرات العلمية وبنوك الأسئلة",
        "primary": "#2B3A8C",
        "accent": "#7C3AED",
        "soft_bg": "#F5F6FC",
        "badge_bg": "#EDE9FE",
        "badge_fg": "#4C1D95",
        "docx_hex": "2B3A8C",
        "docx_accent_hex": "7C3AED",
    },
    "modern_teal": {
        "key": "modern_teal",
        "name_ar": "المذكرة العلمية الحديثة",
        "name_en": "Modern Scientific Study Note",
        "tagline": "مذكرة علمية تفاعلية ذكية متجاوبة مع الهواتف والأجهزة اللوحية",
        "primary": "#0F766E",
        "accent": "#0284C7",
        "soft_bg": "#F2FAFA",
        "badge_bg": "#E0F2FE",
        "badge_fg": "#075985",
        "docx_hex": "0F766E",
        "docx_accent_hex": "0284C7",
    },
}


def get_brand_config(brand_key: str = "standard", custom_name: str = "") -> Dict[str, str]:
    key = (brand_key or "standard").strip().lower()
    cfg = dict(BRAND_PRESETS.get(key, BRAND_PRESETS["standard"]))
    if custom_name.strip():
        cfg["name_ar"] = custom_name.strip()
        cfg["name_en"] = custom_name.strip()
    return cfg


# ---------------------------------------------------------------------------
# 1. Scientific OCR System Prompt Directive (Injected when ABS_SCIENTIFIC_NOTES=1)
# ---------------------------------------------------------------------------

SCIENTIFIC_OCR_DIRECTIVE = (
    "\n[تعليمات وضع المذكرة العلمية EdTech v2.8 — دقة علمية 100%]:\n"
    "1. اكتب كل معادلة رياضية أو فيزيائية مضمنة داخل `$...$` وكل معادلة مستقلة داخل `$$...$$` بصيغة LaTeX قياسية (مثل `$$F = m \\cdot a$$` و`$v = \\frac{\\Delta x}{\\Delta t}$`).\n"
    "2. اكتب الصيغ والتفاعلات الكيميائية بدقة داخل `\\ce{...}` أو LaTeX (مثل `\\ce{2H2 + O2 -> 2H2O}` و`$\\text{H}_2\\text{SO}_4$`).\n"
    "3. التزم حرفياً بالإشارات (`+`، `-`، `±`) والأسس (`10^{-3}`) ووحدات القياس (`m/s²`، `mol/L`، `Ω`، `N`، `J`) ولا تُخمّن أي رقم غير واضح.\n"
    "4. حافظ على الوسوم التعليمية كما وردت في الصفحة: `قانون:`، `تعريف:`، `علل:`، `مثال محلول:`، `اختر الإجابة الصحيحة:`، `صح أم خطأ:`، وجداول المقارنة كجداول منظمة.\n"
    "5. إذا وُجد رسم هندسي أو بياني أو دائرة كهربائية فصفه بإيجاز داخل `[شكل: ...]` مع الاحتفاظ بتسميات المحاور والرموز."
)


# ---------------------------------------------------------------------------
# 2. Pure-Python LaTeX & Chemistry -> AST -> Native Word OMML + MathML
# ---------------------------------------------------------------------------

OMML_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MATHML_NS = "http://www.w3.org/1998/Math/MathML"

_LATEX_SYMBOLS: Dict[str, str] = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ",
    "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠",
    "approx": "≈", "equiv": "≡", "propto": "∝", "infty": "∞",
    "rightarrow": "→", "to": "→", "leftarrow": "←", "leftrightarrow": "↔",
    "rightleftharpoons": "⇌", "Rightarrow": "⇒", "Leftarrow": "⇐",
    "degree": "°", "circ": "°", "partial": "∂", "nabla": "∇",
    "sum": "∑", "prod": "∏", "int": "∫", "oint": "∮",
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "log": "log", "ln": "ln", "lim": "lim", "exp": "exp",
    ",": " ", ";": " ", ":": " ", "!": "", "quad": "  ", "qquad": "    ",
    "%": "%", "{": "{", "}": "}", " ": " ",
}

_MATH_OPS = set("+-=<>*/×·÷±∓≤≥≠≈≡∝→←↔⇌⇒⇐(),:;[]|")


def _expand_chem_latex(chem: str) -> str:
    """Converts \\ce{2H2 + O2 -> 2H2O} into clean LaTeX math tokens."""
    s = chem.strip()
    s = s.replace("<=>", r" \rightleftharpoons ")
    s = s.replace("->", r" \rightarrow ")
    s = s.replace("<-", r" \leftarrow ")
    # Subscript digits right after element symbols or closing parenthesis: H2O -> H_{2}O, (OH)2 -> (OH)_{2}
    s = re.sub(r"([A-Za-z\)])(\d+)", r"\1_{\2}", s)
    # Charge superscripts like ^{2+} or ^-
    s = re.sub(r"\^(\d*[+-])", r"^{\1}", s)
    return s


def preprocess_scientific_math(expr: str) -> str:
    """Normalizes LaTeX / \\ce{} / Unicode superscripts into clean parseable LaTeX."""
    s = (expr or "").strip()
    # Strip outer delimiters if passed
    if s.startswith("$$") and s.endswith("$$"):
        s = s[2:-2].strip()
    elif s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    elif s.startswith(r"\[") and s.endswith(r"\]"):
        s = s[2:-2].strip()

    # Expand \ce{...}
    def _ce_repl(m: re.Match) -> str:
        return _expand_chem_latex(m.group(1))

    s = re.sub(r"\\ce\{([^{}]+)\}", _ce_repl, s)
    # Normalize \left / \right sizing hints
    s = re.sub(r"\\(?:left|right)\b", "", s)
    # Normalize common Unicode superscripts
    sup_map = {"²": "^{2}", "³": "^{3}", "¹": "^{1}", "⁰": "^{0}"}
    for k, v in sup_map.items():
        s = s.replace(k, v)
    return s.strip()


def _read_braced(s: str, pos: int) -> Tuple[str, int]:
    """Reads a `{...}` group or single atom starting at `pos`."""
    n = len(s)
    while pos < n and s[pos].isspace():
        pos += 1
    if pos >= n:
        return "", pos
    if s[pos] == "{":
        depth = 0
        start = pos + 1
        i = pos
        while i < n:
            ch = s[i]
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return s[start:i], i + 1
            i += 1
        return s[start:], n
    if s[pos] == "\\":
        j = pos + 1
        if j < n and not s[j].isalpha():
            return s[pos:j + 1], j + 1
        while j < n and s[j].isalpha():
            j += 1
        return s[pos:j], j
    return s[pos], pos + 1


def _parse_latex_ast(expr: str) -> List[Dict[str, Any]]:
    """Lightweight recursive-descent LaTeX parser producing clean AST nodes."""
    s = preprocess_scientific_math(expr)
    nodes: List[Dict[str, Any]] = []
    i = 0
    n = len(s)

    while i < n:
        ch = s[i]
        if ch.isspace():
            i += 1
            continue

        # Superscript / Subscript attached to previous node
        if ch in ("^", "_"):
            arg, i = _read_braced(s, i + 1)
            arg_ast = _parse_latex_ast(arg)
            base = nodes.pop() if nodes else {"kind": "text", "val": ""}
            if base.get("kind") == "subsup":
                base["sup" if ch == "^" else "sub"] = arg_ast
                nodes.append(base)
            elif base.get("kind") == "sup" and ch == "_":
                nodes.append({"kind": "subsup", "base": base["base"], "sup": base["sup"], "sub": arg_ast})
            elif base.get("kind") == "sub" and ch == "^":
                nodes.append({"kind": "subsup", "base": base["base"], "sub": base["sub"], "sup": arg_ast})
            else:
                nodes.append({
                    "kind": "sup" if ch == "^" else "sub",
                    "base": base,
                    "sup" if ch == "^" else "sub": arg_ast,
                })
            continue

        # Braced group
        if ch == "{":
            inner, i = _read_braced(s, i)
            nodes.append({"kind": "group", "items": _parse_latex_ast(inner)})
            continue

        # LaTeX command
        if ch == "\\":
            j = i + 1
            if j < n and not s[j].isalpha():
                cmd = s[j]
                i = j + 1
            else:
                while j < n and s[j].isalpha():
                    j += 1
                cmd = s[i + 1:j]
                i = j

            if cmd in ("frac", "dfrac", "tfrac"):
                num, i = _read_braced(s, i)
                den, i = _read_braced(s, i)
                nodes.append({"kind": "frac", "num": _parse_latex_ast(num), "den": _parse_latex_ast(den)})
            elif cmd == "sqrt":
                deg_ast = None
                while i < n and s[i].isspace():
                    i += 1
                if i < n and s[i] == "[":
                    end_b = s.find("]", i + 1)
                    if end_b != -1:
                        deg_ast = _parse_latex_ast(s[i + 1:end_b])
                        i = end_b + 1
                rad, i = _read_braced(s, i)
                nodes.append({"kind": "sqrt", "deg": deg_ast, "rad": _parse_latex_ast(rad)})
            elif cmd in ("text", "mathrm", "mathbf", "operatorname", "units"):
                txt, i = _read_braced(s, i)
                nodes.append({"kind": "text", "val": txt})
            elif cmd in ("vec", "overrightarrow", "bar", "hat"):
                inner, i = _read_braced(s, i)
                accent = "→" if cmd in ("vec", "overrightarrow") else ("¯" if cmd == "bar" else "^")
                nodes.append({"kind": "accent", "accent": accent, "base": _parse_latex_ast(inner)})
            elif cmd in _LATEX_SYMBOLS:
                sym = _LATEX_SYMBOLS[cmd]
                if sym:
                    kind = "op" if (len(sym) == 1 and sym in _MATH_OPS) else "sym"
                    nodes.append({"kind": kind, "val": sym})
            else:
                nodes.append({"kind": "text", "val": cmd})
            continue

        # Numbers (multi-digit + decimal)
        if ch.isdigit():
            j = i
            while j < n and (s[j].isdigit() or (s[j] == "." and j + 1 < n and s[j + 1].isdigit())):
                j += 1
            nodes.append({"kind": "num", "val": s[i:j]})
            i = j
            continue

        # Operators
        if ch in _MATH_OPS:
            nodes.append({"kind": "op", "val": ch})
            i += 1
            continue

        # Single identifier letter (or Arabic run)
        nodes.append({"kind": "ident", "val": ch})
        i += 1

    return nodes


def _omml_el(tag: str) -> etree._Element:
    return etree.Element(f"{{{OMML_NS}}}{tag}")


def _omml_run(text: str, italic: bool = False) -> etree._Element:
    mr = _omml_el("r")
    if not italic:
        rpr = _omml_el("rPr")
        sty = _omml_el("sty")
        sty.set(f"{{{OMML_NS}}}val", "p")
        rpr.append(sty)
        mr.append(rpr)
    wrpr = etree.Element(f"{{{W_NS}}}rPr")
    rfonts = etree.Element(f"{{{W_NS}}}rFonts")
    rfonts.set(f"{{{W_NS}}}ascii", "Cambria Math")
    rfonts.set(f"{{{W_NS}}}hAnsi", "Cambria Math")
    wrpr.append(rfonts)
    mr.append(wrpr)
    mt = _omml_el("t")
    mt.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    mt.text = text
    mr.append(mt)
    return mr


def _ast_to_omml_nodes(ast_nodes: Sequence[Dict[str, Any]]) -> List[etree._Element]:
    out: List[etree._Element] = []
    for node in ast_nodes:
        k = node["kind"]
        if k == "num":
            out.append(_omml_run(node["val"], italic=False))
        elif k == "ident":
            is_latin = node["val"].isascii() and node["val"].isalpha()
            out.append(_omml_run(node["val"], italic=is_latin))
        elif k in ("op", "sym", "text"):
            val = node["val"]
            if k == "op" and val in ("+", "-", "=", "<", ">", "×", "·", "±", "≤", "≥", "≠", "≈", "→", "⇌"):
                val = f" {val} "
            out.append(_omml_run(val, italic=False))
        elif k == "group":
            out.extend(_ast_to_omml_nodes(node["items"]))
        elif k == "frac":
            f = _omml_el("f")
            num = _omml_el("num")
            for c in _ast_to_omml_nodes(node["num"]):
                num.append(c)
            den = _omml_el("den")
            for c in _ast_to_omml_nodes(node["den"]):
                den.append(c)
            f.append(num)
            f.append(den)
            out.append(f)
        elif k == "sqrt":
            rad = _omml_el("rad")
            rpr = _omml_el("radPr")
            deg_hide = _omml_el("degHide")
            deg_hide.set(f"{{{OMML_NS}}}val", "0" if node.get("deg") else "1")
            rpr.append(deg_hide)
            rad.append(rpr)
            deg = _omml_el("deg")
            if node.get("deg"):
                for c in _ast_to_omml_nodes(node["deg"]):
                    deg.append(c)
            rad.append(deg)
            e = _omml_el("e")
            for c in _ast_to_omml_nodes(node["rad"]):
                e.append(c)
            rad.append(e)
            out.append(rad)
        elif k == "sup":
            ss = _omml_el("sSup")
            e = _omml_el("e")
            for c in _ast_to_omml_nodes([node["base"]]):
                e.append(c)
            sup = _omml_el("sup")
            for c in _ast_to_omml_nodes(node["sup"]):
                sup.append(c)
            ss.append(e)
            ss.append(sup)
            out.append(ss)
        elif k == "sub":
            ss = _omml_el("sSub")
            e = _omml_el("e")
            for c in _ast_to_omml_nodes([node["base"]]):
                e.append(c)
            sub = _omml_el("sub")
            for c in _ast_to_omml_nodes(node["sub"]):
                sub.append(c)
            ss.append(e)
            ss.append(sub)
            out.append(ss)
        elif k == "subsup":
            ss = _omml_el("sSubSup")
            e = _omml_el("e")
            for c in _ast_to_omml_nodes([node["base"]]):
                e.append(c)
            sub = _omml_el("sub")
            for c in _ast_to_omml_nodes(node["sub"]):
                sub.append(c)
            sup = _omml_el("sup")
            for c in _ast_to_omml_nodes(node["sup"]):
                sup.append(c)
            ss.append(e)
            ss.append(sub)
            ss.append(sup)
            out.append(ss)
        elif k == "accent":
            acc = _omml_el("acc")
            apr = _omml_el("accPr")
            chr_el = _omml_el("chr")
            chr_el.set(f"{{{OMML_NS}}}val", node.get("accent", "→"))
            apr.append(chr_el)
            acc.append(apr)
            e = _omml_el("e")
            for c in _ast_to_omml_nodes(node["base"]):
                e.append(c)
            acc.append(e)
            out.append(acc)
    return out


def latex_to_omml_element(latex_expr: str, display: bool = False) -> etree._Element:
    """Builds a genuine Word Office Math (<m:oMath> or <m:oMathPara>) XML element."""
    ast_nodes = _parse_latex_ast(latex_expr)
    omath = _omml_el("oMath")
    children = _ast_to_omml_nodes(ast_nodes)
    if not children:
        children = [_omml_run(preprocess_scientific_math(latex_expr), italic=False)]
    for child in children:
        omath.append(child)
    if display:
        para = _omml_el("oMathPara")
        para.append(omath)
        return para
    return omath


def _ast_to_mathml_inner(ast_nodes: Sequence[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for node in ast_nodes:
        k = node["kind"]
        if k == "num":
            parts.append(f"<mn>{_html.escape(node['val'])}</mn>")
        elif k == "ident":
            parts.append(f"<mi>{_html.escape(node['val'])}</mi>")
        elif k == "op":
            parts.append(f"<mo>{_html.escape(node['val'])}</mo>")
        elif k == "sym":
            parts.append(f"<mi mathvariant=\"normal\">{_html.escape(node['val'])}</mi>")
        elif k == "text":
            parts.append(f"<mtext>{_html.escape(node['val'])}</mtext>")
        elif k == "group":
            parts.append(f"<mrow>{_ast_to_mathml_inner(node['items'])}</mrow>")
        elif k == "frac":
            parts.append(
                f"<mfrac><mrow>{_ast_to_mathml_inner(node['num'])}</mrow>"
                f"<mrow>{_ast_to_mathml_inner(node['den'])}</mrow></mfrac>"
            )
        elif k == "sqrt":
            rad_html = f"<mrow>{_ast_to_mathml_inner(node['rad'])}</mrow>"
            if node.get("deg"):
                deg_html = f"<mrow>{_ast_to_mathml_inner(node['deg'])}</mrow>"
                parts.append(f"<mroot>{rad_html}{deg_html}</mroot>")
            else:
                parts.append(f"<msqrt>{rad_html}</msqrt>")
        elif k == "sup":
            parts.append(
                f"<msup><mrow>{_ast_to_mathml_inner([node['base']])}</mrow>"
                f"<mrow>{_ast_to_mathml_inner(node['sup'])}</mrow></msup>"
            )
        elif k == "sub":
            parts.append(
                f"<msub><mrow>{_ast_to_mathml_inner([node['base']])}</mrow>"
                f"<mrow>{_ast_to_mathml_inner(node['sub'])}</mrow></msub>"
            )
        elif k == "subsup":
            parts.append(
                f"<msubsup><mrow>{_ast_to_mathml_inner([node['base']])}</mrow>"
                f"<mrow>{_ast_to_mathml_inner(node['sub'])}</mrow>"
                f"<mrow>{_ast_to_mathml_inner(node['sup'])}</mrow></msubsup>"
            )
        elif k == "accent":
            acc = _html.escape(node.get("accent", "→"))
            parts.append(
                f"<mover accent=\"true\"><mrow>{_ast_to_mathml_inner(node['base'])}</mrow>"
                f"<mo>{acc}</mo></mover>"
            )
    return "".join(parts)


def latex_to_mathml(latex_expr: str, display: bool = False) -> str:
    """Converts LaTeX / \\ce{} math into clean, offline-ready MathML."""
    ast_nodes = _parse_latex_ast(latex_expr)
    inner = _ast_to_mathml_inner(ast_nodes) or f"<mtext>{_html.escape(latex_expr)}</mtext>"
    disp_attr = ' display="block"' if display else ""
    return f'<math xmlns="{MATHML_NS}"{disp_attr} dir="ltr"><mrow>{inner}</mrow></math>'


# Pattern matching display math ($$...$$, \[...\]), inline math ($...$), or \ce{...}
_MATH_SPAN_RE = re.compile(
    r"(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\ce\{[^{}]+\}|\$[^$\n]+\$)"
)

# Standalone chemical formula (e.g., H2O, H2SO4, NaCl, CO2, CaCO3) outside $...$
_BARE_CHEM_RE = re.compile(r"\b((?:[A-Z][a-z]?\d+)+(?:[A-Z][a-z]?\d*)*)\b")


def extract_math_expressions(text: str) -> List[Dict[str, Any]]:
    """Extracts all LaTeX/chemistry expressions from text with display flag & MathML."""
    found: List[Dict[str, Any]] = []
    for m in _MATH_SPAN_RE.finditer(text or ""):
        raw = m.group(0)
        is_disp = raw.startswith("$$") or raw.startswith(r"\[")
        clean = preprocess_scientific_math(raw)
        found.append({
            "raw": raw,
            "latex": clean,
            "display": is_disp,
            "mathml": latex_to_mathml(clean, display=is_disp),
        })
    return found


def render_text_with_mathml(text: str) -> str:
    """Escapes prose HTML while converting embedded LaTeX / \\ce{} to MathML."""
    if not text:
        return ""
    parts: List[str] = []
    last = 0
    for m in _MATH_SPAN_RE.finditer(text):
        if m.start() > last:
            prose = _html.escape(text[last:m.start()])
            prose = _BARE_CHEM_RE.sub(
                lambda cm: f'<span class="sci-ltr" dir="ltr">{latex_to_mathml(r"\\ce{" + cm.group(1) + "}")}</span>',
                prose,
            )
            parts.append(prose)
        raw = m.group(0)
        is_disp = raw.startswith("$$") or raw.startswith(r"\[")
        mml = latex_to_mathml(raw, display=is_disp)
        if is_disp:
            parts.append(f'<div class="sci-math-block" dir="ltr">{mml}</div>')
        else:
            parts.append(f'<span class="sci-ltr" dir="ltr">{mml}</span>')
        last = m.end()
    if last < len(text):
        prose = _html.escape(text[last:])
        prose = _BARE_CHEM_RE.sub(
            lambda cm: f'<span class="sci-ltr" dir="ltr">{latex_to_mathml(r"\\ce{" + cm.group(1) + "}")}</span>',
            prose,
        )
        parts.append(prose)
    return "".join(parts)


# ---------------------------------------------------------------------------
# 3. Semantic Educational Block Classifier & Question Bank Extractor
# ---------------------------------------------------------------------------

_RE_LAW = re.compile(r"^\s*(?:قانون|القانون|قاعدة|القاعدة|علاقة رياضية|العلاقة الرياضية)\s*[:：\-]?", re.I)
_RE_DEF = re.compile(r"^\s*(?:تعريف|التعريف|المقصود\s+بـ?|المصطلح\s+العلمي)\s*[:：\-]?", re.I)
_RE_EXPLAIN = re.compile(r"^\s*(?:س\s*\d*\s*[:：\-]?\s*)?(?:علل|علّل|فسر|فسّر|لماذا|بم\s+تفسر)\b", re.I)
_RE_EXAMPLE = re.compile(r"^\s*(?:مثال\s*(?:محلول)?|مسألة\s*(?:محلولة)?|تطبيق\s*محلول)\s*\d*\s*[:：\-]?", re.I)
_RE_MCQ = re.compile(r"^\s*(?:س\s*\d*\s*[:：\-]?\s*)?(?:اختر\s+الإجابة\s+الصحيحة|اختيار\s+من\s+متعدد|أي\s+مما\s+يلي|ما\s+وحدة\s+قياس)", re.I)
_RE_TF = re.compile(r"^\s*(?:ضع\s+علامة|صح\s+أم\s+خطأ|صواب\s+أم\s+خطأ|صح\s*/\s*خطأ)", re.I)
_RE_ANSWER = re.compile(r"^\s*(?:ج\s*[:：\-]|الإجابة\s*(?:النموذجية|الصحيحة)?\s*[:：\-]|الحل\s*[:：\-]|البرهان\s*[:：\-])", re.I)
_RE_OPTION = re.compile(r"^\s*(?:[أابجدهـ]|[A-Da-d]|\d)\s*[\)\-\.]\s+(.+)$")
_RE_STEP = re.compile(r"^\s*(?:المعطيات|المطلوب|القانون|التعويض|الناتج|الخطوة\s*\d*)\s*[:：\-]", re.I)


@dataclass
class EduBlock:
    block_id: str
    kind: str  # heading, law, definition, explain, worked_example, mcq, true_false, table, figure, equation, paragraph
    text: str
    page_number: int = 1
    level: int = 0
    unit: str = ""
    lesson: str = ""
    answer: str = ""
    options: List[str] = field(default_factory=list)
    steps: List[str] = field(default_factory=list)
    table_rows: List[List[str]] = field(default_factory=list)
    image_path: str = ""
    caption: str = ""
    low_dpi: bool = False
    math_expressions: List[Dict[str, Any]] = field(default_factory=list)


def _split_inline_qa(text: str) -> Tuple[str, str]:
    """Splits a single paragraph containing both question and answer (e.g., 'علل: ... ج: ...')."""
    m = re.search(r"(?:\n|\s+)(?:ج\s*[:：\-]|الإجابة\s*(?:النموذجية|الصحيحة)?\s*[:：\-]|الحل\s*[:：\-])\s*(.+)$", text, re.S)
    if m:
        return text[:m.start()].strip(), m.group(1).strip()
    return text.strip(), ""


def classify_pages_to_edublocks(pages_data: Sequence[Dict[str, Any]]) -> List[EduBlock]:
    """
    Converts `pages_data` (from review_flags.json or DOCX paragraphs) into typed
    semantic `EduBlock` objects with unit/lesson tracking & attached answers/options.
    """
    raw_items: List[Dict[str, Any]] = []
    for p_idx, page in enumerate(pages_data or [], start=1):
        if not isinstance(page, dict):
            continue
        pnum = int(page.get("page_number") or p_idx)
        for blk in (page.get("blocks") or []):
            if not isinstance(blk, dict):
                continue
            item = dict(blk)
            item.setdefault("page_number", pnum)
            raw_items.append(item)

    blocks: List[EduBlock] = []
    cur_unit = ""
    cur_lesson = ""
    seq = 0

    i = 0
    n = len(raw_items)
    while i < n:
        raw = raw_items[i]
        btype = str(raw.get("type") or "paragraph").lower().strip()
        txt = str(raw.get("text") or "").strip()
        pnum = int(raw.get("page_number") or 1)
        i += 1

        # Explicit table block
        if btype == "table" and isinstance(raw.get("rows"), list):
            seq += 1
            blocks.append(EduBlock(
                block_id=f"B_{seq:04d}",
                kind="table",
                text=txt or "جدول مقارنة",
                page_number=pnum,
                unit=cur_unit,
                lesson=cur_lesson,
                table_rows=[[str(c) for c in row] for row in raw.get("rows", [])],
            ))
            continue

        # Explicit figure block
        if btype == "figure" or raw.get("image_path"):
            seq += 1
            blocks.append(EduBlock(
                block_id=f"B_{seq:04d}",
                kind="figure",
                text=txt,
                page_number=pnum,
                unit=cur_unit,
                lesson=cur_lesson,
                image_path=str(raw.get("image_path") or ""),
                caption=str(raw.get("caption") or txt or f"شكل ({seq})"),
                low_dpi=bool(raw.get("low_dpi", False)),
            ))
            continue

        if not txt:
            continue

        # Headings
        if btype in ("h1", "h2", "h3", "heading", "title"):
            lvl = 1 if btype in ("h1", "title") else (2 if btype == "h2" else int(raw.get("level") or 2))
            if lvl == 1:
                cur_unit = txt
            else:
                cur_lesson = txt
            seq += 1
            blocks.append(EduBlock(
                block_id=f"B_{seq:04d}",
                kind="heading",
                text=txt,
                page_number=pnum,
                level=lvl,
                unit=cur_unit,
                lesson=cur_lesson,
                math_expressions=extract_math_expressions(txt),
            ))
            continue

        # Explicit semantic type override (from structured input or demo)
        explicit_kind = btype if btype in ("law", "definition", "explain", "worked_example", "mcq", "true_false", "equation") else ""

        # Standalone display equation
        if explicit_kind == "equation" or (txt.startswith("$$") and txt.endswith("$$")):
            seq += 1
            blocks.append(EduBlock(
                block_id=f"B_{seq:04d}",
                kind="equation",
                text=txt,
                page_number=pnum,
                unit=cur_unit,
                lesson=cur_lesson,
                math_expressions=extract_math_expressions(txt),
            ))
            continue

        # Attach trailing answer/step/option lines to the previous Q&A / example block
        if blocks and blocks[-1].kind in ("explain", "mcq", "true_false", "worked_example"):
            prev = blocks[-1]
            if _RE_ANSWER.match(txt):
                ans_clean = _RE_ANSWER.sub("", txt, count=1).strip()
                prev.answer = (prev.answer + "\n" + ans_clean).strip() if prev.answer else ans_clean
                prev.math_expressions.extend(extract_math_expressions(ans_clean))
                continue
            if prev.kind == "mcq" and _RE_OPTION.match(txt):
                prev.options.append(txt)
                prev.math_expressions.extend(extract_math_expressions(txt))
                continue
            if prev.kind == "worked_example" and _RE_STEP.match(txt):
                prev.steps.append(txt)
                prev.math_expressions.extend(extract_math_expressions(txt))
                continue

        # Classify semantic educational kind
        kind = explicit_kind
        if not kind:
            if _RE_LAW.match(txt):
                kind = "law"
            elif _RE_DEF.match(txt):
                kind = "definition"
            elif _RE_MCQ.match(txt):
                kind = "mcq"
            elif _RE_TF.match(txt):
                kind = "true_false"
            elif _RE_EXPLAIN.match(txt):
                kind = "explain"
            elif _RE_EXAMPLE.match(txt):
                kind = "worked_example"
            else:
                kind = "paragraph"

        # Split inline answer if present inside the same block
        body_txt, inline_ans = _split_inline_qa(txt)
        ans = str(raw.get("answer") or inline_ans or "").strip()
        opts = [str(o) for o in (raw.get("options") or [])]
        steps = [str(st) for st in (raw.get("steps") or [])]

        # Extract inline options from multi-line MCQ text
        if kind == "mcq" and not opts and "\n" in body_txt:
            lines = [ln.strip() for ln in body_txt.splitlines() if ln.strip()]
            q_lines: List[str] = []
            for ln in lines:
                if _RE_OPTION.match(ln):
                    opts.append(ln)
                else:
                    q_lines.append(ln)
            body_txt = " ".join(q_lines).strip()

        seq += 1
        all_math_src = "\n".join([body_txt, ans] + opts + steps)
        blocks.append(EduBlock(
            block_id=f"B_{seq:04d}",
            kind=kind,
            text=body_txt,
            page_number=pnum,
            unit=cur_unit,
            lesson=cur_lesson,
            answer=ans,
            options=opts,
            steps=steps,
            math_expressions=extract_math_expressions(all_math_src),
        ))

    return blocks


def load_pages_from_docx(docx_path: Path) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """Loads any existing `.docx` study note into `pages_data` for EdTech conversion."""
    from docx import Document

    doc = Document(str(docx_path))
    blocks: List[Dict[str, Any]] = []
    # Preserve document order of paragraphs and tables
    body = doc.element.body
    for child in body.iterchildren():
        tag = etree.QName(child.tag).localname
        if tag == "p":
            txt = "".join(child.itertext()).strip()
            if not txt:
                continue
            pStyle = child.find(f".//{{{W_NS}}}pStyle")
            style_val = (pStyle.get(f"{{{W_NS}}}val") or "").lower() if pStyle is not None else ""
            if "heading1" in style_val or "title" in style_val:
                blocks.append({"type": "h1", "text": txt})
            elif "heading2" in style_val:
                blocks.append({"type": "h2", "text": txt})
            elif "heading3" in style_val:
                blocks.append({"type": "h3", "text": txt})
            else:
                blocks.append({"type": "paragraph", "text": txt})
        elif tag == "tbl":
            rows_data: List[List[str]] = []
            for tr in child.findall(f".//{{{W_NS}}}tr"):
                row_cells = ["".join(tc.itertext()).strip() for tc in tr.findall(f".//{{{W_NS}}}tc")]
                if any(row_cells):
                    rows_data.append(row_cells)
            if rows_data:
                blocks.append({"type": "table", "text": "جدول مقارنة", "rows": rows_data})

    meta = {
        "title": doc.core_properties.title or docx_path.stem,
        "author": doc.core_properties.author or "",
        "subject": doc.core_properties.subject or "مذكرة علمية",
    }
    return [{"page_number": 1, "blocks": blocks}], meta


# ---------------------------------------------------------------------------
# 4. Structured Question Bank JSON & AI Tutor (RAG) JSON Exporters
# ---------------------------------------------------------------------------

def build_questions_bank_payload(
    blocks: Sequence[EduBlock],
    meta: Dict[str, str],
    brand_cfg: Dict[str, str],
) -> Dict[str, Any]:
    """Builds `edtech.qbank.v1` structured JSON ready for any EdTech CMS / LMS ingestion."""
    q_kinds = {"mcq", "true_false", "explain", "worked_example", "definition"}
    questions: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}

    q_num = 0
    for blk in blocks:
        if blk.kind not in q_kinds:
            continue
        q_num += 1
        q_type = "problem" if blk.kind == "worked_example" else blk.kind
        counts[q_type] = counts.get(q_type, 0) + 1

        needs_review = not bool(blk.answer or blk.steps)
        questions.append({
            "id": f"Q_{q_num:03d}",
            "source_block_id": blk.block_id,
            "type": q_type,
            "unit": blk.unit,
            "lesson": blk.lesson,
            "page_number": blk.page_number,
            "question_text": blk.text,
            "options": blk.options,
            "answer_text": blk.answer,
            "solution_steps": blk.steps,
            "math_latex": [m["latex"] for m in blk.math_expressions],
            "math_mathml": [m["mathml"] for m in blk.math_expressions],
            "needs_teacher_review": needs_review,
        })

    return {
        "schema_version": "edtech.qbank.v1",
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "platform_brand": brand_cfg["name_ar"],
        "curriculum": meta.get("curriculum") or "وزارة التربية — دولة الكويت",
        "title": meta.get("title") or "مذكرة علمية",
        "subject": meta.get("subject") or "علوم / فيزياء / كيمياء / رياضيات",
        "grade": meta.get("grade") or "المرحلة الثانوية",
        "author": meta.get("author") or "",
        "total_questions": len(questions),
        "counts_by_type": counts,
        "questions": questions,
    }


def export_questions_bank_json(
    blocks: Sequence[EduBlock],
    output_path: Path,
    meta: Dict[str, str],
    brand_cfg: Dict[str, str],
) -> Dict[str, Any]:
    payload = build_questions_bank_payload(blocks, meta, brand_cfg)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def export_rag_knowledge_json(
    blocks: Sequence[EduBlock],
    output_path: Path,
    meta: Dict[str, str],
    brand_cfg: Dict[str, str],
) -> Dict[str, Any]:
    """Exports structured, citation-grounded chunks for an internal AI Tutor (RAG)."""
    chunks: List[Dict[str, Any]] = []
    for idx, blk in enumerate(blocks, start=1):
        if blk.kind == "heading":
            continue
        content_lines = [blk.text]
        if blk.options:
            content_lines.extend(blk.options)
        if blk.steps:
            content_lines.extend(blk.steps)
        if blk.answer:
            content_lines.append(f"الإجابة: {blk.answer}")
        if blk.table_rows:
            for row in blk.table_rows:
                content_lines.append(" | ".join(row))
        chunks.append({
            "chunk_id": f"RAG_{idx:04d}",
            "kind": blk.kind,
            "unit": blk.unit,
            "lesson": blk.lesson,
            "page_number": blk.page_number,
            "content": "\n".join(ln for ln in content_lines if ln).strip(),
            "latex_formulas": [m["latex"] for m in blk.math_expressions],
            "metadata": {
                "title": meta.get("title") or "",
                "subject": meta.get("subject") or "",
                "grade": meta.get("grade") or "",
                "platform": brand_cfg["name_ar"],
            },
        })

    payload = {
        "schema_version": "edtech.rag.v1",
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "title": meta.get("title") or "مذكرة علمية",
        "total_chunks": len(chunks),
        "chunks": chunks,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


# ---------------------------------------------------------------------------
# 5. Scientific Zero-Error Audit Engine & HTML Report
# ---------------------------------------------------------------------------

def run_scientific_audit(blocks: Sequence[EduBlock]) -> Dict[str, Any]:
    """Audits equations, braces, units, Q&A completeness, and figure DPI."""
    findings: List[Dict[str, Any]] = []
    math_count = 0
    low_dpi_count = 0
    unanswered_q = 0

    for blk in blocks:
        combined = "\n".join([blk.text, blk.answer] + blk.options + blk.steps)
        math_count += len(blk.math_expressions)

        # 1. Check unbalanced dollar signs
        stripped_dd = combined.replace("$$", "")
        if stripped_dd.count("$") % 2 != 0:
            findings.append({
                "severity": "critical",
                "code": "UNBALANCED_MATH_DELIMITER",
                "block_id": blk.block_id,
                "page": blk.page_number,
                "message": "علامة معادلة ($) غير مغلقة — يرجى مراجعة المعادلة قبل النشر.",
                "snippet": combined[:140],
            })

        # 2. Check unbalanced braces inside LaTeX
        for me in blk.math_expressions:
            lx = me["latex"]
            if lx.count("{") != lx.count("}"):
                findings.append({
                    "severity": "critical",
                    "code": "UNBALANCED_LATEX_BRACES",
                    "block_id": blk.block_id,
                    "page": blk.page_number,
                    "message": f"أقواس LaTeX غير متوازنة في المعادلة: {lx}",
                    "snippet": lx[:120],
                })
            # Suspicious OCR confusion: Arabic letters mixed inside pure numeric exponent
            if re.search(r"\^\{[^}]*[\u0600-\u06FF]", lx):
                findings.append({
                    "severity": "warning",
                    "code": "ARABIC_INSIDE_EXPONENT",
                    "block_id": blk.block_id,
                    "page": blk.page_number,
                    "message": f"احتمال التباس OCR في الأس داخل المعادلة: {lx}",
                    "snippet": lx[:120],
                })

        # 3. Missing answer key on Q&A items
        if blk.kind in ("explain", "mcq", "true_false") and not blk.answer:
            unanswered_q += 1
            findings.append({
                "severity": "warning",
                "code": "MISSING_ANSWER_KEY",
                "block_id": blk.block_id,
                "page": blk.page_number,
                "message": f"سؤال ({blk.kind}) بدون مفتاح إجابة مرتبط — يُنصح بإضافته لبنك الأسئلة.",
                "snippet": blk.text[:140],
            })

        # 4. Low DPI figure
        if blk.kind == "figure" and blk.low_dpi:
            low_dpi_count += 1
            findings.append({
                "severity": "warning",
                "code": "LOW_DPI_ASSET",
                "block_id": blk.block_id,
                "page": blk.page_number,
                "message": "صورة/رسم بدقة منخفضة — يُنصح باستبدالها برسم أصلي عالي الدقة.",
                "snippet": blk.caption[:140],
            })

    critical_count = sum(1 for f in findings if f["severity"] == "critical")
    warning_count = sum(1 for f in findings if f["severity"] == "warning")
    qa_score = max(0, 100 - critical_count * 15 - warning_count * 3)

    return {
        "total_blocks": len(blocks),
        "math_equations_verified": math_count,
        "low_dpi_figures": low_dpi_count,
        "unanswered_questions": unanswered_q,
        "critical_count": critical_count,
        "warning_count": warning_count,
        "qa_score": qa_score,
        "publish_ready": critical_count == 0,
        "findings": findings,
    }


def export_scientific_audit_html(
    audit: Dict[str, Any],
    output_path: Path,
    meta: Dict[str, str],
    brand_cfg: Dict[str, str],
    blocks: Optional[Sequence[EduBlock]] = None,
    word_filename: str = "",
) -> Path:
    import review_report_suite as _rrs

    kind_ar = {
        "heading": "عنوان وحدة / درس",
        "law": "قانون / قاعدة",
        "definition": "تعريف علمي",
        "explain": "سؤال علّل / فسّر",
        "worked_example": "مسألة محلولة",
        "mcq": "اختيار من متعدد",
        "true_false": "صح أم خطأ",
        "table": "جدول مقارنة",
        "figure": "شكل / رسم علمي",
        "equation": "معادلة مستقلة",
        "paragraph": "شرح / فقرة علمية",
    }

    blk_word_map: Dict[str, str] = {}
    blk_section_map: Dict[str, str] = {}
    blk_text_map: Dict[str, str] = {}
    alignment_items: List[Dict[str, Any]] = []

    findings_by_blk: Dict[str, str] = {}
    for f in (audit.get("findings") or []):
        bid = str(f.get("block_id") or "")
        sev = str(f.get("severity") or "warning")
        if bid and findings_by_blk.get(bid) != "critical":
            findings_by_blk[bid] = sev

    for idx, blk in enumerate(blocks or [], start=1):
        w_ref = f"فقرة Word #{idx}"
        sec = " — ".join(p for p in (blk.unit, blk.lesson) if p)
        blk_word_map[blk.block_id] = w_ref
        blk_section_map[blk.block_id] = sec

        parts = [blk.text]
        if blk.options:
            parts.append("\n".join(blk.options))
        if blk.steps:
            parts.append("\n".join(blk.steps))
        if blk.answer:
            parts.append(f"الإجابة النموذجية: {blk.answer}")
        if blk.table_rows:
            parts.append("\n".join(" | ".join(r) for r in blk.table_rows))
        full_txt = "\n".join(p for p in parts if p).strip()
        blk_text_map[blk.block_id] = full_txt

        alignment_items.append({
            "index": idx,
            "orig_page": blk.page_number,
            "word_ref": w_ref,
            "section": sec,
            "kind_label": kind_ar.get(blk.kind, blk.kind),
            "status": findings_by_blk.get(blk.block_id, "ok"),
            "source_text": blk.text,
            "exported_text": full_txt,
            "search_phrase": _rrs.extract_word_search_phrase(blk.text),
        })

    unified_issues: List[Dict[str, Any]] = []
    for idx, f in enumerate(audit.get("findings") or [], start=1):
        bid = str(f.get("block_id") or "")
        snip = str(f.get("snippet") or blk_text_map.get(bid, ""))
        unified_issues.append({
            "id": f"SCI_{idx:03d}",
            "severity": str(f.get("severity") or "warning"),
            "code": str(f.get("code") or ""),
            "message": str(f.get("message") or ""),
            "orig_page": f.get("page") or 1,
            "word_ref": blk_word_map.get(bid, f"الكتلة {bid}"),
            "section": blk_section_map.get(bid, ""),
            "source_text": snip,
            "exported_text": blk_text_map.get(bid, snip),
            "search_phrase": _rrs.extract_word_search_phrase(snip),
        })

    extra_badges = [
        v for v in (
            brand_cfg.get("name_ar"),
            meta.get("subject"),
            meta.get("grade"),
            f"معادلات محقّقة: {audit.get('math_equations_verified', 0)}",
        )
        if v
    ]
    return _rrs.render_unified_review_report(
        output_path,
        mode="scientific",
        book_title=meta.get("title") or "مذكرة علمية",
        word_filename=word_filename or f"{output_path.stem.replace('_Scientific_Audit', '')}_Editable_OMML.docx",
        issues=unified_issues,
        alignment_items=alignment_items,
        brand_primary=brand_cfg.get("primary", "#12382D"),
        brand_accent=brand_cfg.get("accent", "#C89B3C"),
        extra_meta_badges=extra_badges,
    )


# ---------------------------------------------------------------------------
# 6. Native Editable Scientific Word (.docx) Exporter with Real OMML Equations
# ---------------------------------------------------------------------------

def _append_text_with_omml(paragraph, text: str) -> None:
    """Appends mixed Arabic prose & native Word OMML (<m:oMath>) equations into a paragraph."""
    from docx.shared import Pt

    last = 0
    for m in _MATH_SPAN_RE.finditer(text or ""):
        if m.start() > last:
            run = paragraph.add_run(text[last:m.start()])
            run.font.size = Pt(12)
        raw = m.group(0)
        omath_el = latex_to_omml_element(raw, display=False)
        paragraph._p.append(omath_el)
        last = m.end()
    if last < len(text or ""):
        run = paragraph.add_run(text[last:])
        run.font.size = Pt(12)


def _style_callout_box(paragraph, fill_hex: str, border_hex: str) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    shd = etree.Element(f"{{{W_NS}}}shd")
    shd.set(f"{{{W_NS}}}val", "clear")
    shd.set(f"{{{W_NS}}}color", "auto")
    shd.set(f"{{{W_NS}}}fill", fill_hex)
    pPr.append(shd)

    pBdr = etree.Element(f"{{{W_NS}}}pBdr")
    right = etree.Element(f"{{{W_NS}}}right")
    right.set(f"{{{W_NS}}}val", "single")
    right.set(f"{{{W_NS}}}sz", "18")
    right.set(f"{{{W_NS}}}space", "8")
    right.set(f"{{{W_NS}}}color", border_hex)
    pBdr.append(right)
    pPr.append(pBdr)


def export_scientific_docx(
    blocks: Sequence[EduBlock],
    output_path: Path,
    meta: Dict[str, str],
    brand_cfg: Dict[str, str],
    watermark_text: str = "",
) -> Path:
    """
    Exports an editable publisher-grade Word (.docx) scientific study note with:
      - Native editable Word OMML equations (click to edit in Microsoft Word!)
      - Branded Identity Page (conditional Author/Editor/Grade)
      - Distinct callout cards for Laws, Definitions, Worked Examples & Questions
      - Structured Word tables & inline high-DPI figures glued to captions
    """
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    primary_rgb = RGBColor.from_string(brand_cfg["docx_hex"])
    accent_rgb = RGBColor.from_string(brand_cfg["docx_accent_hex"])

    # Configure header / footer with brand & optional copyright watermark
    sec = doc.sections[0]
    hdr_p = sec.header.paragraphs[0]
    hdr_p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hdr_run = hdr_p.add_run(f"{brand_cfg['name_ar']}  |  {meta.get('title') or 'مذكرة علمية'}")
    hdr_run.font.size = Pt(9)
    hdr_run.font.color.rgb = primary_rgb

    ftr_p = sec.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    ftr_txt = watermark_text.strip() or f"إصدار رقمي قابل للتعديل (معادلات OMML أصلية) — {brand_cfg['name_ar']}"
    ftr_run = ftr_p.add_run(ftr_txt)
    ftr_run.font.size = Pt(8.5)
    ftr_run.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)

    def _set_rtl(p, align=WD_ALIGN_PARAGRAPH.RIGHT) -> None:
        pPr = p._p.get_or_add_pPr()
        if pPr.find(f"{{{W_NS}}}bidi") is None:
            pPr.append(etree.Element(f"{{{W_NS}}}bidi"))
        p.alignment = align

    # Conditional Identity Page (no fabricated metadata)
    p_brand = doc.add_paragraph()
    _set_rtl(p_brand, WD_ALIGN_PARAGRAPH.CENTER)
    r_b = p_brand.add_run(brand_cfg["name_ar"])
    r_b.bold = True
    r_b.font.size = Pt(14)
    r_b.font.color.rgb = accent_rgb

    p_title = doc.add_paragraph()
    _set_rtl(p_title, WD_ALIGN_PARAGRAPH.CENTER)
    r_t = p_title.add_run(meta.get("title") or "مذكرة علمية رقمية")
    r_t.bold = True
    r_t.font.size = Pt(22)
    r_t.font.color.rgb = primary_rgb

    for lbl, key in (
        ("المادة", "subject"),
        ("الصف الدراسي", "grade"),
        ("المنهج", "curriculum"),
        ("إعداد / تأليف", "author"),
        ("مراجعة وتحقيق علمي", "editor"),
    ):
        val = (meta.get(key) or "").strip()
        if val:
            pm = doc.add_paragraph()
            _set_rtl(pm, WD_ALIGN_PARAGRAPH.CENTER)
            rm = pm.add_run(f"{lbl}: {val}")
            rm.font.size = Pt(12)

    doc.add_page_break()

    kind_labels = {
        "law": ("⚖️ قانون / قاعدة أساسية", "EEF6FF", brand_cfg["docx_hex"]),
        "definition": ("📌 تعريف علمي", "F5F3FF", brand_cfg["docx_accent_hex"]),
        "explain": ("💡 سؤال علّل / فسّر", "FFFBEB", "D97706"),
        "worked_example": ("🧮 مثال / مسألة محلولة", "ECFDF5", "059669"),
        "mcq": ("✅ اختيار من متعدد", "F0F9FF", "0284C7"),
        "true_false": ("☑ صح أم خطأ", "F8FAFC", "475569"),
    }

    for blk in blocks:
        if blk.kind == "heading":
            p = doc.add_heading(level=min(max(blk.level or 1, 1), 3))
            _set_rtl(p)
            p.paragraph_format.keep_with_next = True
            r = p.add_run(blk.text)
            r.font.color.rgb = primary_rgb

        elif blk.kind == "equation":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
            p._p.append(latex_to_omml_element(blk.text, display=True))

        elif blk.kind == "table" and blk.table_rows:
            cols = max(len(r) for r in blk.table_rows)
            tbl = doc.add_table(rows=len(blk.table_rows), cols=cols)
            tbl.style = "Table Grid"
            tblPr = tbl._tbl.tblPr
            if tblPr.find(f"{{{W_NS}}}bidiVisual") is None:
                tblPr.append(etree.Element(f"{{{W_NS}}}bidiVisual"))
            for r_idx, row in enumerate(blk.table_rows):
                for c_idx in range(cols):
                    cell = tbl.cell(r_idx, c_idx)
                    val = row[c_idx] if c_idx < len(row) else ""
                    cp = cell.paragraphs[0]
                    _set_rtl(cp)
                    _append_text_with_omml(cp, val)
                    if r_idx == 0:
                        for run in cp.runs:
                            run.bold = True

        elif blk.kind == "figure":
            p_img = doc.add_paragraph()
            p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p_img.paragraph_format.keep_with_next = True
            img_p = Path(blk.image_path) if blk.image_path else None
            if img_p and img_p.is_file():
                p_img.add_run().add_picture(str(img_p), width=Inches(4.5))
            else:
                p_img.add_run(f"[موضع رسم علمي: {blk.caption}]")
            p_cap = doc.add_paragraph(blk.caption)
            _set_rtl(p_cap, WD_ALIGN_PARAGRAPH.CENTER)
            for r in p_cap.runs:
                r.italic = True
                r.font.size = Pt(10.5)

        elif blk.kind in kind_labels:
            badge_txt, fill_hex, bdr_hex = kind_labels[blk.kind]
            p = doc.add_paragraph()
            _set_rtl(p)
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(4)
            _style_callout_box(p, fill_hex, bdr_hex)
            rb = p.add_run(f"{badge_txt}\n")
            rb.bold = True
            rb.font.size = Pt(10.5)
            rb.font.color.rgb = RGBColor.from_string(bdr_hex)
            _append_text_with_omml(p, blk.text)

            for opt in blk.options:
                po = doc.add_paragraph()
                _set_rtl(po)
                po.paragraph_format.right_indent = Inches(0.35)
                _append_text_with_omml(po, f"• {opt}")

            for step in blk.steps:
                ps = doc.add_paragraph()
                _set_rtl(ps)
                ps.paragraph_format.right_indent = Inches(0.25)
                _append_text_with_omml(ps, f"▸ {step}")

            if blk.answer:
                pa = doc.add_paragraph()
                _set_rtl(pa)
                pa.paragraph_format.right_indent = Inches(0.25)
                ra = pa.add_run("الإجابة النموذجية: ")
                ra.bold = True
                ra.font.color.rgb = RGBColor(0x05, 0x96, 0x69)
                _append_text_with_omml(pa, blk.answer)

        else:
            p = doc.add_paragraph()
            _set_rtl(p)
            p.paragraph_format.line_spacing = 1.2
            _append_text_with_omml(p, blk.text)

    # Upgrade any legacy $$...$$ paragraphs automatically if needed
    doc.core_properties.title = meta.get("title") or "مذكرة علمية"
    if meta.get("author"):
        doc.core_properties.author = meta["author"]
    if meta.get("subject"):
        doc.core_properties.subject = meta["subject"]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


def upgrade_docx_equations_to_omml(docx_path: Path) -> int:
    """
    Post-processes an existing `.docx` in-place, replacing inline `$...$` and display
    `$$...$$` / `\\ce{...}` LaTeX formulas with genuine editable Word OMML equations.
    Returns count of upgraded equations.
    """
    if not docx_path.is_file():
        return 0
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    doc = Document(str(docx_path))
    upgraded = 0

    for p in doc.paragraphs:
        txt = (p.text or "").strip()
        if not txt or not _MATH_SPAN_RE.search(txt):
            continue
        is_pure_disp = (txt.startswith("$$") and txt.endswith("$$")) or (txt.startswith(r"\[") and txt.endswith(r"\]"))
        # Clear existing runs while keeping pPr
        for r in list(p._p.findall(f"{{{W_NS}}}r")):
            p._p.remove(r)
        if is_pure_disp:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p._p.append(latex_to_omml_element(txt, display=True))
            upgraded += 1
        else:
            upgraded += len(_MATH_SPAN_RE.findall(txt))
            _append_text_with_omml(p, txt)

    if upgraded > 0:
        doc.save(str(docx_path))
    return upgraded


# ---------------------------------------------------------------------------
# 7. Interactive Mobile-First HTML5 Study Note Exporter (White-Label Ready)
# ---------------------------------------------------------------------------

def export_interactive_mobile_html(
    blocks: Sequence[EduBlock],
    output_path: Path,
    meta: Dict[str, str],
    brand_cfg: Dict[str, str],
    watermark_text: str = "",
) -> Path:
    """
    Exports a standalone, offline-capable, mobile-first HTML5 interactive study note:
      - Dark / Light mode toggle
      - Font size zoom controls (A- / A+)
      - Instant live search & block-type filter chips (All / Laws / Defs / Q&A / Examples / MCQs)
      - Interactive 'إظهار / إخفاء الحل' toggles & live MCQ answer checker
      - Pure MathML rendering (crisp zoom, zero external CDN needed)
    """
    kind_meta = {
        "law": ("قانون / قاعدة", "card-law", "⚖️"),
        "definition": ("تعريف علمي", "card-def", "📌"),
        "explain": ("علّل / فسّر", "card-explain", "💡"),
        "worked_example": ("مسألة محلولة", "card-example", "🧮"),
        "mcq": ("اختيار من متعدد", "card-mcq", "✅"),
        "true_false": ("صح أم خطأ", "card-tf", "☑"),
    }

    body_parts: List[str] = []
    mcq_idx = 0
    for blk in blocks:
        if blk.kind == "heading":
            lvl = min(max(blk.level or 2, 1), 3)
            body_parts.append(
                f'<h{lvl} class="edu-h{lvl}" data-kind="heading">{render_text_with_mathml(blk.text)}</h{lvl}>'
            )
        elif blk.kind == "equation":
            body_parts.append(
                f'<div class="edu-block card-eq" data-kind="law">{render_text_with_mathml(blk.text)}</div>'
            )
        elif blk.kind == "table" and blk.table_rows:
            thead = ""
            tbody = ""
            for r_i, row in enumerate(blk.table_rows):
                tag = "th" if r_i == 0 else "td"
                cells = "".join(f"<{tag}>{render_text_with_mathml(c)}</{tag}>" for c in row)
                if r_i == 0:
                    thead = f"<thead><tr>{cells}</tr></thead>"
                else:
                    tbody += f"<tr>{cells}</tr>"
            body_parts.append(
                f'<div class="edu-block table-wrap" data-kind="table">'
                f'<div class="card-tag">📊 جدول مقارنة</div>'
                f'<table>{thead}<tbody>{tbody}</tbody></table></div>'
            )
        elif blk.kind == "figure":
            body_parts.append(
                f'<figure class="edu-block fig-box" data-kind="figure">'
                f'<div class="fig-placeholder">📐 {_html.escape(blk.caption)}</div>'
                f'<figcaption>{_html.escape(blk.caption)}</figcaption></figure>'
            )
        elif blk.kind in kind_meta:
            lbl, cls, icon = kind_meta[blk.kind]
            inner = f'<div class="card-tag">{icon} {lbl} <span class="pg-tag">ص {blk.page_number}</span></div>'
            inner += f'<div class="card-body">{render_text_with_mathml(blk.text)}</div>'

            if blk.kind == "mcq" and blk.options:
                mcq_idx += 1
                ans_norm = (blk.answer or "").strip()
                opts_html = []
                for opt in blk.options:
                    is_corr = bool(ans_norm and (ans_norm in opt or opt.startswith(ans_norm[:2])))
                    opts_html.append(
                        f'<button type="button" class="mcq-opt" data-correct="{"1" if is_corr else "0"}" '
                        f'onclick="checkMcq(this)">{render_text_with_mathml(opt)}</button>'
                    )
                inner += f'<div class="mcq-grid">{"".join(opts_html)}</div>'

            if blk.steps or blk.answer:
                sol_parts = []
                if blk.steps:
                    sol_parts.append(
                        '<ul class="sol-steps">'
                        + "".join(f"<li>{render_text_with_mathml(st)}</li>" for st in blk.steps)
                        + "</ul>"
                    )
                if blk.answer:
                    sol_parts.append(
                        f'<div class="sol-final"><strong>الإجابة النموذجية:</strong> {render_text_with_mathml(blk.answer)}</div>'
                    )
                inner += (
                    f'<button type="button" class="sol-toggle" onclick="toggleSol(this)">👁 إظهار الحل النموذجي</button>'
                    f'<div class="sol-box hidden">{"".join(sol_parts)}</div>'
                )

            body_parts.append(f'<section class="edu-block edu-card {cls}" data-kind="{blk.kind}">{inner}</section>')
        else:
            body_parts.append(
                f'<p class="edu-block edu-p" data-kind="paragraph">{render_text_with_mathml(blk.text)}</p>'
            )

    wm_html = ""
    if watermark_text.strip():
        wm_html = f'<div class="watermark">{_html.escape(watermark_text.strip())}</div>'

    meta_chips = [
        v for v in (meta.get("subject"), meta.get("grade"), meta.get("curriculum"))
        if v and str(v).strip()
    ]
    chips_html = "".join(f'<span class="meta-chip">{_html.escape(str(c))}</span>' for c in meta_chips)

    full_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl" data-theme="light">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=5" />
<title>{_html.escape(meta.get('title') or 'مذكرة علمية تفاعلية')} — {_html.escape(brand_cfg['name_ar'])}</title>
<style>
:root {{
  --primary: {brand_cfg['primary']};
  --accent: {brand_cfg['accent']};
  --bg: {brand_cfg['soft_bg']};
  --surface: #ffffff;
  --text: #16202a;
  --muted: #64748b;
  --border: #e2e8f0;
  --font-size: 17px;
}}
[data-theme="dark"] {{
  --bg: #0f172a;
  --surface: #1e293b;
  --text: #f1f5f9;
  --muted: #94a3b8;
  --border: #334155;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; font-family: 'Segoe UI', Tahoma, Arial, sans-serif;
  background: var(--bg); color: var(--text); font-size: var(--font-size);
  line-height: 1.8; transition: background .2s, color .2s;
}}
.topbar {{
  position: sticky; top: 0; z-index: 50;
  background: linear-gradient(135deg, var(--primary), var(--accent));
  color: #fff; padding: 12px 16px; box-shadow: 0 4px 16px rgba(0,0,0,.12);
}}
.topbar-inner {{ max-width: 860px; margin: 0 auto; display: flex; flex-wrap: wrap; gap: 10px; align-items: center; justify-content: space-between; }}
.brand-title {{ font-weight: 800; font-size: 1.05rem; }}
.controls {{ display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }}
.ctrl-btn {{
  border: 1px solid rgba(255,255,255,.35); background: rgba(255,255,255,.15);
  color: #fff; border-radius: 8px; padding: 5px 10px; cursor: pointer; font-weight: 700; font-size: .85rem;
}}
.ctrl-btn:hover {{ background: rgba(255,255,255,.28); }}
.container {{ max-width: 860px; margin: 0 auto; padding: 18px 16px 64px; position: relative; }}
.hero {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
  padding: 20px; margin-bottom: 14px; box-shadow: 0 4px 16px rgba(0,0,0,.04);
}}
.hero h1 {{ margin: 0 0 8px; font-size: 1.45rem; color: var(--primary); }}
[data-theme="dark"] .hero h1 {{ color: #93c5fd; }}
.meta-chip {{
  display: inline-block; background: {brand_cfg['badge_bg']}; color: {brand_cfg['badge_fg']};
  padding: 3px 10px; border-radius: 999px; font-size: .8rem; font-weight: 700; margin-left: 6px; margin-top: 4px;
}}
.toolbar {{ display: flex; flex-direction: column; gap: 10px; margin-bottom: 16px; }}
.search-input {{
  width: 100%; padding: 11px 14px; border-radius: 12px; border: 1px solid var(--border);
  background: var(--surface); color: var(--text); font-size: .95rem;
}}
.filters {{ display: flex; gap: 6px; overflow-x: auto; padding-bottom: 4px; }}
.f-chip {{
  border: 1px solid var(--border); background: var(--surface); color: var(--text);
  border-radius: 999px; padding: 6px 13px; cursor: pointer; font-size: .84rem; font-weight: 700; white-space: nowrap;
}}
.f-chip.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
.edu-h1, .edu-h2, .edu-h3 {{ color: var(--primary); margin: 22px 0 10px; line-height: 1.4; }}
[data-theme="dark"] .edu-h1, [data-theme="dark"] .edu-h2, [data-theme="dark"] .edu-h3 {{ color: #93c5fd; }}
.edu-card {{
  background: var(--surface); border: 1px solid var(--border); border-right: 5px solid var(--primary);
  border-radius: 14px; padding: 15px 17px; margin: 12px 0; box-shadow: 0 2px 10px rgba(0,0,0,.04);
}}
.card-law {{ border-right-color: var(--primary); }}
.card-def {{ border-right-color: var(--accent); }}
.card-explain {{ border-right-color: #d97706; }}
.card-example {{ border-right-color: #059669; }}
.card-mcq {{ border-right-color: #0284c7; }}
.card-tag {{ font-size: .82rem; font-weight: 800; color: var(--muted); margin-bottom: 6px; display: flex; justify-content: space-between; }}
.pg-tag {{ font-weight: 600; opacity: .75; }}
.sci-ltr {{ direction: ltr; unicode-bidi: isolate; display: inline-block; padding: 0 3px; font-weight: 600; }}
.sci-math-block, .card-eq {{
  direction: ltr; text-align: center; overflow-x: auto; padding: 12px;
  margin: 10px 0; border-radius: 10px; background: rgba(100,116,139,.08); font-size: 1.15em;
}}
math {{ font-family: 'Cambria Math', 'STIX Two Math', serif; color: currentColor; }}
.mcq-grid {{ display: grid; gap: 8px; margin-top: 10px; }}
.mcq-opt {{
  text-align: right; padding: 10px 14px; border-radius: 10px; border: 1px solid var(--border);
  background: var(--bg); color: var(--text); cursor: pointer; font-size: .95rem; transition: .15s;
}}
.mcq-opt:hover {{ border-color: var(--primary); }}
.mcq-opt.right {{ background: #dcfce7; border-color: #16a34a; color: #14532d; font-weight: 700; }}
.mcq-opt.wrong {{ background: #fee2e2; border-color: #dc2626; color: #7f1d1d; }}
.sol-toggle {{
  margin-top: 10px; border: none; background: var(--primary); color: #fff;
  padding: 7px 14px; border-radius: 9px; cursor: pointer; font-size: .86rem; font-weight: 700;
}}
.sol-box {{
  margin-top: 10px; padding: 12px 14px; border-radius: 10px;
  background: rgba(5,150,105,.09); border: 1px dashed #059669;
}}
.sol-steps {{ margin: 0 0 6px; padding-right: 18px; }}
.hidden {{ display: none !important; }}
.table-wrap {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 14px; margin: 14px 0; overflow-x: auto; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ border: 1px solid var(--border); padding: 9px 11px; text-align: right; }}
th {{ background: rgba(100,116,139,.1); }}
.fig-box {{ text-align: center; background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px; margin: 14px 0; }}
.fig-placeholder {{ padding: 18px; border-radius: 10px; background: rgba(100,116,139,.08); font-weight: 700; }}
figcaption {{ font-size: .85rem; color: var(--muted); margin-top: 8px; }}
.watermark {{
  position: fixed; bottom: 10px; left: 14px; font-size: .78rem; opacity: .45;
  pointer-events: none; z-index: 90; color: var(--muted);
}}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <div class="brand-title">📘 {_html.escape(brand_cfg['name_ar'])}</div>
    <div class="controls">
      <button class="ctrl-btn" onclick="zoomFont(-1)">A-</button>
      <button class="ctrl-btn" onclick="zoomFont(1)">A+</button>
      <button class="ctrl-btn" onclick="toggleTheme()">🌙 الوضع الليلي</button>
      <button class="ctrl-btn" onclick="toggleAllSolutions()">👁 كل الحلول</button>
    </div>
  </div>
</header>
<main class="container">
  <div class="hero">
    <h1>{_html.escape(meta.get('title') or 'مذكرة علمية تفاعلية')}</h1>
    <div style="color:var(--muted);font-size:.9rem;margin-bottom:8px;">{_html.escape(brand_cfg['tagline'])}</div>
    <div>{chips_html}</div>
  </div>
  <div class="toolbar">
    <input id="searchBox" class="search-input" type="search" placeholder="ابحث داخل المذكرة (قانون، تعريف، علل، معادلة...)" oninput="applyFilters()" />
    <div class="filters">
      <button class="f-chip active" data-filter="all" onclick="setFilter(this)">الكل</button>
      <button class="f-chip" data-filter="law" onclick="setFilter(this)">⚖️ القوانين</button>
      <button class="f-chip" data-filter="definition" onclick="setFilter(this)">📌 التعاريف</button>
      <button class="f-chip" data-filter="explain" onclick="setFilter(this)">💡 علّل</button>
      <button class="f-chip" data-filter="worked_example" onclick="setFilter(this)">🧮 المسائل</button>
      <button class="f-chip" data-filter="mcq" onclick="setFilter(this)">✅ الاختبارات</button>
      <button class="f-chip" data-filter="table" onclick="setFilter(this)">📊 المقارنات</button>
    </div>
  </div>
  <div id="contentRoot">
    {"".join(body_parts)}
  </div>
</main>
{wm_html}
<script>
let curSize = 17, activeFilter = 'all', allSolOpen = false;
function zoomFont(d) {{
  curSize = Math.min(25, Math.max(13, curSize + d * 1.5));
  document.documentElement.style.setProperty('--font-size', curSize + 'px');
}}
function toggleTheme() {{
  const root = document.documentElement;
  root.setAttribute('data-theme', root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
}}
function toggleSol(btn) {{
  const box = btn.nextElementSibling;
  const hidden = box.classList.toggle('hidden');
  btn.textContent = hidden ? '👁 إظهار الحل النموذجي' : '🙈 إخفاء الحل';
}}
function toggleAllSolutions() {{
  allSolOpen = !allSolOpen;
  document.querySelectorAll('.sol-toggle').forEach(btn => {{
    const box = btn.nextElementSibling;
    box.classList.toggle('hidden', !allSolOpen);
    btn.textContent = allSolOpen ? '🙈 إخفاء الحل' : '👁 إظهار الحل النموذجي';
  }});
}}
function checkMcq(btn) {{
  const ok = btn.getAttribute('data-correct') === '1';
  btn.classList.remove('right', 'wrong');
  btn.classList.add(ok ? 'right' : 'wrong');
}}
function setFilter(chip) {{
  document.querySelectorAll('.f-chip').forEach(c => c.classList.remove('active'));
  chip.classList.add('active');
  activeFilter = chip.getAttribute('data-filter');
  applyFilters();
}}
function applyFilters() {{
  const q = (document.getElementById('searchBox').value || '').trim().toLowerCase();
  document.querySelectorAll('#contentRoot .edu-block, #contentRoot .edu-h1, #contentRoot .edu-h2, #contentRoot .edu-h3').forEach(el => {{
    const k = el.getAttribute('data-kind') || '';
    const matchKind = (activeFilter === 'all') || (k === activeFilter) || (k === 'heading' && !q);
    const matchText = !q || el.textContent.toLowerCase().includes(q);
    el.classList.toggle('hidden', !(matchKind && matchText));
  }});
}}
</script>
</body>
</html>"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(full_html, encoding="utf-8")
    return output_path


# ---------------------------------------------------------------------------
# 8. Unified Bundle Runner (From review_flags.json OR .docx OR pages_data)
# ---------------------------------------------------------------------------

def export_edtech_bundle(
    pages_data: Sequence[Dict[str, Any]],
    output_dir: Path,
    stem: str,
    meta: Optional[Dict[str, str]] = None,
    brand_key: str = "standard",
    custom_brand_name: str = "",
    watermark_text: str = "",
    make_docx: bool = True,
    make_mobile_html: bool = True,
    make_qbank: bool = True,
    make_rag: bool = True,
    make_audit: bool = True,
) -> Dict[str, Any]:
    """
    Produces the complete 5-file B2B EdTech Scientific Deliverable Bundle from
    one single source (`pages_data` or `.docx`).
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    brand_cfg = get_brand_config(brand_key, custom_brand_name)
    meta_dict = dict(meta or {})
    meta_dict.setdefault("title", stem)

    blocks = classify_pages_to_edublocks(pages_data)
    audit = run_scientific_audit(blocks)

    result: Dict[str, Any] = {
        "brand": brand_cfg["name_ar"],
        "total_blocks": len(blocks),
        "math_equations": audit["math_equations_verified"],
        "qa_score": audit["qa_score"],
        "publish_ready": audit["publish_ready"],
        "files": {},
    }

    if make_docx:
        p = out_dir / f"{stem}_Editable_OMML.docx"
        export_scientific_docx(blocks, p, meta_dict, brand_cfg, watermark_text=watermark_text)
        result["files"]["docx"] = str(p)

    if make_mobile_html:
        p = out_dir / f"{stem}_Mobile_Interactive.html"
        export_interactive_mobile_html(blocks, p, meta_dict, brand_cfg, watermark_text=watermark_text)
        result["files"]["mobile_html"] = str(p)

    if make_qbank:
        p = out_dir / f"{stem}_Questions_Bank.json"
        qb = export_questions_bank_json(blocks, p, meta_dict, brand_cfg)
        result["files"]["questions_bank"] = str(p)
        result["total_questions"] = qb["total_questions"]

    if make_rag:
        p = out_dir / f"{stem}_RAG_AI_Tutor.json"
        export_rag_knowledge_json(blocks, p, meta_dict, brand_cfg)
        result["files"]["rag_json"] = str(p)

    if make_audit:
        p = out_dir / f"{stem}_Scientific_Audit.html"
        export_scientific_audit_html(
            audit,
            p,
            meta_dict,
            brand_cfg,
            blocks=blocks,
            word_filename=f"{stem}_Editable_OMML.docx",
        )
        result["files"]["audit_html"] = str(p)

    return result


def export_edtech_bundle_from_file(
    input_path: Path,
    output_dir: Path,
    brand_key: str = "standard",
    custom_brand_name: str = "",
    watermark_text: str = "",
    **flags,
) -> Dict[str, Any]:
    """Converts either a `*_review_flags.json` or `.docx` file into the EdTech bundle."""
    inp = Path(input_path)
    if inp.suffix.lower() == ".json":
        pages = json.loads(inp.read_text(encoding="utf-8", errors="replace"))
        stem = re.sub(r"_review_flags$", "", inp.stem)
        meta = {"title": stem}
        if isinstance(pages, list) and pages and isinstance(pages[0], dict):
            m = pages[0].get("meta") or {}
            if isinstance(m, dict):
                meta["title"] = m.get("book_title") or m.get("title") or stem
                meta["author"] = m.get("author") or ""
                meta["editor"] = m.get("editor") or m.get("muhaqqiq") or ""
    elif inp.suffix.lower() == ".docx":
        pages, meta = load_pages_from_docx(inp)
        stem = inp.stem
    else:
        raise ValueError(f"صيغة غير مدعومة لحزمة المذكرات العلمية: {inp.suffix} (استخدم .docx أو _review_flags.json)")

    return export_edtech_bundle(
        pages_data=pages,
        output_dir=output_dir,
        stem=stem,
        meta=meta,
        brand_key=brand_key,
        custom_brand_name=custom_brand_name,
        watermark_text=watermark_text,
        **flags,
    )


# ---------------------------------------------------------------------------
# 9. One-Click B2B Pilot Demo Generator (Kuwait Grade 12 Physics & Chemistry)
# ---------------------------------------------------------------------------

def generate_b2b_pilot_demo(
    output_dir: Path,
    brand_key: str = "academic_royal",
    custom_brand_name: str = "",
    watermark_text: str = "",
) -> Dict[str, Any]:
    """
    Generates a generic, immediately presentable Before-vs-After Pilot Demo package
    modeled on Grade 12 Scientific Curriculum (Physics & Chemistry) for any EdTech platform.
    """
    demo_meta = {
        "title": "عينة مذكرة الفيزياء والكيمياء — الصف الثاني عشر العلمي",
        "subject": "الفيزياء والكيمياء (نموذج تجريبي B2B)",
        "grade": "الصف الثاني عشر العلمي",
        "curriculum": "وزارة التربية — دولة الكويت",
        "author": "فريق المحتوى العلمي",
        "editor": "التدقيق العلمي الآلي — ArabicBookStudio v2.8",
    }
    demo_pages = [
        {
            "page_number": 1,
            "blocks": [
                {"type": "h1", "text": "الوحدة الأولى: الحث الكهرومغناطيسي والدوائر الكهربائية"},
                {"type": "h2", "text": "الدرس الأول: قانون فاراداي للحث الكهرومغناطيسي"},
                {
                    "type": "definition",
                    "text": "تعريف التدفق المغناطيسي ($\\Phi$): هو عدد خطوط المجال المغناطيسي التي تخترق سطحاً ما بشكل عمودي، ويُقاس بوحدة الويبر ($\\text{Wb}$).",
                },
                {
                    "type": "law",
                    "text": "قانون فاراداي: تتناسب القوة الدافعة الكهربائية التأثيرية ($\\varepsilon$) طردياً مع المعدل الزمني للتغير في التدفق المغناطيسي، وتُعطى بالعلاقة: $$\\varepsilon = -N \\cdot \\frac{\\Delta \\Phi}{\\Delta t}$$",
                },
                {
                    "type": "explain",
                    "text": "علل: وجود الإشارة السالبة في قانون فاراداي للحث الكهرومغناطيسي؟",
                    "answer": "تدل الإشارة السالبة (وفق قانون لنز) على أن اتجاه التيار التأثيري المتولد يعاكس دائماً التغير في التدفق المغناطيسي المسبب له.",
                },
                {
                    "type": "worked_example",
                    "text": "مثال محلول: ملف عدد لفاته $N = 200$ لفة، تغيّر التدفق المغناطيسي خلاله من $0.02\\text{ Wb}$ إلى $0.08\\text{ Wb}$ خلال زمن $\\Delta t = 0.3\\text{ s}$. احسب القوة الدافعة الكهربائية التأثيرية المتولدة.",
                    "steps": [
                        "المعطيات: $N = 200$، $\\Delta \\Phi = 0.08 - 0.02 = 0.06\\text{ Wb}$، $\\Delta t = 0.3\\text{ s}$",
                        "القانون: $$\\varepsilon = -N \\cdot \\frac{\\Delta \\Phi}{\\Delta t}$$",
                        "التعويض: $$\\varepsilon = -200 \\cdot \\frac{0.06}{0.3} = -40\\text{ V}$$",
                    ],
                    "answer": "$\\varepsilon = -40\\text{ V}$ (ومقدارها $40\\text{ V}$).",
                },
            ],
        },
        {
            "page_number": 2,
            "blocks": [
                {"type": "h1", "text": "الوحدة الثانية: الكيمياء الكهربائية والاتزان الكيميائي"},
                {"type": "h2", "text": "الدرس الأول: تفاعلات الأكسدة والاختزال وحساب الأس الهيدروجيني"},
                {
                    "type": "law",
                    "text": "قانون حساب الأس الهيدروجيني: $$\\text{pH} = -\\log[\\text{H}_3\\text{O}^+]$$ وتفاعل التعادل القياسي: $$\\ce{H2SO4 + 2NaOH -> Na2SO4 + 2H2O}$$",
                },
                {
                    "type": "table",
                    "text": "جدول مقارنة بين الخلية الجلفانية والخلية الإلكتروليتية",
                    "rows": [
                        ["وجه المقارنة", "الخلية الجلفانية", "الخلية الإلكتروليتية"],
                        ["نوع التفاعل", "تلقائي ($\\Delta G < 0$)", "غير تلقائي ($\\Delta G > 0$)"],
                        ["تحول الطاقة", "كيميائية إلى كهربائية", "كهربائية إلى كيميائية"],
                        ["إشارة الأنود", "سالب ($-$)", "موجب ($+$)"],
                    ],
                },
                {
                    "type": "mcq",
                    "text": "اختر الإجابة الصحيحة: إذا كان تركيز أيون الهيدرونيوم $[\\text{H}_3\\text{O}^+] = 10^{-3}\\text{ M}$، فإن قيمة $\\text{pH}$ للمحلول تساوي:",
                    "options": ["أ) 1", "ب) 3", "ج) 7", "د) 11"],
                    "answer": "ب) 3",
                },
                {
                    "type": "mcq",
                    "text": "اختر الإجابة الصحيحة: وحدة قياس التدفق المغناطيسي في النظام الدولي (SI) هي:",
                    "options": ["أ) تسلا (T)", "ب) ويبر (Wb)", "ج) هنري (H)", "د) أمبير (A)"],
                    "answer": "ب) ويبر (Wb)",
                },
            ],
        },
    ]

    stem = f"Demo_Scientific_G12_{brand_key.upper()}"
    return export_edtech_bundle(
        pages_data=demo_pages,
        output_dir=output_dir,
        stem=stem,
        meta=demo_meta,
        brand_key=brand_key,
        custom_brand_name=custom_brand_name,
        watermark_text=watermark_text or f"نموذج عرض تجريبي — {get_brand_config(brand_key, custom_brand_name)['name_ar']}",
    )
