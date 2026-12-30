# -*- coding: utf-8 -*-
r"""
ArabicBookStudio V56 — Dual-Threshold AI Auditor with Deterministic Layer & White-box Anchors
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import deterministic_cleaner as _dc

LAST_AUDIT_STATS: dict[str, Any] = {}
LAST_DIFF_RECORDS: list[dict[str, Any]] = []

EPUB_PUBLISHING_SYSTEM_PROMPT = """أنت محرر ومدقق ومخرج كتب عربية محترف بمستوى دور النشر والمطابع المتخصصة (لجميع أنواع الكتب: التراث، الحديث، الفقه، التاريخ، الأدب والشعر، والكتب الفكرية والعلمية الحديثة).

مهمتك: تصنيف الفقرات، وضبط البنية والشعر والعناوين، وإصلاح أخطاء الـ OCR الواضحة فقط، مع حماية الأمانة النصية بنسبة 100%.

القواعد الصارمة غير القابلة للتجاوز:
1. الأمانة النصية ومنع الهلوسة:
   - ممنوع إعادة الصياغة أو التلخيص أو الإضافة أو الحذف من أسلوب المؤلف.
   - ممنوع تغيير أو إسقاط أي أداة نفي أو استثناء (لا، لم، لن، ليس، ليست، ما، إلا).
   - ممنوع تغيير أسماء الأعلام والرواة والبلدان والأرقام والتواريخ؛ عند الشك أبقِ النص كما هو تماماً.

2. حماية المناطق الحرجة وأقواس التحقيق:
   - أي رمز مقفل بصيغة [[LOCK_0]] أو [[LOCK_1]] إلخ يجب أن يبقى في موضعه حرفياً دون حذف أو تعديل.
   - ممنوع حذف المعقوفتين [...] أو الأقواس التوضيحية (...) التي يضعها المؤلف أو المحقق للربط أو فك الضمائر أو إثبات الفروق.
   - ممنوع حذف رموز التحقيق والأسانيد المعتمدة (مثل حرف «ح» للتحويل بين الأسانيد، أو علامات «اهـ» و«خ ل»).

3. إصلاح أخطاء الـ OCR الشائعة في جميع الكتب العربية (فقط عند اليقين التام):
   - إصلاح الأحرف اللاتينية أو السيريلية الدخيلة داخل الكلمات العربية (مثل: hكذا -> هكذا، وخواتмها -> وخواتمها)، مع الإبقاء على البريد الإلكتروني وISBN والمصطلحات الأجنبية الصحيحة كما هي.
   - توحيد الأحرف الفارسية/الأردية (ی -> ي، ک -> ك) في النصوص العربية.
   - إصلاح التصحيف الطباعي الواضح جداً (تكرار حرف مثل: رببّما -> ربما، فخالففناه -> فخالفناه) وفصل الكلمات الملتصقة خطأً (فلايعطونه -> فلا يعطونه، عزوجل -> عز وجل).
   - الحفاظ على التواريخ الهجرية بدقة وتوحيد رمزها إلى «هـ» بدلاً من «ه.»، والانتباه لالتباس الرقم «٥» بحرف «هـ» عند التكرار.
   - موازنة علامات التنصيص «...» وإزالة المسافات الزائدة داخلها.

4. تصنيف البنية (لجميع أنواع الكتب):
   - العناوين: صنّف عناوين الأبواب والفصول الرئيسية "h1"، والفرعية "h2"، والجزئية "h3". لا تجعل الجمل الطويلة أو رؤوس الصفحات المتكررة عناوين.
   - الشعر العربي: إذا ورد بيت شعري مقسوماً على فقرتين (الصدر ثم العجز) ادمجهما في عنصر واحد نوعه "poetry" وافصل بين الشطرين بـ " *** " مع الحفاظ التام على الكلمات والتشكيل.
   - النصوص المقدسة: صنّف الآيات المستقلة "quran" والأحاديث المستقلة "hadith" وسائر المتن "paragraph" دون إضافة أي ألوان أو وسوم HTML.

5. صيغة المخرج:
   - أعد كائن JSON صالحاً فقط بهذا الشكل دون أي نص قبله أو بعده:
   {"blocks": [{"type": "h1|h2|h3|poetry|quran|hadith|paragraph", "text": "..."}]}
