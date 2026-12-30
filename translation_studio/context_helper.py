# -*- coding: utf-8 -*-
"""
ArabicBookStudio v2.7.0 — Precision Translation Context, Pass 0 Discourse Map,
Selective Gate-2 Audit, and Smart Candidate Ranking.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable

_STRIP_TAGS_RE = re.compile(r"</?b>|\[\[[A-Za-z0-9_\-]+\]\]", re.I)
_SENT_SPLIT_RE = re.compile(r"(?<=[.؟!؛])\s+")
_AR_COMPLEX_NEG_RE = re.compile(r"\b(?:ليس|ليست|إلا|غير|لا\s+يصح|لا\s+يجوز|إنما)\b")


def extract_tail_sentences(text: str, max_chars: int = 240) -> str:
    """Extracts the last 1-2 clean sentences of a paragraph for read-only sliding context."""
    clean = _STRIP_TAGS_RE.sub(" ", text or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return ""
    if len(clean) <= max_chars:
        return clean
    parts = [p.strip() for p in _SENT_SPLIT_RE.split(clean) if p.strip()]
    if len(parts) >= 2:
        tail = f"{parts[-2]} {parts[-1]}"
        if len(tail) <= max_chars + 60:
            return tail[-max_chars:] if len(tail) > max_chars + 60 else tail
    return clean[-max_chars:].lstrip()


def build_context_block(
    kind: str,
    prev_src: str = "",
    prev_dst: str = "",
    footnote_context: str = "",
    discourse_hint: str = "",
) -> str:
    """Builds a clearly delimited read-only reference context block for the system prompt."""
    lines: list[str] = []
    if discourse_hint:
        lines.append(f"[خريطة الأعلام والضمائر والكتب للكتاب (مرجع للقراءة فقط)]: {discourse_hint}")
    if kind == "footnote" and footnote_context:
        fc = extract_tail_sentences(footnote_context, max_chars=260)
        if fc:
            lines.append(f"[جملة الإحالة في المتن التي ورد فيها هذا الهامش — للفهم فقط ولا تُترجمها]: {fc}")
    elif kind == "body" and prev_src:
        ps = extract_tail_sentences(prev_src, max_chars=220)
        pd = extract_tail_sentences(prev_dst, max_chars=220)
        if ps:
            ctx = f"[نهاية الفقرة السابقة (لضبط الضمائر والأسلوب فقط — يُمنع ترجمتها أو تكرارها)]: {ps}"
            if pd:
                ctx += f" || المقابل المترجم السابق: {pd}"
            lines.append(ctx)
    return ("\n\n" + "\n".join(lines)) if lines else ""


def is_complex_chunk(text: str, status: str = "ready") -> bool:
    """Identifies scholarly/complex chunks that benefit from Selective Gate-2 accuracy auditing."""
    if status == "term_review":
        return True
    t = (text or "").strip()
    if not t:
        return False
    if len(t.split()) >= 120:
        return True
    if any(tok in t for tok in ("﴿", "«", "***", "[[FN_")):
        return True
    if len(_AR_COMPLEX_NEG_RE.findall(t)) >= 2:
        return True
    return False


def rank_translation_candidate(status: str, issues: list, src_len: int, tgt_text: str) -> tuple:
    """Lower tuple = better candidate. Prevents Gate 2 or retries from ever degrading output."""
    status_score = {"ready": 0, "term_review": 1, "fn_missing": 2}.get(status, 3)
    crit_count = sum(1 for i in issues if getattr(i, "severity", "") == "critical")
    total_count = len(issues)
    ratio_pen = abs((len((tgt_text or "").strip()) / max(src_len, 1)) - 1.0)
    return (status_score, crit_count, total_count, round(ratio_pen, 3))


def load_or_build_discourse_map(
    work_dir: Path,
    src_path: str,
    chunks: list[dict],
    caller: Callable,
    api_key: str,
    model: str,
    stop_event: Any = None,
) -> dict:
    """Pass 0: Extracts entities, book titles, and ambiguous coreferences once per book (disk-cached)."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    sig = hashlib.sha1(f"{Path(src_path).name}|{len(chunks)}".encode("utf-8", errors="replace")).hexdigest()[:12]
    map_file = work_dir / f"discourse_map_{sig}.json"
    if map_file.is_file():
        try:
            loaded = json.loads(map_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded:
                return loaded
        except Exception:
            pass

    sample = "\n".join(
        _STRIP_TAGS_RE.sub(" ", str(c.get("text") or "")).strip()
        for c in chunks[:14]
        if c.get("kind") in ("heading", "body")
    )[:5500]
    if not sample.strip():
        return {}

    prompt = (
        "استخرج من مقتطف الكتاب التالي بصيغة JSON صالحة فقط:\n"
        '{"entities": ["أهم الأعلام والكتب المذكورة"], "coreference_notes": ["أهم الضمائر الملتبسة ومرجعها"], "tone": "وصف مقتضب لأسلوب المؤلف"}\n'
        "لا تقترح توحيد مصطلحات المؤلف ولا تكتب أي نص خارج JSON."
    )
    try:
        res = caller(
            api_key=api_key,
            system_prompt=prompt,
            user_text=sample,
            model=model,
            on_status=lambda _m: None,
            stop_event=stop_event,
            max_output_tokens=1024,
        )
        if res.get("ok"):
            raw = (res.get("text") or "").strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I | re.S).strip()
            m_obj = re.search(r"\{[\s\S]*\}", raw)
            if m_obj:
                dmap = json.loads(m_obj.group(0))
                if isinstance(dmap, dict):
                    map_file.write_text(json.dumps(dmap, ensure_ascii=False, indent=2), encoding="utf-8")
                    return dmap
    except Exception:
        pass
    return {}


def format_discourse_hint(dmap: dict, max_chars: int = 750) -> str:
    if not isinstance(dmap, dict) or not dmap:
        return ""
    try:
        s = json.dumps(dmap, ensure_ascii=False)
        return s[:max_chars]
    except Exception:
        return ""
