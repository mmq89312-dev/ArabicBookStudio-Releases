# -*- coding: utf-8 -*-
import json, random, time, urllib.error, urllib.request

class DailyLimitReached(Exception):
    """يُرفع عند بلوغ السقف اليومي المحلي للمستخدم."""

def test_gemini_api_key(api_key: str, model: str = "gemini-3.5-flash-lite", timeout: int = 15) -> dict:
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "مفتاح API فارغ."}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
    payload = {"contents": [{"parts": [{"text": "OK"}]}], "generationConfig": {"maxOutputTokens": 4}}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return {"ok": True, "message": "تم التحقق من المفتاح بنجاح."}
            return {"ok": False, "error": f"HTTP {resp.status}"}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code}: {e.reason}"}
    except Exception as ex:
        return {"ok": False, "error": str(ex)}

def call_gemini_with_retry(
    api_key: str,
    system_prompt: str,
    user_text: str,
    model: str = "gemini-3.5-flash-lite",
    temperature: float = 0.1,
    max_retries: int = 5,
    on_status=None,
    stop_event=None,
    max_output_tokens: int | None = None,
) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key.strip()}"
    dyn_max = max_output_tokens or max(2048, min(8192, int(len(user_text or "") * 2.5) + 1024))
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_text}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": int(dyn_max)},
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    for attempt in range(1, max_retries + 1):
        if stop_event is not None and stop_event.is_set():
            return {"ok": False, "paused": True, "error": "تم الإيقاف المؤقت من قِبل المستخدم."}
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                text = (
                    body.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                usage = body.get("usageMetadata", {})
                return {
                    "ok": True,
                    "text": text,
                    "tokens_in": int(usage.get("promptTokenCount", 0)),
                    "tokens_out": int(usage.get("candidatesTokenCount", 0)),
                }
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait_s = min(30.0, (2.2 ** attempt) + random.uniform(0.3, 1.5))
                if callable(on_status):
                    on_status(f"ضغط/حد طلبات (HTTP {e.code}) — انتظار {wait_s:.1f}ث ثم إعادة المحاولة ({attempt}/{max_retries})...")
                time.sleep(wait_s)
                continue
            detail = ""
            try:
                detail = e.read().decode("utf-8", errors="ignore")[:240]
            except Exception:
                pass
            return {"ok": False, "error": f"HTTP {e.code}: {e.reason} - {detail}"}
        except Exception as ex:
            if attempt < max_retries:
                wait_s = min(20.0, (1.8 ** attempt) + random.uniform(0.2, 1.0))
                if callable(on_status):
                    on_status(f"تعذّر مؤقت ({ex}) — إعادة بعد {wait_s:.1f}ث ({attempt}/{max_retries})...")
                time.sleep(wait_s)
                continue
            return {"ok": False, "error": str(ex)}
    return {"ok": False, "error": "تجاوز عدد المحاولات المسموح بها."}

DAILY_LIMIT_MESSAGE_AR = (
    "تم الوصول إلى السقف اليومي المحدّد للترجمة.\n"
    "تم حفظ جميع المقاطع المكتملة في الكاش المحلي بنجاح (cache.sqlite).\n"
    "يمكنك إغلاق البرنامج الآن والضغط على «استئناف (Resume)» غداً أو بعد تعبئة الرصيد/رفع السقف اليومي، "
    "وسيكمل البرنامج من حيث توقف تماماً دون إعادة ترجمة أي مقطع مكتمل."
)

# === ABS_CLAUDE_SUPPORT ===
def test_claude_api_key(api_key: str, model: str = "claude-3-5-haiku-latest", timeout: int = 15) -> dict:
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "error": "مفتاح Claude API فارغ."}
    url = "https://api.anthropic.com/v1/messages"
    payload = {
        "model": model,
        "max_tokens": 4,
        "messages": [{"role": "user", "content": "OK"}],
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return {"ok": True, "message": "تم التحقق من مفتاح Claude بنجاح."}
            return {"ok": False, "error": f"HTTP {resp.status}"}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"HTTP {e.code}: {e.reason}"}
    except Exception as ex:
        return {"ok": False, "error": str(ex)}

def call_claude_with_retry(
    api_key: str,
    system_prompt: str,
    user_text: str,
    model: str = "claude-3-5-haiku-latest",
    temperature: float = 0.1,
    max_retries: int = 5,
    on_status=None,
    stop_event=None,
    max_output_tokens: int | None = None,
) -> dict:
    url = "https://api.anthropic.com/v1/messages"
    dyn_max = max_output_tokens or max(2048, min(8192, int(len(user_text or "") * 2.5) + 1024))
    payload = {
        "model": model,
        "max_tokens": int(dyn_max),
        "temperature": temperature,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_text}],
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    for attempt in range(1, max_retries + 1):
        if stop_event is not None and stop_event.is_set():
            return {"ok": False, "paused": True, "error": "تم الإيقاف المؤقت من قِبل المستخدم."}
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key.strip(),
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                blocks = body.get("content") or []
                text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
                usage = body.get("usage", {})
                return {
                    "ok": True,
                    "text": text,
                    "tokens_in": int(usage.get("input_tokens", 0)),
                    "tokens_out": int(usage.get("output_tokens", 0)),
                }
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < max_retries:
                wait_s = min(30.0, (2.2 ** attempt) + random.uniform(0.3, 1.5))
                if callable(on_status):
                    on_status(f"ضغط/حد طلبات Claude (HTTP {e.code}) — انتظار {wait_s:.1f}ث ثم إعادة ({attempt}/{max_retries})...")
                time.sleep(wait_s)
                continue
            return {"ok": False, "error": f"HTTP {e.code}: {e.reason}"}
        except Exception as ex:
            if attempt < max_retries:
                wait_s = min(20.0, (1.8 ** attempt) + random.uniform(0.2, 1.0))
                if callable(on_status):
                    on_status(f"تعذّر مؤقت في Claude ({ex}) — إعادة بعد {wait_s:.1f}ث ({attempt}/{max_retries})...")
                time.sleep(wait_s)
                continue
            return {"ok": False, "error": str(ex)}
    return {"ok": False, "error": "تجاوز عدد المحاولات المسموح بها في Claude."}
# === END ABS_CLAUDE_SUPPORT ===
