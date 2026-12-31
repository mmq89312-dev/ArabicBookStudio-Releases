# -*- coding: utf-8 -*-
"""
ArabicBookStudio - Translation Engine v2.0 (Multi-Gate, Zero-Unification Integrity)
"""

from __future__ import annotations
import hashlib
import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from translation_guards import (
    AuditIssue,
    BETA_UNLOCK_ALL,
    TagAndQuoteLocker,
    VersionedCache,
    is_cacheable_status,
    normalize_footnote_brackets,
    normalize_numerals_smart,
    run_zero_token_guards,
)
from symbol_font_decoder import predecode_arabic_honorifics

# ---------------------------------------------------------------------------
# 1. Domain Umbrellas & Strict Scientific Integrity System Prompt
# ---------------------------------------------------------------------------

GLOBAL_INTEGRITY_PROMPT = """
أنت مترجم علمي ومدقق لغوي محترف. التزم حرفياً بميثاق الأمانة العلمية التالي:
1. أسلوب طبيعي وسلس في اللغة الهدف دون حرفية جامدة.
2. يُحظر تماماً إضافة أي شرح، أو تعليق، أو تحليل، أو مقدمة، أو تذييل، أو بدائل ترجمة بين أقواس غير موجودة في الأصل.
3. يُحظر تماماً حذف أو تخفيف أو تصحيح أي معلومة أو دعوى أو رواية حتى لو بدت خاطئة أو ضعيفة؛ العهدة على المؤلف.
4. يُحظر التوحيد القسري للمصطلحات: إذا عبّر المؤلف عن المعنى الواحد بتعبيرَين مختلفَين، انقل كل تعبير بما يطابق صيغته في موضعه ولا تدمجهما.
5. التزم بصيغ الترضّي والترحّم والصلاة والألقاب كما وردت في كل نص على حدة دون توحيد قسري أو استبدال من خارج النص.
6. ترجم النص كاملاً حتى آخر كلمة دون بتر أو اختصار، ولا تخترع أي وسوم [[...]] أو {{...}} من عندك.
""".strip()


def _build_lock_instruction(vault: Dict[str, str]) -> str:
    if not vault:
        return "لا توجد وسوم حماية في هذا المقطع؛ لا تُدرج أي وسوم [[...]] أو {{...}} في المخرج."
    tokens = ", ".join(sorted(vault.keys()))
    return (
        f"حافظ حرفياً على وسوم الحماية الموجودة في هذا المقطع فقط ({tokens}) مرة واحدة لكل وسم "
        "دون حذف أو تكرار أو تعديل أو اختراع وسوم إضافية."
    )


def _compute_dynamic_max_tokens(text: str) -> int:
    # Generous output budget so Arabic->English expansion never truncates
    return max(2048, min(8192, int(len(text or "") * 2.5) + 1024))


def _candidate_rank(status: str, issues: List[AuditIssue], src_len: int, tgt_text: str) -> tuple:
    status_score = {"ready": 0, "term_review": 1, "fn_missing": 2}.get(status, 3)
    crit_count = sum(1 for i in issues if i.severity == "critical")
    total_count = len(issues)
    ratio_pen = abs((len((tgt_text or "").strip()) / max(src_len, 1)) - 1.0)
    return (status_score, crit_count, total_count, round(ratio_pen, 3))

DOMAIN_PROMPTS: Dict[str, str] = {
    "religious_philosophy_lit": (
        "التخصص: العلوم الدينية والفلسفية والأدبية (عقيدة، كلام، أصول فقه، فقه، منطق، بلاغة، نحو، صرف، أدب). "
        "ميّز بدقة بين قول الخصم، وإيراد المؤلف، والجواب، والاستطراد، والتزم بمرجع الضمائر الوارد في خريطة الخطاب."
    ),
    "natural_math_sciences": (
        "التخصص: العلوم الطبيعية والرياضية (فيزياء، رياضيات، كيمياء، أحياء، جيولوجيا، فلك، منطق علمي). "
        "حافظ على دقة الوحدات والرموز والمعادلات والعلاقات السببية دون أي تصرّف."
    ),
    "psychology_behavior": (
        "التخصص: علم النفس والسلوك (سيكولوجيا، علم نفس عام/سريري، لغة الجسد، تحليل سلوكي). "
        "انقل الفروق الدقيقة بين الحالات النفسية والانفعالية والسلوكية بأمانة."
    ),
    "tech_computing": (
        "التخصص: التكنولوجيا والحوسبة (برمجة، ذكاء اصطناعي، شبكات وأمن، تصميم، أنظمة). "
        "حافظ على أسماء البروتوكولات والأوامر والأكواد والمصطلحات التقنية الدقيقة."
    ),
}


