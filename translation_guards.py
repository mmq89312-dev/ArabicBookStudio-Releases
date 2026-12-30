# -*- coding: utf-8 -*-
"""
ArabicBookStudio - Deterministic Translation Guards (Zero-Token Layer)
Handles: AST/XML Tag Lock, Quote Quarantine, Footnote Brackets,
Smart Numeral Normalization, Semantic Drift & Numeric Guard, Versioned Cache.
"""

from __future__ import annotations
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

BETA_UNLOCK_ALL = True

# Protected tag patterns (AST/XML & Scientific Quarantine)
PROTECTED_TAG_RE = re.compile(
    r"(\[\[(?:FN|Q|REF|EQ|CODE|GRAM|FIG)_[A-Za-z0-9_\-]+\]\]|</?b>|</?strong>)"
)
QUOTE_BLOCK_RE = re.compile(r"(﴿[^﴾]+﴾|«[^»]+»)")
ANY_BRACKET_TAG_RE = re.compile(r"\[\[[^\[\]\r\n]{1,64}\]\]")
HALLUCINATED_ALT_RE = re.compile(r"\{\{\s*(?:or|alt|var)\s*:[^\}\r\n]*\}\}|\{\{[^\{\}\r\n]{1,80}\}\}", re.I)
ARABIC_INDIC_MAP = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
WESTERN_DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# Known LLM system-prompt / refusal leaks that must never pass or be cached
SYSTEM_LEAK_PATTERNS = (
    re.compile(r"يرجى\s+إرسال\s+النص\s+المراد\s+ترجمت", re.I),
    re.compile(r"الرجاء\s+إرسال\s+النص", re.I),
    re.compile(r"أرسل\s+النص\s+المراد\s+ترجمت", re.I),
    re.compile(r"لم\s+يتم\s+تقديم\s+نص\s+للترجمة", re.I),
    re.compile(r"\bplease\s+(?:send|provide|share|paste)\s+the\s+text\s+(?:to\s+translate|you\s+would\s+like)", re.I),
    re.compile(r"\bno\s+text\s+(?:was\s+)?provided\s+(?:to|for)\s+translat", re.I),
    re.compile(r"\bi\s+am\s+ready\s+to\s+translate\b", re.I),
    re.compile(r"ميثاق\s+الأمانة\s+العلمية", re.I),
    re.compile(r"البوابة\s+[23]\s*\(", re.I),
)

# Trailing English function-word / dangling fragment detector for truncated outputs
_EN_DANGLING_END_RE = re.compile(
    r"(?:[\u2014\u2013\-]\s*(?:even\s+)?(?:a|an|the|to|of|in|for|with|by|and|or|but|that|which|who)"
    r"|\b(?:the|a|an|of|to|in|into|onto|with|without|from|for|by|and|or|but|nor|that|which|who|whom|whose|because|although|unless|until|while|whereas|whether|between|among|through|during|before|after|under|over|about)\s*)$",
    re.I,
)
_AR_WORD_RE = re.compile(r"[\u0621-\u064A]{2,}")
_QURAN_QUOTE_RE = re.compile(r"﴿[^﴾]+﴾")

# Negation / condition markers for zero-token semantic drift heuristic
AR_NEGATIONS = ("لا ", "لم ", "لن ", "ليس ", "ليست ", "غير ", "دون ", "إلا ")
EN_NEGATIONS = (" not ", " no ", " never ", " neither ", " nor ", " without ", " except ", " unless ")
NUMBER_UNIT_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:\s?(?:%|km|m|cm|mm|kg|g|mg|s|ms|Hz|V|A|W|°C|K|mol))?\b")

BLOCKING_ISSUE_CODES = frozenset({
    "FN_MISSING",
    "TAG_MISSING",
    "TAG_LEAK",
    "TAG_DUP",
    "SYSTEM_LEAK",
    "TRUNCATED",
    "UNTRANSLATED_AR",
})


@dataclass
class AuditIssue:
    severity: str          # "critical" | "warning" | "info"
    code: str              # "TAG_MISSING" | "TAG_LEAK" | "TAG_DUP" | "SYSTEM_LEAK" | "TRUNCATED" | "UNTRANSLATED_AR" | "SEMANTIC_DRIFT" | "NUM_MISMATCH" | "FN_MISSING" | "TERM_VARIATION"
    chunk_id: str
    message: str
    source_excerpt: str = ""
    target_excerpt: str = ""


