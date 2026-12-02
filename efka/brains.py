# Efka 3.20: мозги - провайдеры (Gemini/DeepSeek/Groq/Yandex), умный роутинг, статьи, статистика моделей.
# Зависимости от бота (БД, промпт, тема, репорт ошибок) - только через brains.configure(), иначе модули закольцуются.

import os
import re
from datetime import datetime

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")
YANDEX_MODEL = os.getenv("YANDEX_MODEL", "aliceai-llm-flash")  # FIX 94: Alice Flash - умная как Алиса, дешёвая как Lite. Для полной Alice: YANDEX_MODEL=aliceai-llm

STABILITY = {"start_time": None, "last_backup": "никогда", "crashes": 0, "last_brain": "нет", "last_error": "нет", "logs": []}

LAST_BRAIN_ERROR = {}  # FIX 120: причина падения мозга, чтобы тест показывал её, а не просто "не ответил"
# FIX 241 (3.20): тихих выходов больше нет - нет ключа / брейкер / внешнее исключение тоже пишут причину в LAST_BRAIN_ERROR;
# пробник принимает "ready" и показывает сам ответ, если мозг ответил не "Готов".
# FIX 240 (3.19): /status показывает причину ("Не ответил ❌ (HTTP 401)"), а не голое "Не ответил";
# перебор моделей - с бюджетом 15 сек (пробник живёт 20 сек, а 4 модели по 12 сек = 48 сек - пробник убивал живой мозг);
# 401/403 - быстрый отказ: ключ битый, другие модели не помогут.

DEEPSEEK_402_UNTIL = 0

_GEMINI_MODELS_CACHE143 = {"at": 0, "models": []}

_Breaker158 = {}

_DB = None
_HOOKS = {"get_system_prompt": lambda uid: "", "get_current_topic": lambda uid: None, "is_short_continuation": lambda t: False,
          "report_error": lambda tag, exc: print(f"ERROR {tag}: {exc}", flush=True)}

def configure(db=None, get_system_prompt=None, get_current_topic=None, is_short_continuation=None, report_error=None):
    """Бот зовёт один раз после своих def: даёт мозгам БД, помощники промпта/темы и репорт ошибок."""
    global _DB
    if db is not None:
        _DB = db
    if get_system_prompt is not None:
        _HOOKS["get_system_prompt"] = get_system_prompt
    if get_current_topic is not None:
        _HOOKS["get_current_topic"] = get_current_topic
    if is_short_continuation is not None:
        _HOOKS["is_short_continuation"] = is_short_continuation
    if report_error is not None:
        _HOOKS["report_error"] = report_error

def get_system_prompt(user_id):
    return _HOOKS["get_system_prompt"](user_id)

def get_current_topic(user_id):
    return _HOOKS["get_current_topic"](user_id)

def is_short_continuation(text):
    return _HOOKS["is_short_continuation"](text)

def _report_error181(tag, exc):
    return _HOOKS["report_error"](tag, exc)