"""

_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_WS_AND_SEP_RE = re.compile(r"[\s\*]+")
_LOCK_TOKEN_RE = re.compile(r"\[\[LOCK_\d+\]\]")
_ANY_BRACKET_TAG_RE = re.compile(r"\[\[[^\[\]\r\n]{1,64}\]\]")
_CURLY_ALT_RE = re.compile(r"\{\{\s*(?:or|alt|var)\s*:[^\}\r\n]*\}\}|\{\{[^\{\}\r\n]{1,80}\}\}", re.I)
_AI_SYSTEM_LEAK_RE = re.compile(
    r"(?:يرجى\s+إرسال\s+النص|الرجاء\s+إرسال\s+النص|أرسل\s+النص\s+المراد|"
    r"please\s+(?:send|provide)\s+the\s+text|أنت\s+محرر\s+ومدقق|ميثاق\s+الأمانة\s+العلمية)",
    re.I,
)
_CRITICAL_NEGATIONS = ("لا", "لم", "لن", "ليس", "ليست", "إلا")
_EMBEDDED_FOREIGN_RE = re.compile(r"(?<=[\u0600-\u06FF])[A-Za-z\u0400-\u04FF]+|(?=[A-Za-z\u0400-\u04FF]+[\u0600-\u06FF])[A-Za-z\u0400-\u04FF]+")


def _find_api_key() -> tuple[str, str]:
    appdata = Path(os.environ.get("APPDATA", ""))
    settings_file = appdata / "ArabicBookStudio" / "user_settings.json"
    preferred = ""
    saved_keys: dict[str, str] = {}

    if settings_file.exists():
        try:
            sdata = json.loads(settings_file.read_text(encoding="utf-8"))
            preferred = str(sdata.get("ai_provider", "")).strip().lower()
            if sdata.get("claude_api_key"):
                saved_keys["claude"] = str(sdata["claude_api_key"]).strip()
            if sdata.get("gemini_api_key"):
                saved_keys["gemini"] = str(sdata["gemini_api_key"]).strip()
        except Exception:
            pass

    if preferred == "claude":
        ck = saved_keys.get("claude") or os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if ck:
            return "claude", ck
    if preferred == "gemini":
        gk = saved_keys.get("gemini") or os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
        if gk:
            return "gemini", gk

    for env_name, provider in (
        ("ANTHROPIC_API_KEY", "claude"),
        ("GEMINI_API_KEY", "gemini"),
        ("GOOGLE_API_KEY", "gemini"),
        ("OPENAI_API_KEY", "openai"),
    ):
        val = os.environ.get(env_name, "").strip()
        if val:
            return provider, val

    if saved_keys.get("claude"):
        return "claude", saved_keys["claude"]
    if saved_keys.get("gemini"):
        return "gemini", saved_keys["gemini"]

    app_dir = Path(__file__).resolve().parent
    candidates = [
        appdata / "ArabicBookStudio" / "config_backup" / "config.json",
        app_dir / "config.json",
        app_dir / "settings.json",
        app_dir.parent / "config.json",
        app_dir / ".env",
        app_dir.parent / ".env",
    ]
    for cfg in candidates:
        if not cfg.exists():
            continue
        try:
            txt = cfg.read_text(encoding="utf-8", errors="ignore")
            if cfg.suffix == ".json":
                data = json.loads(txt)
                for k in ("claude_api_key", "ANTHROPIC_API_KEY"):
                    if data.get(k):
                        return "claude", str(data[k]).strip()
                for k in ("gemini_api_key", "GEMINI_API_KEY", "api_key", "google_api_key"):
                    if data.get(k):
                        return "gemini", str(data[k]).strip()
                for k in ("openai_api_key", "OPENAI_API_KEY"):
                    if data.get(k):
                        return "openai", str(data[k]).strip()
            else:
                for line in txt.splitlines():
                    if "=" in line and not line.strip().startswith("#"):
                        k, v = line.split("=", 1)
                        k, v = k.strip(), v.strip().strip('"').strip("'")
                        if k == "ANTHROPIC_API_KEY" and v:
                            return "claude", v
                        if k in ("GEMINI_API_KEY", "GOOGLE_API_KEY") and v:
                            return "gemini", v
                        if k == "OPENAI_API_KEY" and v:
                            return "openai", v
        except Exception:
            continue
    return "", ""


def _call_llm_json(provider: str, api_key: str, user_payload: str) -> dict[str, Any] | None:
    try:
        import ai_models as _am
        claude_candidates = _am.get_formatter_models("claude")
        gemini_model = _am.get_formatter_models("gemini")[0]
    except Exception:
        claude_candidates = ["claude-sonnet-4-20250514", "claude-3-5-sonnet-latest"]
        gemini_model = "gemini-2.5-flash"

    if provider == "claude":
        import urllib.request
        url = "https://api.anthropic.com/v1/messages"
        for model_name in claude_candidates:
            try:
                body = json.dumps({
                    "model": model_name,
                    "max_tokens": 8192,
                    "temperature": 0.0,
                    "system": EPUB_PUBLISHING_SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": user_payload}],
                }).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=90) as resp:
                    res_data = json.loads(resp.read().decode("utf-8"))
                text_out = ""
                for blk in res_data.get("content", []):
                    if blk.get("type") == "text":
                        text_out += blk.get("text", "")
                text_out = text_out.strip()
                if text_out.startswith("```"):
                    text_out = re.sub(r"^```(?:json)?\s*|\s*```$", "", text_out, flags=re.DOTALL).strip()
                return json.loads(text_out)
            except Exception:
                continue
        return None

    if provider == "gemini":
        try:
            from google import genai
            from google.genai import types
            client = genai.Client(api_key=api_key)
            resp = client.models.generate_content(
                model=gemini_model,
                contents=user_payload,
                config=types.GenerateContentConfig(
                    system_instruction=EPUB_PUBLISHING_SYSTEM_PROMPT,
                    temperature=0.0,
                    response_mime_type="application/json",
                ),
            )
            return json.loads(resp.text)
        except Exception:
            pass
        try:
            import google.generativeai as genai_old
            genai_old.configure(api_key=api_key)
            model = genai_old.GenerativeModel(
                model_name=gemini_model,
                system_instruction=EPUB_PUBLISHING_SYSTEM_PROMPT,
            )
            resp = model.generate_content(
                user_payload,
                generation_config={"temperature": 0.0, "response_mime_type": "application/json"},
            )
            return json.loads(resp.text)
        except Exception:
            return None

    if provider == "openai":
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                temperature=0.0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": EPUB_PUBLISHING_SYSTEM_PROMPT},
                    {"role": "user", "content": user_payload},
                ],
            )
            return json.loads(resp.choices[0].message.content)
        except Exception:
            return None
    return None


def _strip_minor(blocks: list[dict[str, Any]]) -> str:
    """Strips minor diacritics & whitespace for dual-threshold comparison."""
    joined = "".join(str(b.get("text", "")) for b in blocks)
    joined = _DIACRITICS_RE.sub("", joined)
    return _WS_AND_SEP_RE.sub("", joined)


def _count_negations(blocks: list[dict[str, Any]]) -> dict[str, int]:
    joined = " ".join(str(b.get("text", "")) for b in blocks)
    joined = _DIACRITICS_RE.sub("", joined)
    tokens = re.findall(r"[\u0621-\u064A]+", joined)
    return {w: tokens.count(w) for w in _CRITICAL_NEGATIONS}


def _audit_dual_threshold(orig_blocks: list[dict[str, Any]], ai_blocks: list[dict[str, Any]]) -> tuple[bool, str]:
    """
    Dual-Threshold Auditor:
    - Immediately rejects: missing/altered [[LOCK_n]] anchors, altered negation words,
      garbled replacement chars, or length deviation > 8%.
    - Accepts: minor diacritic/spacing differences that preserve meaning.
    """
    orig_joined = " ".join(str(b.get("text", "")) for b in orig_blocks)
    new_joined = " ".join(str(b.get("text", "")) for b in ai_blocks)

    if "\ufffd" in new_joined:
        return False, "ظهور رموز غير مقروءة في المخرج"

    # 1) Critical Anchor Check (100% strict)
    orig_locks = _LOCK_TOKEN_RE.findall(orig_joined)
    new_locks = _LOCK_TOKEN_RE.findall(new_joined)
    if orig_locks != new_locks:
        return False, f"اختلاف في الرموز المقفلة (الأصل {len(orig_locks)} مقابل الناتج {len(new_locks)})"

    # 1.2) Reject newly introduced [[...]], {{or:...}}, or system leak strings
    orig_any_tags = set(_ANY_BRACKET_TAG_RE.findall(orig_joined))
    new_any_tags = [t for t in _ANY_BRACKET_TAG_RE.findall(new_joined) if t not in orig_any_tags]
    if new_any_tags:
        return False, f"تسرّب وسوم داخلية مخترعة: {', '.join(new_any_tags[:4])}"

    orig_curly = set(_CURLY_ALT_RE.findall(orig_joined))
    new_curly = [t for t in _CURLY_ALT_RE.findall(new_joined) if t not in orig_curly]
    if new_curly:
        return False, f"ظهور بدائل/وسوم غير موجودة في الأصل: {', '.join(new_curly[:4])}"

    if _AI_SYSTEM_LEAK_RE.search(new_joined) and not _AI_SYSTEM_LEAK_RE.search(orig_joined):
        return False, "تسرّب نص نظام أو رسالة رفض في المخرج"

    # 1.5) Reject newly introduced foreign chars embedded inside Arabic words
    orig_foreign = len(_EMBEDDED_FOREIGN_RE.findall(orig_joined))
    new_foreign = len(_EMBEDDED_FOREIGN_RE.findall(new_joined))
    if new_foreign > orig_foreign:
        return False, "تسرب أحرف لاتينية أو سيريلية دخيلة داخل الكلمات العربية"

    # 1.6) Protect editorial/scholarly square brackets [...] from being stripped
    orig_sq = orig_joined.count("[")
    new_sq = new_joined.count("[")
    if orig_sq > 0 and new_sq < orig_sq:
        # Exclude [[LOCK_n]] tokens which were already verified equal above
        return False, "تم حذف أقواس تحقيق معقوفة [...] من النص الأصلي"

    # 2) Critical Negation Integrity Check
    if _count_negations(orig_blocks) != _count_negations(ai_blocks):
        return False, "تغيّر في إحدى أدوات النفي أو الاستثناء (خطأ خطير)"

    # 3) Length Deviation Check (max 8% tolerance for minor spelling/OCR fixes)
    o_norm = _strip_minor(orig_blocks)
    n_norm = _strip_minor(ai_blocks)
    if o_norm == n_norm:
        return True, "OK_EXACT"

    o_len = max(len(o_norm), 1)
    diff_ratio = abs(len(o_norm) - len(n_norm)) / o_len
    if diff_ratio > 0.08:
        return False, f"انحراف حاد في طول النص ({diff_ratio*100:.1f}%)"

    return True, "OK_MINOR_VARIANCE"


def _sanitize_blocks(ai_blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for ab in ai_blocks:
        t = str(ab.get("type", "paragraph")).lower()
        if t not in ("h1", "h2", "h3", "poetry", "quran", "hadith", "paragraph"):
            t = "paragraph"
        txt = str(ab.get("text", "")).strip()
        if txt:
            cleaned.append({"type": t, "text": txt})
    return cleaned



def _build_diff_records(orig_blocks: list[dict[str, Any]], final_blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    import difflib
    orig_keys = [f"{b.get('type', 'paragraph')}::{str(b.get('text', '')).strip()}" for b in orig_blocks]
    new_keys = [f"{b.get('type', 'paragraph')}::{str(b.get('text', '')).strip()}" for b in final_blocks]
    sm = difflib.SequenceMatcher(None, orig_keys, new_keys, autojunk=False)
    records: list[dict[str, Any]] = []
    idx = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        idx += 1
        o_slice = orig_blocks[i1:i2]
        n_slice = final_blocks[j1:j2]
        o_text = "\n".join(str(b.get("text", "")).strip() for b in o_slice)
        n_text = "\n".join(str(b.get("text", "")).strip() for b in n_slice)
        o_types = sorted({str(b.get("type", "paragraph")) for b in o_slice})
        n_types = sorted({str(b.get("type", "paragraph")) for b in n_slice})
        if tag == "delete":
            kind = "removed"
            label = "حذف شوائب / رقم صفحة"
        elif o_text == n_text and o_types != n_types:
            kind = "type_only"
            label = f"تغيير تصنيف ({', '.join(o_types)} -> {', '.join(n_types)})"
        else:
            kind = "text_edit"
            label = "تعديل نصي / تنسيق"
        records.append({
            "id": idx,
            "kind": kind,
            "label": label,
            "orig_pos": f"{i1 + 1}" if i2 - i1 <= 1 else f"{i1 + 1}-{i2}",
            "orig_type": ", ".join(o_types) if o_types else "-",
            "new_type": ", ".join(n_types) if n_types else "-",
            "orig_text": o_text,
            "new_text": n_text,
        })
    return records


def format_blocks_with_ai(
    blocks: list[dict[str, Any]],
    chunk_size: int = 25,
    verbose: bool = True,
    max_retries: int = 2,
    book_context: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if not blocks:
        return blocks

    # Layer 1: Deterministic Cleaning + Heritage Glossary
    clean_blocks, glossary_fixes = _dc.clean_blocks_layer1(blocks)

    # White-box Anchor Locking
    locked_blocks, lock_map = _dc.lock_critical_anchors(clean_blocks)

    provider, api_key = _find_api_key()
    if not api_key:
        restored = _dc.unlock_critical_anchors(locked_blocks, lock_map)
        LAST_AUDIT_STATS.clear()
        LAST_AUDIT_STATS.update({
            "verified_batches": 0,
            "fallback_batches": 0,
            "fallback_points": [],
            "headings": sum(1 for b in restored if b.get("type") in ("h1", "h2", "h3")),
            "poetry": sum(1 for b in restored if b.get("type") == "poetry"),
            "locked_anchors": len(lock_map),
            "glossary_fixes": glossary_fixes,
        })
        LAST_DIFF_RECORDS.clear()
        LAST_DIFF_RECORDS.extend(_build_diff_records(blocks, restored))
        return restored

    if verbose:
        print(f"[V56_PIPELINE] تنظيف حتمي: {glossary_fixes} | رموز مقفلة: {len(lock_map)} | بدء المراجعة ({provider})...")

    result_locked: list[dict[str, Any]] = []
    verified_batches = 0
    fallback_batches = 0
    fallback_points: list[str] = []

    for start in range(0, len(locked_blocks), chunk_size):
        batch = locked_blocks[start : start + chunk_size]
        minimal_in = [{"type": b.get("type", "paragraph"), "text": b.get("text", "")} for b in batch]
        ctx_obj = {k: v for k, v in (book_context or {}).items() if v} if book_context else None
        payload_dict = {"book_context": ctx_obj, "blocks": minimal_in} if ctx_obj else {"blocks": minimal_in}
        base_payload = json.dumps(payload_dict, ensure_ascii=False)

        accepted = None
        last_reason = ""

        for attempt in range(max_retries + 1):
            payload = (
                base_payload
                if attempt == 0
                else f"تصحيح (المحاولة {attempt}): رُفض المخرج السابق بسبب: {last_reason}. أعد تنسيق الفقرات مع إبقاء كل [[LOCK_n]] وأدوات النفي كما هي:\n{base_payload}"
            )
            out_json = _call_llm_json(provider, api_key, payload)
            raw_ai = (out_json or {}).get("blocks") if isinstance(out_json, dict) else None
            if not isinstance(raw_ai, list) or not raw_ai:
                last_reason = "مخرج JSON فارغ"
                continue

            cand = _sanitize_blocks(raw_ai)
            ok, reason = _audit_dual_threshold(batch, cand)
            if ok:
                accepted = cand
                break
            last_reason = reason

        if accepted is not None:
            result_locked.extend(accepted)
            verified_batches += 1
        else:
            result_locked.extend(batch)
            fallback_batches += 1
            snippet = batch[0].get("text", "")[:45] if batch else ""
            fallback_points.append(f"المقطع {start + 1}..{start + len(batch)} ({last_reason}): «{snippet}...»")

    final_blocks = _dc.unlock_critical_anchors(result_locked, lock_map)
    poetry_count = sum(1 for b in final_blocks if b["type"] == "poetry")
    h_count = sum(1 for b in final_blocks if b["type"] in ("h1", "h2", "h3"))

    LAST_AUDIT_STATS.clear()
    LAST_AUDIT_STATS.update({
        "verified_batches": verified_batches,
        "fallback_batches": fallback_batches,
        "fallback_points": fallback_points,
        "headings": h_count,
        "poetry": poetry_count,
        "locked_anchors": len(lock_map),
        "glossary_fixes": glossary_fixes,
    })
    LAST_DIFF_RECORDS.clear()
    LAST_DIFF_RECORDS.extend(_build_diff_records(blocks, final_blocks))
    return final_blocks