class TagAndQuoteLocker:
    """Locks AST/XML tags and optionally quarantines Quranic/reference quotes before LLM calls."""

    def __init__(self) -> None:
        self.last_duplicates: List[str] = []

    def lock(self, text: str, quarantine_quotes: bool = True) -> Tuple[str, Dict[str, str]]:
        vault: Dict[str, str] = {}
        counter = 0

        def _store(match: re.Match, prefix: str) -> str:
            nonlocal counter
            token = f"[[LOCK_{prefix}_{counter}]]"
            vault[token] = match.group(0)
            counter += 1
            return token

        locked = PROTECTED_TAG_RE.sub(lambda m: _store(m, "TAG"), text)
        if quarantine_quotes:
            locked = QUOTE_BLOCK_RE.sub(lambda m: _store(m, "QUT"), locked)
        return locked, vault

    def unlock_with_report(self, text: str, vault: Dict[str, str]) -> Tuple[str, List[str], List[str]]:
        missing: List[str] = []
        duplicates: List[str] = []
        restored = text
        for token, original in vault.items():
            cnt = restored.count(token)
            if cnt == 0:
                missing.append(f"{token} ({original})")
            else:
                if cnt > 1:
                    duplicates.append(f"{token} x{cnt} ({original})")
                restored = restored.replace(token, original, 1)
        self.last_duplicates = duplicates
        return restored, missing, duplicates

    def unlock(self, text: str, vault: Dict[str, str]) -> Tuple[str, List[str]]:
        restored, missing, _duplicates = self.unlock_with_report(text, vault)
        return restored, missing


def detect_leaked_tags(target_text: str, source_text: str = "") -> List[str]:
    """Finds leaked/hallucinated [[...]] or {{or:...}} markers not present in source_text."""
    leaks: List[str] = []
    src_brackets = set(ANY_BRACKET_TAG_RE.findall(source_text or ""))
    for m in ANY_BRACKET_TAG_RE.findall(target_text or ""):
        if m not in src_brackets or "LOCK" in m.upper() or "LCK" in m.upper() or "GLOSS" in m.upper():
            if m not in leaks:
                leaks.append(m)
    src_curly = set(HALLUCINATED_ALT_RE.findall(source_text or ""))
    for m in HALLUCINATED_ALT_RE.findall(target_text or ""):
        if m not in src_curly and m not in leaks:
            leaks.append(m)
    return leaks


def detect_system_prompt_leak(target_text: str) -> Optional[str]:
    """Returns matched system-leak excerpt if LLM leaked instructions or asked for input."""
    t = (target_text or "").strip()
    if not t:
        return None
    for rx in SYSTEM_LEAK_PATTERNS:
        m = rx.search(t)
        if m:
            return m.group(0)
    return None


def is_cacheable_status(status: str) -> bool:
    """Only non-critical outputs may be persisted to translation cache."""
    return str(status or "").strip().lower() not in ("fn_missing", "failed", "error", "blocked")


def normalize_footnote_brackets(text: str) -> str:
    """Unifies conflicting footnote brackets in body & footnotes into clean (n)."""
    # Fix doubled/conflicting brackets like ((1)), [(1)], ([1]), [1] -> (1) when numeric
    text = re.sub(r"[\(\[\{]{2,}\s*([0-9٠-٩]+)\s*[\)\]\}]{2,}", r"(\1)", text)
    text = re.sub(r"\[\s*([0-9٠-٩]+)\s*\]", r"(\1)", text)
    return text


def normalize_numerals_smart(
    text: str,
    direction: str,
    keep_western_in_arabic: bool = False,
) -> str:
    """
    Bidirectional numeral normalization (٠-٩ <-> 0-9) while strictly excluding
    protected tags ([[EQ_...]], [[CODE_...]], [[FIG_...]], [[REF_...]]).
    """
    parts = PROTECTED_TAG_RE.split(text)
    out: List[str] = []
    for part in parts:
        if not part:
            continue
        if PROTECTED_TAG_RE.fullmatch(part):
            out.append(part)  # Never touch protected tags
            continue
        if direction == "ar->en":
            out.append(part.translate(WESTERN_DIGIT_MAP))
        elif direction == "en->ar":
            if keep_western_in_arabic:
                out.append(part.translate(WESTERN_DIGIT_MAP))
            else:
                out.append(part.translate(ARABIC_INDIC_MAP))
        else:
            out.append(part)
    return "".join(out)