async def ask_article_brain(prompt):
    """Отдельный вызов мозга ТОЛЬКО для статей! Без короткого промпта 'отвечай 2-3 предложения' и без лимита 350 токенов!"""
    # --- FIX 127: Yandex в цепочке статей ПЕРВЫМ: он стабильно работает, а Gemini/DeepSeek сейчас мёртвые.
    # Отдельный вызов с большим лимитом (4000 токенов), без короткого промпта болтовни! ---
    if YANDEX_API_KEY and YANDEX_FOLDER_ID:
        try:
            import aiohttp
            _ymsgs = [{"role": "system", "text": "Ты автор статей на русском. Пиши развёрнуто, по делу, без вопросов в конце."},
                      {"role": "user", "text": prompt}]
            _ypayload = {"modelUri": f"gpt://{YANDEX_FOLDER_ID}/{YANDEX_MODEL}",
                         "completionOptions": {"stream": False, "temperature": 0.8, "maxTokens": 4000},
                         "messages": _ymsgs}
            for _yurl in ["https://ai.api.cloud.yandex.net/foundationModels/v1/completion",
                          "https://llm.api.cloud.yandex.net/foundationModels/v1/completion"]:
                try:
                    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as _ys:
                        async with _ys.post(_yurl, headers={"Authorization": f"Api-Key {YANDEX_API_KEY}", "Content-Type": "application/json"}, json=_ypayload) as _yr:
                            if _yr.status != 200:
                                continue
                            _ydata = await _yr.json()
                            _yans = _ydata.get("result", {}).get("alternatives", [{}])[0].get("message", {}).get("text", "").strip()
                            if _yans and len(_yans) > 150:
                                STABILITY["last_brain"] = f"Yandex ({YANDEX_MODEL}) - статья"
                                return _yans
                except Exception:
                    continue
        except Exception as _ye:
            print(f"Article Yandex fail: {_ye}", flush=True)
    # --- Gemini для статей: 4000 токенов, без girlfriend-промпта! ---
    try:
        import aiohttp
        payload = {"contents": [{"role": "user", "parts": [{"text": f"Ты автор статей на русском. Пиши развёрнуто, по делу, без вопросов в конце.\n\n{prompt}"}]}], "generationConfig": {"temperature": 0.8, "maxOutputTokens": 4000}}
        for model in ["gemini-2.0-flash", "gemini-flash-latest", "gemini-1.5-flash"]:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as s:
                    async with s.post(url, json=payload) as r:
                        if r.status != 200:
                            continue
                        data = await r.json()
                        ans = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                        if ans and len(ans) > 150:
                            STABILITY["last_brain"] = f"Gemini ({model}) - статья"
                            return ans
            except Exception:
                continue
    except Exception as e:
        print(f"Article Gemini fail: {e}", flush=True)
    # --- DeepSeek для статей: 3000 токенов ---
    try:
        import aiohttp
        msgs = [{"role": "system", "content": "Ты автор статей на русском. Пиши развёрнуто, по делу."}, {"role": "user", "content": prompt}]
        payload = {"model": "deepseek-chat", "messages": msgs, "temperature": 0.8, "max_tokens": 3000}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as s:
            async with s.post("https://api.deepseek.com/v1/chat/completions", headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                if r.status == 200:
                    data = await r.json()
                    ans = data["choices"][0]["message"]["content"].strip()
                    if ans and len(ans) > 150:
                        STABILITY["last_brain"] = "DeepSeek - статья"
                        return ans
    except Exception as e:
        print(f"Article DeepSeek fail: {e}", flush=True)
    # --- Groq для статей: 3000 токенов ---
    try:
        import aiohttp
        msgs = [{"role": "system", "content": "Ты автор статей на русском. Пиши развёрнуто, по делу."}, {"role": "user", "content": prompt}]
        for model in ["openai/gpt-oss-120b", "moonshotai/kimi-k2-instruct-0905", "llama-3.3-70b-versatile"]:  # FIX 221 (3.01): kimi-k2-instruct снят 15.04.2026 (теперь -0905), qwen3-32b закрыт для free/dev 17.07.2026.
            try:
                payload = {"model": model, "messages": msgs, "temperature": 0.8, "max_tokens": 3000}
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as s:
                    async with s.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                        if r.status != 200:
                            continue
                        data = await r.json()
                        ans = data["choices"][0]["message"]["content"].strip()
                        if ans and len(ans) > 150:
                            STABILITY["last_brain"] = f"Groq ({model}) - статья"
                            return ans
            except Exception:
                continue
    except Exception as e:
        print(f"Article Groq fail: {e}", flush=True)
    return None


import zipfile as _zip, io as _io, xml.sax.saxutils as _xml

_GEMINI_MODELS_CACHE143 = {"at": 0, "models": []}
async def _gemini_list_models143():
    # FIX 143: какие модели реально видит ключ (ListModels). Кэш на 1 час, чтобы не дёргать Google каждый раз.
    import time as _t143
    if _GEMINI_MODELS_CACHE143["models"] and _t143.time() - _GEMINI_MODELS_CACHE143["at"] < 3600:
        return _GEMINI_MODELS_CACHE143["models"]
    import aiohttp as _aio143
    for _base143 in ["v1beta", "v1"]:
        try:
            async with _aio143.ClientSession(timeout=_aio143.ClientTimeout(total=12)) as _s143:
                async with _s143.get(f"https://generativelanguage.googleapis.com/{_base143}/models?key={GEMINI_API_KEY}") as _r143:
                    if _r143.status != 200:
                        print(f"Gemini ListModels {_base143} failed {_r143.status}", flush=True)
                        continue
                    _j143 = await _r143.json()
                    _out143 = []
                    for _m143 in _j143.get("models", []):
                        if "generateContent" not in (_m143.get("supportedGenerationMethods") or []):
                            continue
                        _name143 = (_m143.get("name") or "").replace("models/", "")
                        if _name143 and _name143 not in _out143:
                            _out143.append(_name143)
                    if _out143:
                        _GEMINI_MODELS_CACHE143["models"] = _out143
                        _GEMINI_MODELS_CACHE143["at"] = _t143.time()
                        return _out143
        except Exception as _e143:
            print(f"Gemini ListModels {_base143} error: {_e143}", flush=True)
            continue
    return []

async def ask_gemini(user_id, text, history):
    if brain_blocked158("gemini"):
        # FIX 241 (3.20): брейкер - тоже причина, а не тихий None ("нет ответа" в /status).
        LAST_BRAIN_ERROR["Gemini"] = "заблокирован брейкером (много ошибок подряд)"
        return None
    if not GEMINI_API_KEY:
        LAST_BRAIN_ERROR["Gemini"] = "нет ключа (GEMINI_API_KEY)"
        return None
    try:
        import aiohttp
        import time as _time240
        _t0240 = _time240.time()
        contents = []
        for h in history[-20:]:
            role = "user" if h.get("role", "user") == "user" else "model"
            contents.append({"role": role, "parts": [{"text": h.get("content", "")}]})
        _topic90 = get_current_topic(user_id)
        _cont90 = is_short_continuation(text)
        _topic_guard = ""
        if _topic90:
            _topic_guard = f"\n\nТЕКУЩАЯ ТЕМА ДИАЛОГА: {_topic90}\nПРАВИЛО ПАМЯТИ: не меняй тему сам! Отвечай строго по этой теме. Если пользователь написал короткое 'да / и? / дальше / а что потом' - это ПРОДОЛЖЕНИЕ той же темы, а не новая тема! Не начинай про погоду, Формулу-1, статьи или что-то другое, пока пользователь сам не сменит тему."
        if _cont90 and _topic90:
            _topic_guard += f"\nПользователь сейчас написал короткое продолжение. Продолжи рассказ по теме '{_topic90}', не перескакивай!"
        contents.append({"role": "user", "parts": [{"text": f"{get_system_prompt(user_id)}{_topic_guard}\n\nВопрос: {text}"}]})
        payload = {"contents": contents, "generationConfig": {"temperature": 0.7, "maxOutputTokens": 600}}
        for model in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest", "gemini-2.5-flash"]:  # FIX 221 (3.01): 2.0-flash/2.0-flash-lite закрыты 01.06.2026, 2.5-flash - 01.12.2026; 2.5-flash оставлен последней - Google сам маршрутизирует его на 3.5-flash-lite.
            # FIX 240 (3.19): бюджет 15 сек на весь перебор - пробник /status живёт 20 сек.
            if _time240.time() - _t0240 > 15:
                break
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
                    async with s.post(url, json=payload) as r:
                        if r.status != 200:
                            print(f"Gemini {model} failed {r.status}", flush=True)
                            LAST_BRAIN_ERROR["Gemini"] = f"HTTP {r.status}"
                            if r.status in (401, 403):
                                # FIX 240 (3.19): ключ битый - другие модели не помогут, не тратим пробник.
                                return None
                            if r.status == 404:
                                # FIX 121: v1beta дал 404 - пробуем тот же модель через v1 (AI Studio-ключи).
                                try:
                                    _url1 = url.replace("/v1beta/", "/v1/")
                                    async with s.post(_url1, json=payload) as _r1:
                                        if _r1.status == 200:
                                            _data1 = await _r1.json()
                                            _ans1 = _data1["candidates"][0]["content"]["parts"][0]["text"].strip()
                                            if _ans1:
                                                print(f"Answered via Gemini {model} (v1)", flush=True)
                                                STABILITY["last_brain"] = f"Gemini ({model})"
                                                return _ans1
                                        LAST_BRAIN_ERROR["Gemini"] = f"HTTP {_r1.status} (v1)"
                                except Exception as _e1:
                                    LAST_BRAIN_ERROR["Gemini"] = str(_e1)[:80]
                            continue
                        data = await r.json()
                        ans = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                        if ans:
                            print(f"Answered via Gemini {model}", flush=True)
                            STABILITY["last_brain"] = f"Gemini ({model})"
                            return ans
            except Exception as e:
                print(f"Gemini {model} error: {e}", flush=True)
                LAST_BRAIN_ERROR["Gemini"] = str(e)[:80]
                continue
        # FIX 143: все 4 имени дали 404/ошибку - не сдаёмся, а спрашиваем у Google, какие модели ключ видит,
        # и пробуем первую рабочую из РЕАЛЬНОГО списка (самолечение). Причина - в лог и в /status.
        try:
            _avail143 = await _gemini_list_models143()
            if _avail143:
                print(f"Gemini ListModels: ключу доступно: {', '.join(_avail143[:12])}", flush=True)
                for _m143 in _avail143:
                    if _m143 in ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest", "gemini-2.0-flash-lite"]:
                        continue
                    try:
                        _url143 = f"https://generativelanguage.googleapis.com/v1beta/models/{_m143}:generateContent?key={GEMINI_API_KEY}"
                        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as _s143:
                            async with _s143.post(_url143, json=payload) as _r143:
                                if _r143.status == 200:
                                    _d143 = await _r143.json()
                                    _a143 = _d143["candidates"][0]["content"]["parts"][0]["text"].strip()
                                    if _a143:
                                        print(f"Answered via Gemini {_m143} (ListModels auto-heal)", flush=True)
                                        STABILITY["last_brain"] = f"Gemini ({_m143})"
                                        return _a143
                    except Exception:
                        continue
                LAST_BRAIN_ERROR["Gemini"] = "404: ключ не видит эти модели, доступно: " + ", ".join(_avail143[:6])
            else:
                LAST_BRAIN_ERROR["Gemini"] = "404 + ListModels пуст: у ключа/проекта нет доступа к Gemini API"
        except Exception as _e143:
            print(f"Gemini ListModels heal fail: {_e143}", flush=True)
        return None
    except Exception as e:
        _report_error181("brain", e)
        print(f"Gemini error: {e}", flush=True)
        LAST_BRAIN_ERROR["Gemini"] = str(e)[:80]  # FIX 241 (3.20): внешнее исключение тоже пишется, а не теряется.
        return None

DEEPSEEK_402_UNTIL = 0

async def ask_deepseek(user_id, text, history):
    if brain_blocked158("deepseek"):
        LAST_BRAIN_ERROR["DeepSeek"] = "заблокирован брейкером (много ошибок подряд)"  # FIX 241 (3.20)
        return None
    global DEEPSEEK_402_UNTIL
    if not DEEPSEEK_API_KEY:
        LAST_BRAIN_ERROR["DeepSeek"] = "нет ключа (DEEPSEEK_API_KEY)"  # FIX 241 (3.20)
        return None
    # FIX 153: после 402 не дёргаем DeepSeek час - экономит время ответа (сам DeepSeek в цепочке остаётся).
    import time as _time153
    if _time153.time() < DEEPSEEK_402_UNTIL:
        LAST_BRAIN_ERROR["DeepSeek"] = "HTTP 402 (закончился баланс, пауза 1 час)"  # FIX 241 (3.20)
        return None
    try:
        import aiohttp
        msgs = [{"role": "system", "content": get_system_prompt(user_id) + "\nТы Эфка. Отвечай по-русски, тепло, но глубоко и по делу."}]
        for h in history[-20:]:
            msgs.append({"role": h.get("role", "user"), "content": h.get("content", "")})
        msgs.append({"role": "user", "content": text})
        payload = {"model": "deepseek-chat", "messages": msgs, "temperature": 0.8, "max_tokens": 1200}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.post("https://api.deepseek.com/v1/chat/completions", headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                if r.status != 200:
                    print(f"DeepSeek failed {r.status}", flush=True)
                    # FIX 151: 402 - коротко «закончился баланс», без цифры баланса и без подсказки про пополнение в /status.
                    LAST_BRAIN_ERROR["DeepSeek"] = f"HTTP {r.status}" + (" (закончился баланс)" if r.status == 402 else "")
                    if r.status == 402:
                        DEEPSEEK_402_UNTIL = _time153.time() + 3600
                    return None
                data = await r.json()
                ans = data["choices"][0]["message"]["content"].strip()
                if ans:
                    print("Answered via DeepSeek", flush=True)
                    STABILITY["last_brain"] = "DeepSeek (deepseek-chat)"  # FIX 100: модель в скобках, как в /status
                    return ans
                return None
    except Exception as e:
        print(f"DeepSeek error: {e}", flush=True)
        LAST_BRAIN_ERROR["DeepSeek"] = str(e)[:80]
        return None

async def ask_groq(user_id, text, history):
    if brain_blocked158("groq"):
        LAST_BRAIN_ERROR["Groq"] = "заблокирован брейкером (много ошибок подряд)"  # FIX 241 (3.20)
        return None
    """Groq - аварийный мозг, 3 бесплатные модели по очереди!"""
    if not GROQ_API_KEY:
        LAST_BRAIN_ERROR["Groq"] = "нет ключа (GROQ_API_KEY)"  # FIX 241 (3.20)
        return None
    try:
        import aiohttp
        import time as _time240
        _t0240 = _time240.time()
        msgs = [{"role": "system", "content": get_system_prompt(user_id)}]
        for h in history[-20:]:
            msgs.append({"role": h.get("role", "user"), "content": h.get("content", "")})
        msgs.append({"role": "user", "content": text})
        # 3 бесплатные модели Groq по очереди!
        for model in ["openai/gpt-oss-120b", "moonshotai/kimi-k2-instruct-0905", "llama-3.3-70b-versatile"]:  # FIX 221 (3.01): kimi-k2-instruct снят 15.04.2026 (теперь -0905), qwen3-32b закрыт для free/dev 17.07.2026.
            # FIX 240 (3.19): бюджет 15 сек на весь перебор - пробник /status живёт 20 сек.
            if _time240.time() - _t0240 > 15:
                break
            try:
                payload = {"model": model, "messages": msgs, "temperature": 0.9, "max_tokens": 1000}
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
                    async with s.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                        if r.status != 200:
                            print(f"Groq {model} failed {r.status}", flush=True)
                            # FIX 240 (3.19): Groq раньше вообще не писал причину - /status не знал, почему.
                            LAST_BRAIN_ERROR["Groq"] = f"HTTP {r.status}"
                            if r.status in (401, 403):
                                # Ключ битый - другие модели не помогут.
                                return None
                            continue
                        data = await r.json()
                        ans = data["choices"][0]["message"]["content"].strip()
                        if ans:
                            print(f"Answered via Groq {model}", flush=True)
                            STABILITY["last_brain"] = f"Groq ({model})"
                            return ans
            except Exception as e:
                print(f"Groq {model} error: {e}", flush=True)
                LAST_BRAIN_ERROR["Groq"] = str(e)[:80]
                continue
        return None
    except Exception as e:
        print(f"Groq error: {e}", flush=True)
        LAST_BRAIN_ERROR["Groq"] = str(e)[:80]
        return None



def needs_deepseek(text):
    if not text:
        return False
    low = text.lower()
    deep_words = ["код", "python", "программ", "функци", "математик", "физика", "формул", "реши", "докажи", "объясни подробно", "разбери", "алгоритм", "ошибк", "баг", "скрипт", "sql", "задач", "теорем", "интеграл", "производн", "хими", "анализ", "как работает"]
    return any(w in low for w in deep_words)


def clean_efka_answer(text):
    # ПРАВИЛО КИРА: 1 сообщение = максимум 1 смайл!
    if not text:
        return text
    # Находим все эмодзи
    emoji_pat = re.compile(r"[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\u2600-\u27BF\u2700-\u27BF]")
    found = emoji_pat.findall(text)
    if len(found) <= 1:
        return text
    # Оставляем только первый смайл, остальные убираем!
    first = True
    def _repl(m):
        nonlocal first
        if first:
            first = False
            return m.group(0)
        return ""
    return emoji_pat.sub(_repl, text)

def is_smart_question(text):
    """Сложный вопрос = нужен умный ответ, а не 2-3 предложения!"""
    low = (text or "").lower()
    if any(w in low for w in ["думай", "подумай", "поразмысли", "думай хорошо", "умный режим"]):
        return True
    triggers = ["почему", "зачем", "как работает", "объясни", "сравни", "что лучше", "стоит ли", "плюсы", "минусы", "разбери", "помоги выбрать", "как выбрать", "в чём разница", "в чем разница", "что делать если", "как сделать", "какой лучше", "что значит", "расскажи подробно", "подробно"]
    if any(w in low for w in triggers):
        return True
    # Длинный вопрос с ? - скорее всего, нужен развёрнутый ответ
    if len((text or "").strip()) > 80 and "?" in (text or ""):
        return True
    return False

async def ask_smart_brain(user_id, text, hist, facts="", memories=""):
    if brain_blocked158("smart"):
        return None
    """Умный мозг: низкая температура, больше токенов, думает шаг за шагом. Groq gpt-oss-120b - самый умный из бесплатных!"""
    # --- Groq gpt-oss-120b - рассуждающая модель! ---
    try:
        import aiohttp
        msgs = [{"role": "system", "content": f"Ты Эфка, девушка-компаньон. Отвечай коротко, по-человечески, 2-3 предложения, максимум 1 смайл, без имени. Никогда не анализируй запрос, никогда не пиши 'Пользователь просит', никаких таблиц, никаких списков плюсов/минусов, если не просили. Досье о собеседнике: {facts}. Воспоминания: {memories}."}, {"role": "user", "content": text}]
        payload = {"model": "openai/gpt-oss-120b", "messages": msgs, "temperature": 0.3, "max_tokens": 2000}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as s:
            async with s.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                if r.status == 200:
                    data = await r.json()
                    ans = data["choices"][0]["message"]["content"].strip()
                    if ans and len(ans) > 100:
                        STABILITY["last_brain"] = "Groq (gpt-oss-120b) - умный режим"
                        return ans
    except Exception as e:
        print(f"Smart Groq fail: {e}", flush=True)
    # --- Gemini для умных: 2000 токенов, температура 0.4 ---
    try:
        import aiohttp
        payload = {"contents": [{"role": "user", "parts": [{"text": f"Ты Эфка, девушка-компаньон. Отвечай коротко, по-человечески, 2-3 предложения, максимум 1 смайл, без имени. Никогда не анализируй запрос, никогда не пиши 'Пользователь просит', никаких таблиц, никаких списков плюсов/минусов, если не просили.\n\nВопрос: {text}"}]}], "generationConfig": {"temperature": 0.4, "maxOutputTokens": 2000}}
        for model in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest"]:  # FIX 221 (3.01): 2.0-flash закрыт 01.06.2026.
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as s:
                    async with s.post(url, json=payload) as r:
                        if r.status != 200:
                            continue
                        data = await r.json()
                        ans = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                        if ans and len(ans) > 100:
                            STABILITY["last_brain"] = f"Gemini ({model}) - умный режим"
                            return ans
            except Exception:
                continue
    except Exception as e:
        print(f"Smart Gemini fail: {e}", flush=True)
    return None


async def ask_yandex(user_id, text, history):
    if brain_blocked158("yandex"):
        LAST_BRAIN_ERROR["Yandex"] = "заблокирован брейкером (много ошибок подряд)"  # FIX 241 (3.20)
        return None
    """FIX 91: YandexGPT - 4-й мозг, последний в цепочке.
    Нужны в Render: YANDEX_API_KEY + YANDEX_FOLDER_ID.
    Без них - возвращает None, бот работает на старых мозгах.
    Модель: из YANDEX_MODEL, по умолчанию aliceai-llm-flash (Алиса).
    """
    if not YANDEX_API_KEY:
        LAST_BRAIN_ERROR["Yandex"] = "нет ключа (YANDEX_API_KEY)"  # FIX 241 (3.20)
        return None
    if not YANDEX_FOLDER_ID:
        LAST_BRAIN_ERROR["Yandex"] = "нет YANDEX_FOLDER_ID"  # FIX 241 (3.20)
        return None
    try:
        import aiohttp
        msgs = [{"role": "system", "text": get_system_prompt(user_id)}]
        for h in history[-20:]:
            msgs.append({"role": "user" if h.get("role","user")=="user" else "assistant", "text": h.get("content","")})
        msgs.append({"role": "user", "text": text})
        payload = {
            "modelUri": f"gpt://{YANDEX_FOLDER_ID}/{YANDEX_MODEL}",
            "completionOptions": {"stream": False, "temperature": 0.6, "maxTokens": 800},
            "messages": msgs
        }
        # Новый endpoint AI Studio + старый Foundation Models - пробуем оба
        urls = [
            "https://ai.api.cloud.yandex.net/foundationModels/v1/completion",
            "https://llm.api.cloud.yandex.net/foundationModels/v1/completion",
        ]
        for url in urls:
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
                    async with s.post(url, headers={"Authorization": f"Api-Key {YANDEX_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                        if r.status != 200:
                            print(f"Yandex {url} failed {r.status}", flush=True)
                            continue
                        data = await r.json()
                        ans = data.get("result", {}).get("alternatives", [{}])[0].get("message", {}).get("text", "").strip()
                        if ans:
                            print(f"Answered via Yandex {YANDEX_MODEL}", flush=True)
                            STABILITY["last_brain"] = f"Yandex {YANDEX_MODEL}"
                            return ans
            except Exception as e:
                print(f"Yandex {url} error: {e}", flush=True)
                continue
        return None
    except Exception as e:
        print(f"Yandex error: {e}", flush=True)
        LAST_BRAIN_ERROR["Yandex"] = str(e)[:80]  # FIX 241 (3.20)
        return None



# FIX 109: город выезда - бот сначала уточняет его, а не ищет наугад из Тюмени.

def brain_blocked158(name):
    try:
        _b = _Breaker158.get(name)
        if not _b:
            return False
        import time as _t
        if _t.time() < _b.get("until", 0):
            return True
        _Breaker158.pop(name, None)
        return False
    except Exception:
        return False

def brain_report158(name, ok):
    try:
        import time as _t
        _b = _Breaker158.setdefault(name, {"fails": 0, "until": 0})
        if ok:
            _b["fails"] = 0
        else:
            _b["fails"] += 1
            if _b["fails"] >= 3:
                _b["until"] = _t.time() + 3600
                print(f"Efka 2.58: breaker - {name} blocked 1h after 3 fails", flush=True)
    except Exception:
        pass

def record_brain158(name, ok, ms):
    try:
        _DB.execute("INSERT INTO model_stats (model, calls, fails, total_ms, last) VALUES (?, 1, ?, ?, ?) ON CONFLICT(model) DO UPDATE SET calls=calls+1, fails=fails+?, total_ms=total_ms+?, last=excluded.last", (name, 0 if ok else 1, int(ms * 1000), datetime.now().isoformat(), 0 if ok else 1, int(ms * 1000)))
        _DB.commit()  # FIX 228 (3.08): было db.commit() - db здесь не существует (только параметр configure), NameError глотался except, статистика не коммитилась.
    except Exception:
        pass

def models_text158(last_task_type="chat"):
    try:
        rows = _DB.execute("SELECT model, calls, fails, total_ms, last FROM model_stats ORDER BY calls DESC").fetchall()
        out = ["🤖 Модели Эфки\n"]
        _names = {"gemini": "Gemini", "deepseek": "DeepSeek", "groq": "Groq", "yandex": "Yandex Alice", "smart": "Smart (Groq 120b)"}
        for _m, _c, _f, _ms, _last in rows:
            _avg = int(_ms / _c) if _c else 0
            _state = "🚫 блок" if brain_blocked158(_m) else "✅ ок"
            out.append(f"{_names.get(_m, _m)}: {_c} вызовов, {_f} падений, ~{_avg}мс — {_state}")
        if not rows:
            out.append("Статистики пока нет — соберётся после первых ответов.")
        out.append(f"\nПоследний тип задачи: {last_task_type}")
        out.append("Маршрут: код → DeepSeek, статьи → Yandex, память → Gemini, рассуждения → Smart, болтовня → Groq.")
        return "\n".join(out)
    except Exception as e:
        return f"Модели временно недоступны: {e}"