@dataclass
class TranslationConfig:
    direction: str = "ar->en"                  # "ar->en" | "en->ar"
    primary_domain: str = "religious_philosophy_lit"
    secondary_domain: Optional[str] = None     # Max 2 domains (Multi-Domain Mix)
    page_start: Optional[int] = None
    page_end: Optional[int] = None
    calibration_mode: bool = True              # Run 3-5 chunks first
    calibration_chunks: int = 4
    enable_gate2_audit: bool = True
    enable_gate3_selective_polish: bool = True
    keep_western_numerals_in_ar: bool = False  # Auto-enabled for tech/science presets
    resume_on_quota_exhausted: bool = True     # Default True for range & full book
    daily_token_budget: int = 250_000
    initial_batch_size: int = 6
    assets_hash: str = "none"
    glossary_version: str = "v1"

    def profile_hash(self) -> str:
        raw = f"{self.primary_domain}|{self.secondary_domain}|{self.keep_western_numerals_in_ar}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()[:10]


@dataclass
class TextChunk:
    chunk_id: str
    page_number: int
    text: str
    is_footnote: bool = False


class QuotaExhaustedError(Exception):
    """Raised when daily quota or API 429/503 retries are exhausted (safe resume trigger)."""


class TranslationEngineV2:
    """
    Provider-agnostic engine. Pass `llm_caller(prompt: str, max_tokens: int) -> Tuple[str, int]`
    returning (response_text, tokens_used) for Gemini or Claude BYOK.
    """

    def __init__(
        self,
        work_dir: Path,
        config: TranslationConfig,
        llm_caller: Callable[[str, int], Tuple[str, int]],
        glossary: Optional[Dict[str, str]] = None,
    ):
        self.work_dir = work_dir
        self.config = config
        self.llm_caller = llm_caller
        self.glossary = glossary or {}
        self.locker = TagAndQuoteLocker()
        self.body_cache = VersionedCache(work_dir / "cache_body.json")
        self.fn_cache = VersionedCache(work_dir / "cache_footnotes.json")
        self.discourse_map_path = work_dir / "book_discourse_map.json"
        self.tokens_used_session = 0
        self.audit_log: List[AuditIssue] = []

        # Auto-keep Western numerals in Arabic for Tech/Science if not explicitly forced
        if self.config.primary_domain in ("tech_computing", "natural_math_sciences"):
            self.config.keep_western_numerals_in_ar = True

    # ------------------------------------------------------------------
    # Adaptive Retry & Backoff (429 / 503)
    # ------------------------------------------------------------------
    def _call_llm_with_backoff(self, prompt: str, max_tokens: int = 4096, max_retries: int = 5) -> str:
        if self.tokens_used_session >= self.config.daily_token_budget:
            raise QuotaExhaustedError("تم بلوغ السقف اليومي المحدد للتوكنز.")

        delay = 2.0
        for attempt in range(max_retries):
            try:
                text, used = self.llm_caller(prompt, max_tokens)
                self.tokens_used_session += used
                return text
            except Exception as exc:
                err = str(exc)
                if "429" in err or "503" in err or "quota" in err.lower():
                    if attempt == max_retries - 1:
                        raise QuotaExhaustedError(f"توقف آمن بعد نفاد محاولات 429/503: {err}") from exc
                    jitter = random.uniform(0.3, 1.2)
                    time.sleep(delay + jitter)
                    delay = min(delay * 2.0, 30.0)
                else:
                    raise

        raise QuotaExhaustedError("فشل الاتصال بالمزود.")

    # ------------------------------------------------------------------
    # Dry-Run Quota Estimator (Cache-Aware)
    # ------------------------------------------------------------------
    def estimate_tokens(self, chunks: List[TextChunk]) -> Dict[str, int]:
        scoped = self._filter_scope(chunks)
        uncached_chars = 0
        cached_count = 0
        for ch in scoped:
            cache = self.fn_cache if ch.is_footnote else self.body_cache
            key = self._chunk_cache_key(ch)
            if cache.get(key):
                cached_count += 1
            else:
                uncached_chars += len(ch.text)

        # Conservative estimate: ~1 token per 2.5 chars + Pass 0 + Gate 2 multiplier
        base_tokens = int(uncached_chars / 2.5)
        multiplier = 1.0 + (0.25 if not self.discourse_map_path.exists() else 0.0)
        if self.config.enable_gate2_audit:
            multiplier += 0.9
        if self.config.enable_gate3_selective_polish:
            multiplier += 0.25

        estimated = int(base_tokens * multiplier)
        remaining = max(self.config.daily_token_budget - self.tokens_used_session, 0)
        return {
            "total_chunks": len(scoped),
            "cached_chunks": cached_count,
            "uncached_chunks": len(scoped) - cached_count,
            "estimated_tokens": estimated,
            "remaining_budget": remaining,
            "fits_in_budget": int(estimated <= remaining),
        }

    # ------------------------------------------------------------------
    # Pass 0: Discourse & Coreference Map (Scoped during Calibration)
    # ------------------------------------------------------------------
    def build_discourse_map(self, chunks: List[TextChunk], is_calibration: bool) -> dict:
        if not is_calibration and self.discourse_map_path.exists():
            return json.loads(self.discourse_map_path.read_text(encoding="utf-8"))

        sample_text = "\n".join(f"[p.{c.page_number}] {c.text}" for c in chunks[: (self.config.calibration_chunks if is_calibration else 120)])
        prompt = (
            "اقرأ النص التالي واستخرج بصيغة JSON فقط:\n"
            "1) coreference_map: أهم الضمائر الملتبسة ومرجعها.\n"
            "2) entities: الأعلام والكتب المذكورة.\n"
            "3) argument_structure: التمييز بين قول الخصم ورد المؤلف إن وُجد.\n"
            "لا تقترح توحيد مصطلحات المؤلف ولا تغيّر صيغ الترضّي.\n\n"
            f"{sample_text[:18000]}"
        )
        raw = self._call_llm_with_backoff(prompt, max_tokens=2048)
        try:
            dmap = json.loads(raw.strip().strip("```json").strip("```"))
        except Exception:
            dmap = {"raw_notes": raw[:2000]}

        if not is_calibration:
            self.discourse_map_path.parent.mkdir(parents=True, exist_ok=True)
            self.discourse_map_path.write_text(json.dumps(dmap, ensure_ascii=False, indent=2), encoding="utf-8")
        return dmap

    # ------------------------------------------------------------------
    # Multi-Gate Single Chunk Pipeline (Gate 1 -> Gate 2 -> Guard -> Gate 3)
    # ------------------------------------------------------------------
    def _evaluate_candidate(
        self,
        chunk_id: str,
        clean_src: str,
        raw_out: str,
        vault: Dict[str, str],
    ) -> Tuple[str, str, List[AuditIssue]]:
        restored, missing_locks, dup_locks = self.locker.unlock_with_report((raw_out or "").strip(), vault)
        restored = normalize_footnote_brackets(restored)
        restored = normalize_numerals_smart(
            restored,
            direction=self.config.direction,
            keep_western_in_arabic=self.config.keep_western_numerals_in_ar,
        )
        status, issues = run_zero_token_guards(
            chunk_id,
            clean_src,
            restored,
            missing_locks,
            self.config.direction,
            duplicate_locks=dup_locks,
        )
        return restored, status, issues

    def _process_chunk(self, chunk: TextChunk, dmap: dict) -> dict:
        clean_src = predecode_arabic_honorifics(chunk.text) if self.config.direction == "ar->en" else chunk.text
        cache = self.fn_cache if chunk.is_footnote else self.body_cache
        key = self._chunk_cache_key(TextChunk(chunk.chunk_id, chunk.page_number, clean_src, chunk.is_footnote))
        hit = cache.get(key)
        if hit:
            cached_status = hit.get("status", "ready")
            cached_text = str(hit.get("translated") or "")
            recheck_status, _recheck_issues = run_zero_token_guards(
                chunk.chunk_id, clean_src, cached_text, [], self.config.direction
            )
            if is_cacheable_status(cached_status) and is_cacheable_status(recheck_status):
                return hit
            # Evict poisoned/truncated/leaked cache entry
            cache.delete(key)

        locked_src, vault = self.locker.lock(clean_src, quarantine_quotes=True)
        lock_rule = _build_lock_instruction(vault)
        dyn_max_tokens = _compute_dynamic_max_tokens(locked_src)
        domain_note = DOMAIN_PROMPTS[self.config.primary_domain]
        if self.config.secondary_domain and self.config.secondary_domain in DOMAIN_PROMPTS:
            domain_note += "\nتخصص ثانوي (Chunk Routing): " + DOMAIN_PROMPTS[self.config.secondary_domain]

        glossary_hint = json.dumps(self.glossary, ensure_ascii=False) if self.glossary else "{}"
        dmap_hint = json.dumps(dmap, ensure_ascii=False)[:1500]

        # Gate 1: Draft
        gate1_prompt = (
            f"{GLOBAL_INTEGRITY_PROMPT}\n{lock_rule}\n{domain_note}\n"
            f"الاتجاه: {self.config.direction}\n"
            f"خريطة الخطاب والضمائر: {dmap_hint}\n"
            f"مرجع اختياري للمفردات النادرة (دون توحيد قسري): {glossary_hint}\n\n"
            f"ترجم النص التالي كاملاً فقط دون أي مقدمات:\n{locked_src}"
        )
        draft = self._call_llm_with_backoff(gate1_prompt, max_tokens=dyn_max_tokens)
        best_raw = draft
        best_restored, best_status, best_issues = self._evaluate_candidate(chunk.chunk_id, clean_src, draft, vault)
        best_rank = _candidate_rank(best_status, best_issues, len(clean_src), best_restored)

        # Gate 2: Term / Reference / Coreference Audit (keep better candidate)
        if self.config.enable_gate2_audit:
            gate2_prompt = (
                f"{GLOBAL_INTEGRITY_PROMPT}\n{lock_rule}\n"
                "البوابة 2 (تدقيق مصطلحي ومرجعي وإسنادي فقط): قارن الترجمة بالأصل، صحّح فقط خطأ المعنى أو الضمير أو أي بتر. "
                "لا تضف شرحاً، لا تحذف معلومة، لا توحّد تعبيرات المؤلف المختلفة.\n"
                f"الأصل:\n{locked_src}\n\nالترجمة:\n{draft}\n\nأعد النص المدقق كاملاً فقط:"
            )
            revised = self._call_llm_with_backoff(gate2_prompt, max_tokens=dyn_max_tokens)
            cand_restored, cand_status, cand_issues = self._evaluate_candidate(chunk.chunk_id, clean_src, revised, vault)
            cand_rank = _candidate_rank(cand_status, cand_issues, len(clean_src), cand_restored)
            if cand_rank <= best_rank:
                best_raw = revised
                best_restored, best_status, best_issues, best_rank = cand_restored, cand_status, cand_issues, cand_rank

        # Gate 3: Selective Polish / Retry ONLY if flagged (keep better candidate)
        if best_status != "ready" and self.config.enable_gate3_selective_polish:
            issue_summary = "; ".join(i.message for i in best_issues)
            gate3_prompt = (
                f"{GLOBAL_INTEGRITY_PROMPT}\n{lock_rule}\n"
                f"البوابة 3 (إصلاح انتقائي وصقل لغوي): ظهرت الملاحظات التالية: {issue_summary}\n"
                "أصلح الخلل بالكامل وترجم النص حتى نهايته دون زيادة أو حذف أو وسوم مخترعة.\n"
                f"الأصل:\n{locked_src}\n\nالترجمة السابقة:\n{best_raw}\n\nأعد النص المصحح كاملاً فقط:"
            )
            retried = self._call_llm_with_backoff(gate3_prompt, max_tokens=dyn_max_tokens)
            cand_restored, cand_status, cand_issues = self._evaluate_candidate(chunk.chunk_id, clean_src, retried, vault)
            cand_rank = _candidate_rank(cand_status, cand_issues, len(clean_src), cand_restored)
            if cand_rank < best_rank:
                best_restored, best_status, best_issues, best_rank = cand_restored, cand_status, cand_issues, cand_rank

        self.audit_log.extend(best_issues)
        result = {
            "chunk_id": chunk.chunk_id,
            "page_number": chunk.page_number,
            "kind": "footnote" if chunk.is_footnote else "body",
            "source_text": clean_src,
            "target_text": best_restored,
            "translated": best_restored,
            "status": best_status,
            "issues": [i.__dict__ for i in best_issues],
        }
        if is_cacheable_status(best_status):
            cache.set(key, result)
        return result

    # ------------------------------------------------------------------
    # Main Entrypoint (Adaptive Batching + Resume by Default)
    # ------------------------------------------------------------------
    def translate_chunks(self, chunks: List[TextChunk]) -> Dict[str, object]:
        scoped = self._filter_scope(chunks)
        if self.config.calibration_mode:
            scoped = scoped[: self.config.calibration_chunks]

        dmap = self.build_discourse_map(scoped, is_calibration=self.config.calibration_mode)
        results: List[dict] = []
        paused_due_to_quota = False

        idx = 0
        batch_size = self.config.initial_batch_size
        while idx < len(scoped):
            # Adaptive Batch Shrinking for dense/long chunks
            window = scoped[idx : idx + batch_size]
            if any(len(c.text) > 1200 or "[[FN_" in c.text or "[[Q_" in c.text for c in window):
                batch_size = max(1, batch_size // 2)
                window = scoped[idx : idx + batch_size]

            for ch in window:
                try:
                    results.append(self._process_chunk(ch, dmap))
                except QuotaExhaustedError:
                    if self.config.resume_on_quota_exhausted:
                        paused_due_to_quota = True
                        break
                    raise
            if paused_due_to_quota:
                break
            idx += len(window)

        failed_ids = [r["chunk_id"] for r in results if not is_cacheable_status(r.get("status", ""))]
        critical_failed_count = len(failed_ids)
        return {
            "beta_unlocked": BETA_UNLOCK_ALL,
            "calibration_mode": self.config.calibration_mode,
            "processed_count": len(results),
            "total_in_scope": len(scoped),
            "paused_due_to_quota": paused_due_to_quota,
            "tokens_used_session": self.tokens_used_session,
            "results": results,
            "audit_issues_count": len(self.audit_log),
            "critical_failed_count": critical_failed_count,
            "failed_chunk_ids": failed_ids,
            "publish_blocked": critical_failed_count > 0,
        }

    def _filter_scope(self, chunks: List[TextChunk]) -> List[TextChunk]:
        out = chunks
        if self.config.page_start is not None:
            out = [c for c in out if c.page_number >= self.config.page_start]
        if self.config.page_end is not None:
            out = [c for c in out if c.page_number <= self.config.page_end]
        return out

    def _chunk_cache_key(self, ch: TextChunk) -> str:
        gate_level = f"g1{'_g2' if self.config.enable_gate2_audit else ''}{'_g3' if self.config.enable_gate3_selective_polish else ''}"
        return VersionedCache.build_key(
            chunk_id=ch.chunk_id,
            text=ch.text,
            direction=self.config.direction,
            profile_hash=self.config.profile_hash(),
            glossary_version=self.config.glossary_version,
            gate_level=gate_level,
            assets_hash=self.config.assets_hash,
        )