def run_zero_token_guards(
    chunk_id: str,
    source_text: str,
    target_text: str,
    missing_locks: List[str],
    direction: str,
    duplicate_locks: Optional[List[str]] = None,
) -> Tuple[str, List[AuditIssue]]:
    """
    Runs deterministic zero-token checks:
    1) Missing / duplicated locked tags & footnotes
    2) Leaked/hallucinated [[...]] or {{or:...}} markup
    3) System prompt / refusal leaks
    4) Critical truncation & incomplete trailing fragment detection
    5) Untranslated Arabic leaks in ar->en
    6) Numeric & unit consistency guard
    7) Semantic drift heuristic (negation polarity / length anomaly)
    Returns: (readiness_status, issues) -> "ready" | "term_review" | "fn_missing"
    """
    issues: List[AuditIssue] = []
    src_clean = (source_text or "").strip()
    tgt_clean = (target_text or "").strip()

    # 1. Missing tags or footnotes
    for m in (missing_locks or []):
        code = "FN_MISSING" if "FN_" in m else "TAG_MISSING"
        issues.append(AuditIssue("critical", code, chunk_id, f"فقدان وسم محمي أثناء الترجمة: {m}", src_clean[:120], tgt_clean[:120]))

    # 1b. Duplicated lock tokens
    for d in (duplicate_locks or []):
        issues.append(AuditIssue("critical", "TAG_DUP", chunk_id, f"تكرار وسم حماية أثناء الاستعادة: {d}", src_clean[:120], tgt_clean[:120]))

    # 2. Leaked / hallucinated markup ([[...]] or {{or:...}})
    leaked = detect_leaked_tags(tgt_clean, src_clean)
    if leaked:
        issues.append(
            AuditIssue(
                "critical",
                "TAG_LEAK",
                chunk_id,
                f"تسرّب أو هلوسة وسوم داخلية في النص المترجم: {', '.join(leaked[:6])}",
                src_clean[:120],
                tgt_clean[:120],
            )
        )

    # 3. System prompt / refusal leaks
    sys_leak = detect_system_prompt_leak(tgt_clean)
    if sys_leak:
        issues.append(
            AuditIssue(
                "critical",
                "SYSTEM_LEAK",
                chunk_id,
                f"تسرّب رسالة نظام أو رفض من النموذج: «{sys_leak}»",
                src_clean[:120],
                tgt_clean[:120],
            )
        )

    # 4. Critical Truncation Guard
    src_len = max(len(src_clean), 1)
    tgt_len = len(tgt_clean)
    ratio = tgt_len / src_len
    src_words = len(src_clean.split())
    tgt_words = len(tgt_clean.split())

    is_truncated = False
    trunc_reason = ""
    if src_clean and not tgt_clean:
        is_truncated = True
        trunc_reason = "مخرج فارغ بالكامل."
    elif src_len >= 50 and ratio < 0.35:
        is_truncated = True
        trunc_reason = f"انقطاع حاد في طول الترجمة (النسبة {ratio:.2f}، {tgt_len}/{src_len} حرف)."
    elif src_words >= 12 and tgt_words < max(4, int(src_words * 0.28)):
        is_truncated = True
        trunc_reason = f"عدد كلمات المخرج ناقص بشدة ({tgt_words} مقابل {src_words} كلمة في الأصل)."
    elif direction == "ar->en" and src_words >= 6 and _EN_DANGLING_END_RE.search(tgt_clean):
        is_truncated = True
        trunc_reason = f"الجملة تنتهي بشكل مقطوع غير مكتمل: «...{tgt_clean[-35:]}»"

    if is_truncated:
        issues.append(
            AuditIssue(
                "critical",
                "TRUNCATED",
                chunk_id,
                f"ترجمة مبتورة/ناقصة: {trunc_reason}",
                src_clean[:120],
                tgt_clean[:120],
            )
        )

    # 5. Untranslated Arabic leak guard (for ar->en)
    if direction == "ar->en" and tgt_clean:
        tgt_no_quotes = _QURAN_QUOTE_RE.sub(" ", PROTECTED_TAG_RE.sub(" ", tgt_clean))
        tgt_no_quotes = QUOTE_BLOCK_RE.sub(" ", tgt_no_quotes)
        ar_words = _AR_WORD_RE.findall(tgt_no_quotes)
        en_words = re.findall(r"[A-Za-z]{2,}", tgt_no_quotes)
        if len(ar_words) >= 5 and (len(en_words) == 0 or len(ar_words) / max(len(ar_words) + len(en_words), 1) > 0.25):
            issues.append(
                AuditIssue(
                    "critical",
                    "UNTRANSLATED_AR",
                    chunk_id,
                    f"بقاء نص عربي غير مترجم في مخرج إنجليزي ({len(ar_words)} كلمة عربية): {' '.join(ar_words[:6])}",
                    src_clean[:120],
                    tgt_clean[:120],
                )
            )

    # 6. Numeric & Unit Guard (normalized to Western digits for comparison)
    src_nums = sorted(NUMBER_UNIT_RE.findall(src_clean.translate(WESTERN_DIGIT_MAP)))
    tgt_nums = sorted(NUMBER_UNIT_RE.findall(tgt_clean.translate(WESTERN_DIGIT_MAP)))
    if src_nums != tgt_nums:
        issues.append(
            AuditIssue(
                "warning",
                "NUM_MISMATCH",
                chunk_id,
                f"تباين في الأرقام/الوحدات: الأصل {src_nums} مقابل المترجم {tgt_nums}",
                src_clean[:120],
                tgt_clean[:120],
            )
        )

    # 7. Semantic Drift Heuristic (length warning & negation polarity)
    if not is_truncated and (ratio < 0.45 or ratio > 2.8) and src_len >= 30:
        issues.append(
            AuditIssue(
                "warning",
                "SEMANTIC_DRIFT",
                chunk_id,
                f"نسبة طول غير معتادة ({ratio:.2f}) قد تشير إلى حذف أو شرح زائد.",
                src_clean[:120],
                tgt_clean[:120],
            )
        )

    if direction == "ar->en":
        src_neg = sum(src_clean.count(w) for w in AR_NEGATIONS)
        tgt_neg = sum(f" {tgt_clean.lower()} ".count(w) for w in EN_NEGATIONS)
    else:
        src_neg = sum(f" {src_clean.lower()} ".count(w) for w in EN_NEGATIONS)
        tgt_neg = sum(tgt_clean.count(w) for w in AR_NEGATIONS)

    if (src_neg > 0 and tgt_neg == 0) or (src_neg == 0 and tgt_neg >= 2):
        issues.append(
            AuditIssue(
                "warning",
                "SEMANTIC_DRIFT",
                chunk_id,
                f"احتمال انقلاب في النفي/الاستثناء (الأصل: {src_neg}، المترجم: {tgt_neg}).",
                src_clean[:120],
                tgt_clean[:120],
            )
        )

    # Determine readiness status
    if any(i.code in BLOCKING_ISSUE_CODES for i in issues):
        return "fn_missing", issues
    if issues:
        return "term_review", issues
    return "ready", issues


class VersionedCache:
    """
    Cache isolated from rebuilds, keyed by:
    (chunk_id + direction + profile_hash + glossary_version + gate_level + assets_hash).
    """

    def __init__(self, cache_path: Path):
        self.cache_path = cache_path
        self.data: Dict[str, dict] = {}
        if cache_path.exists():
            try:
                self.data = json.loads(cache_path.read_text(encoding="utf-8"))
            except Exception:
                self.data = {}

    @staticmethod
    def build_key(
        chunk_id: str,
        text: str,
        direction: str,
        profile_hash: str,
        glossary_version: str,
        gate_level: str,
        assets_hash: str = "none",
    ) -> str:
        raw = f"{chunk_id}|{direction}|{profile_hash}|{glossary_version}|{gate_level}|{assets_hash}|{text}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Optional[dict]:
        return self.data.get(key)

    def set(self, key: str, value: dict) -> None:
        self.data[key] = value
        self.save()

    def delete(self, key: str) -> bool:
        if key in self.data:
            del self.data[key]
            self.save()
            return True
        return False

    def save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")