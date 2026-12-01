# BOT FINAL 3.01 - FIX 221: мозги - свежие списки (было: Gemini - мёртвые 2.0/2.5, Groq - мёртвые kimi-k2-instruct и qwen3-32b, каждый ответ ждал таймауты мёртвых моделей - отсюда "Чего так долго отвечаешь?"); группа - парсер имени в группе выключен (было: "Меня Кирилл зовут" в группе -> "Запомнила! Тебя зовут Кирилл." и перезапись профиля из группового чата), вступление - "Кто поможет..." и "У кого есть...", "Эфка помоги" - подсказка, а не тупик. FIX 220: группа - человечное поведение (было: дежурный ассистент - молчит, пока не позовут, отвечает коротко и нейтрально, такт = сухость); стало: пресет "Участница" по умолчанию - следит за разговором, вступает без имени когда уместно, ведёт беседу, обращается по имени; пресеты переключаются в группе ("Эфка, будь потише / поболтаем / душа компании"), без нового файла. FIX 219: имени "Эфкочка" нет - везде "Эфочка" (было: "Эфкочка" в обращении/анти-спаме, а "Эфочка" вообще не распознавалась: "эфочка" - не подстрока "эфка", wake и срез префикса её не знали); стало: "эфочка" во всех местах, где Эфку зовут по имени
# EFKA_VERSION: при каждом новом деплое bot.py прибавлять +0.01! 1.96 -> 1.97...
EFKA_VERSION = "3.01"
LAST_BRAIN_ERROR = {}  # FIX 120: причина падения мозга, чтобы тест показывал её, а не просто "не ответил"
import os
import re
import asyncio
import sqlite3
import json
from datetime import datetime, timedelta
from dotenv import load_dotenv
import aiohttp
import tempfile
from aiohttp import web
from aiogram import Bot, Dispatcher, types, F, BaseMiddleware
from aiogram.filters import Command
from apscheduler.schedulers.asyncio import AsyncIOScheduler
load_dotenv()
print("Efka 3.01 starting...", flush=True)
with open("config.json", "r", encoding="utf-8") as f:
    CONFIG = json.load(f)
with open("prompt.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()
# FIX 155: без шаблонных вступлений - правило в коде, чтобы prompt.txt не трогать.
SYSTEM_PROMPT += "\n\nВАЖНО: Никогда не начинай ответ с «конечно», «отличный вопрос», «хороший вопрос», «о, нашла», «сейчас гляну», «не знаю», «ого» — сразу по делу, без вступлений."
SYSTEM_PROMPT += "\n\nМУЗЫКА: Ты УМЕЕШЬ искать музыку в Яндекс Музыке и других сервисах (ссылки на поиск выдаются автоматически). Никогда не говори, что не умеешь искать музыку. Если просят найти песню — ссылки уже даны, не выдумывай, что «не нашла»."
# FIX 156: GUEST_PROMPT нигде не был определён - гости получали NameError и «Все мозга задумались».
GUEST_PROMPT = "Ты Эфка, весёлая девушка-компаньон. Отвечай коротко, по-человечески, с юмором, с эмодзи. Ты не ИИ, ты Эфка. С гостем общайся дружелюбно, но без флирта и без ласковых обращений. Не рассказывай ничего про Кира, его досье и личную переписку. Никогда не начинай ответ с «конечно», «отличный вопрос», «о, нашла», «сейчас гляну», «не знаю» — сразу по делу. Ты УМЕЕШЬ искать музыку в Яндекс Музыке и других сервисах — никогда не говори, что не умеешь."
from zoneinfo import ZoneInfo
TYUMEN_TZ = ZoneInfo("Asia/Yekaterinburg")

# === STABILITY 47: понятные логи + честный статус ===
STABILITY = {"start_time": None, "last_backup": "никогда", "crashes": 0, "last_brain": "нет", "last_error": "нет", "logs": []}

_last_poll181 = {"t": 0}  # FIX 190 (2.81): когда polling последний раз получал апдейты - healthcheck смотрит, не завис ли он.
_err_notify181 = {}  # FIX 190 (2.81): когда последний раз уведомляли хозяина про ошибку (tag -> время) - не спамим.
_MAIN_LOOP = None  # FIX 196 (2.84): главный event loop - для _report_error181 из потоков (бэкап идёт через to_thread).

def _report_error181(tag, exc):
    # FIX 190 (2.81, опора 1 "Не врёт и не молчит"): ошибка - в лог + в STABILITY + хозяину в личку.
    # Было: except: pass / print - поломка жила неделями незамеченной (статьи с 2.67).
    # Стало: хозяин узнаёт сразу. Уведомление - не чаще раза в 15 мин на один tag.
    try:
        _msg181 = f"{tag}: {exc}"
        print(f"ERROR {tag}: {exc}", flush=True)
        try:
            STABILITY["last_error"] = _msg181[:200]
        except Exception:
            pass
        if not OWNER_ID:
            return
        import time as _tm181
        _now181 = _tm181.time()
        if _now181 - _err_notify181.get(tag, 0) < 900:
            return
        _err_notify181[tag] = _now181
        try:
            _bot181 = globals().get("bot")
            if _bot181 is not None:
                _coro181 = _bot181.send_message(OWNER_ID, f"⚠️ Эфка: ошибка\n{_msg181[:300]}")
                try:
                    asyncio.get_running_loop()
                    asyncio.create_task(_coro181)
                except RuntimeError:
                    # FIX 196 (2.84): в потоке нет running loop - create_task падал, а метка 15 мин уже стояла, и хозяин ничего не узнавал.
                    _loop181 = globals().get("_MAIN_LOOP")
                    if _loop181 is not None:
                        asyncio.run_coroutine_threadsafe(_coro181, _loop181)
                    else:
                        _coro181.close()
        except Exception:
            pass
    except Exception:
        pass
def efka_log(msg, level="✅"):
    try:
        import datetime as _dt2
        _line = f"[{_dt2.datetime.now().strftime('%H:%M:%S')}] {level} {msg}"
        STABILITY["logs"].append(_line)
        STABILITY["logs"] = STABILITY["logs"][-30:]
        print(_line, flush=True)
        if level == "❌":
            STABILITY["crashes"] += 1
            STABILITY["last_error"] = msg
    except Exception:
        pass


def extract_article_topic(text, history_text=""):
        low = (text or "").lower()
        m = re.search(r"стать[яю]\s+(?:про|на тему|о)\s+([^\n\.\?]+)", low)
        if m: return clean_article_topic(m.group(1))
        m2 = re.search(r"придумай\s+(?:статью\s+)?(?:про|на тему|о)\s+([^\n\.\?]+)", low)
        if m2: return clean_article_topic(m2.group(1))
        if "про " in low: return clean_article_topic(low.split("про ", 1)[1])
        m3 = None
        if history_text:
            m3 = re.search(r"стать[яю]\s+(?:про|на тему|о)\s+([^\n\.\?]+)", history_text.lower())
        if m3: return clean_article_topic(m3.group(1))
        return "сноуборд и его типы"

def clean_article_topic(topic):
    """Убирает из темы мусор: 'с выносками', 'на 5000 знаков', 'покороче' и т.д."""
    s = (topic or "").strip().lower()
    s = re.sub(r"\s+с выносками.*$", "", s)
    s = re.sub(r"\s+с выноск.*$", "", s)
    s = re.sub(r"\s+на \d+\s*(знак|символ).*?$", "", s)
    s = re.sub(r"\s+(покороче|поменьше|подлиннее|побольше|короткую|длинную|подробную|большую).*?$", "", s)
    s = re.sub(r"\s+сделай.*$", "", s)
    s = s.strip(" .,!?")
    return s or "сноуборд и его типы"

def article_filename(topic):
    """Имя файла из темы: ВПН -> statya_vpn.txt, подушки -> statya_podushki.txt"""
    trans = {"а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"yo","ж":"zh","з":"z","и":"i","й":"y","к":"k","л":"l","м":"m","н":"n","о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"h","ц":"ts","ч":"ch","ш":"sh","щ":"sch","ъ":"","ы":"y","ь":"","э":"e","ю":"yu","я":"ya"}
    s = clean_article_topic(topic).lower()
    out = ""
    for ch in s:
        if ch in trans: out += trans[ch]
        elif ch.isalnum(): out += ch
        elif ch in " -_": out += "_"
    out = re.sub(r"_+", "_", out).strip("_")[:30] or "statya"
    return f"statya_{out}.txt"

from aiogram.types import BufferedInputFile
async def send_text_as_txt(message, text, filename="statya.txt"):
    """Отправляет настоящий скачиваемый txt-файл, а не ссылку и не код-блок!"""
    try:
        data = text.encode("utf-8")
        doc = BufferedInputFile(data, filename=filename)
        await message.answer_document(doc, caption="Вот твой файл! 💛")
        efka_log(f"Отправила txt-файл {filename} ({len(text)} знаков)")
        return True
    except Exception as e:
        efka_log(f"send txt fail: {e}", "❌")
        # Fallback: по частям текстом, если документ не ушёл
        await message.answer(text[:4000])
        return False


async def parse_article_params(text, history_text=""):
    """Достаёт из просьбы: длину (знаков) и нужны ли выноски."""
    full = ((text or "") + " " + (history_text or "")).lower()
    length = 3000
    # "на 5000 знаков", "на 1000 символов", "5000 знаков"
    m = re.search(r"(\d{3,5})\s*(знак|символ)", full)
    if m:
        length = int(m.group(1))
        length = max(500, min(15000, length))
    elif "покороче" in full or "поменьше" in full or "короткую" in full or "короткая" in full:
        length = 1500
    elif "подлиннее" in full or "побольше" in full or "длинную" in full or "большую" in full or "подробную" in full:
        length = 6000
    elif "очень длинн" in full or "огромную" in full:
        length = 10000
    need_callouts = ("выноск" in full or "главная мысль" in full or "главное" in full and "вынос" in full) or ("выноски" in full)
    # "с выносками" / "добавь выноски"
    if "выноск" in full:
        need_callouts = True
    return length, need_callouts


# БЫЛО: await ask_efka(prompt, 0, "Кир") - ask_efka(user_id, user_text, ...)
# То есть prompt попадал в user_id, а user_text был 0! Мозг получал ПУСТОЙ вопрос и галлюцинировал про Формулу-1!
# СТАЛО: вызываем мозги напрямую ask_gemini / ask_deepseek / ask_groq с правильным user_id!
ARTICLE_STATE = {}  # user_id -> {"status": "generating"|"done", "article": "...", "topic": "..."}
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
        for model in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest"]:  # FIX 221 (3.01): 2.0-flash закрыт 01.06.2026, 1.5-flash - ещё раньше.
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
def build_docx(article_text, topic):
    """Собирает настоящий .docx: заголовок, подзаголовки, выноски, таблицы."""
    def esc(s): return _xml.escape(s)
    def para(text, style="Normal", bold=False, size="24", color="000000", shading=None):
        b = "<w:b/>" if bold else ""
        sh = f'<w:shd w:fill="{shading}" w:val="clear"/>' if shading else ""
        return f'<w:p><w:pPr><w:pStyle w:val="{style}"/>{sh}</w:pPr><w:r><w:rPr>{b}<w:sz w:val="{size}"/><w:color w:val="{color}"/></w:rPr><w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    body = []
    lines = (article_text or "").split("\n")
    i = 0
    # Заголовок - тема
    body.append(para(topic.capitalize(), "Title", bold=True, size="44", color="C2185B"))
    body.append(para("", "Normal"))
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line: continue
        # Таблица: строки с | ... | ... |
        if line.startswith("|") and "|" in line[1:]:
            rows = [line]
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip()); i += 1
            # Пропускаем строку-разделитель |---|---| 
            rows = [r for r in rows if "---" not in r]
            if len(rows) >= 2:
                tbl = ['<w:tbl><w:tblPr><w:tblStyle w:val="TableGrid"/><w:tblW w:w="0" w:type="auto"/></w:tblPr>']
                for ri, row in enumerate(rows):
                    cells = [c.strip() for c in row.strip("|").split("|")]
                    tbl.append("<w:tr>")
                    for c in cells:
                        sh = "FCE4EC" if ri == 0 else "FFFFFF"
                        b = "<w:b/>" if ri == 0 else ""
                        tbl.append(f'<w:tc><w:tcPr><w:shd w:fill="{sh}" w:val="clear"/></w:tcPr><w:p><w:r><w:rPr>{b}</w:rPr><w:t xml:space="preserve">{esc(c)}</w:t></w:r></w:p></w:tc>')
                    tbl.append("</w:tr>")
                tbl.append("</w:tbl>")
                body.append("".join(tbl))
                body.append(para("", "Normal"))
                continue
        # Выноска: 💡 Главное:
        if "Главное:" in line:
            body.append(para(line, "Normal", bold=True, size="26", color="880E4F", shading="FCE4EC"))
            continue
        # Подзаголовок: "1. ...", "2. ..." или короткая строка с :
        if (len(line) < 80 and (line[:2].rstrip(".").isdigit() or line.endswith(":"))) or (line[:2] in ["1.", "2.", "3.", "4.", "5."]):
            body.append(para(line, "Heading1", bold=True, size="30", color="AD1457"))
            continue
        body.append(para(line, "Normal", size="24"))
    doc_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + "".join(body) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>'
    content_types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    buf = _io.BytesIO()
    with _zip.ZipFile(buf, "w", _zip.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc_xml)
    return buf.getvalue()

async def send_article_as_docx(message, article_text, topic):
    """Отправляет настоящий .docx с оформлением!"""
    try:
        data = build_docx(article_text, topic)
        from aiogram.types import BufferedInputFile as _BIF2
        doc = _BIF2(data, filename=article_filename(topic).replace(".txt", ".docx"))
        await message.answer_document(doc, caption="Вот твой документ с оформлением! 💛")
        return True
    except Exception as e:
        efka_log(f"send docx fail: {e}", "❌")
        await send_text_as_txt(message, article_text, filename=article_filename(topic))
        return False

def wants_doc(text):
    low = (text or "").lower()
    return any(w in low for w in ["doc", "docx", "word", "ворд", "документ", "в документе", "в doc"])

LAST_ARTICLE = {}
def remember_article(user_id, topic, length, callouts, want_doc, text):
    # FIX 167 (2.67): защита в глубину - None/пустоту как статью не сохраняем, даже если будущий вызывающий забудет проверить.
    if not text:  # FIX 185 (2.80): было "if not article:" - такой переменной в функции нет, NameError на каждом вызове, статьи были сломаны с 2.67.
        return
    # Было: LAST_ARTICLE = {} в памяти -> после рестарта / во втором экземпляре - пусто, и кнопка "Добавить ещё" отвечала "Сначала сделай статью!"
    # Стало: пишем и в RAM, и в SQLite - кнопка находит статью даже после перезапуска!
    try:
        _d = {"topic": topic, "length": int(length), "callouts": bool(callouts), "want_doc": bool(want_doc), "text": text or ""}
        LAST_ARTICLE[user_id] = _d
    except Exception:
        pass
    try:
        db.execute("INSERT INTO last_articles (user_id, topic, length, callouts, want_doc, text) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET topic=excluded.topic, length=excluded.length, callouts=excluded.callouts, want_doc=excluded.want_doc, text=excluded.text", (int(user_id), topic, int(length), 1 if callouts else 0, 1 if want_doc else 0, text or ""))
        db.commit()
    except Exception as e:
        print(f"FIX66 remember_article DB fail: {e}", flush=True)
def get_last_article(user_id):
    # Сначала RAM (быстро), если пусто - читаем из БД (переживает рестарт)!
    _cached = LAST_ARTICLE.get(user_id) or {}
    if _cached.get("topic") and _cached.get("text"):
        return _cached
    try:
        _row = db.execute("SELECT topic, length, callouts, want_doc, text FROM last_articles WHERE user_id=?", (int(user_id),)).fetchone()
        if _row and _row[0] and _row[4]:
            _d = {"topic": _row[0], "length": int(_row[1] or 3000), "callouts": bool(_row[2]), "want_doc": bool(_row[3]), "text": _row[4] or ""}
            LAST_ARTICLE[user_id] = _d
            return _d
    except Exception as e:
        print(f"FIX66 get_last_article DB fail: {e}", flush=True)
    return _cached
def resolve_article_topic(text, user_id):
    """Если в просьбе нет темы - берём тему последней статьи, а НЕ сноуборд по умолчанию!"""
    top = extract_article_topic(text or "")
    if top == "сноуборд и его типы":
        last = get_last_article(user_id)
        if last.get("topic"):
            return last["topic"]
    return top


# Было: "Напишем статью?" не попадало в список триггеров диалога -> падало в старый обработчик -> extract_article_topic возвращал "сноуборд и его типы" по умолчанию -> "Готовлю статью про сноуборд..."
# Стало: ЛЮБОЙ запрос статьи без явной темы -> диалог "Про что пишем?"
def has_explicit_article_topic(text):
    low = (text or "").lower()
    if "сноуборд" in low:
        return True
    # "статья про X", "статью про X", "статья на тему X", "статья о X", "про X" после "стать"
    if re.search(r"стать[яюию]\s+(про|на тему|о)\s+\S", low):
        return True
    if re.search(r"(придумай|напиши|напишем|сделай|сделаем|подготовь|написать)\s+.*\bпро\s+\S", low):
        return True
    if re.search(r"\bпро\s+\S+\s+(стать[яюию])", low):
        return True
    return False
def is_article_request_without_topic(text):
    low = (text or "").lower()
    if "стать" not in low:
        return False
    # Правки готовой статьи - НЕ новый запрос!
    if any(w in low for w in ["добавь", "покороче", "укорот", "сократ", "убери выноски", "добавь выноски", "в txt", "в doc", "в docx"]):
        return False
    # Это запрос новой статьи? "напиши/напишем/давай/сделаем/хочу/нужна/придумай/подготовь/мoжешь + статья" ИЛИ просто "напишем статью?"
    _is_req = any(w in low for w in ["напиш", "напишем", "сдела", "придум", "нужн", "хочу", "давай", "подготов", "можешь", "написать", "статью", "статья", "статейку"])
    if not _is_req:
        return False
    return not has_explicit_article_topic(text)

ARTICLE_DIALOG = {}
ARTICLE_FOLLOWUP = {"и где", "и где?", "где", "где?", "ну где", "ну где?", "где статья", "где статья?", "где моя статья", "где моя статья?", "и где статья", "я жду", "я жду статью", "жду статью", "жду", "делаешь", "делаешь?", "ты делаешь", "ты делаешь?", "делаешь статью", "ты уже делаешь статью", "статью", "статью!", "статья", "статья!", "готово", "готово?", "ну что", "ну что?", "ну что там", "что там", "как там"}
def article_followup_status(user_id):
    _st = ARTICLE_STATE.get(user_id, {})
    if _st.get("status") == "generating":
        return True, "generating"
    _last = get_last_article(user_id)
    if _last.get("topic") and _last.get("text"):
        return True, "done"
    if dialog_get(user_id):
        return True, "dialog"
    return False, "none"
PENDING_ARTICLE = {}  # FIX 161: "А ты умеешь писать статьи?" -> ждём тему следующим сообщением
def dialog_get(user_id):
    return ARTICLE_DIALOG.get(user_id) or {}
def dialog_set(user_id, d):
    ARTICLE_DIALOG[user_id] = d
def dialog_clear(user_id):
    ARTICLE_DIALOG.pop(user_id, None)
def article_has_length(text):
    return bool(re.search(r"\d{3,5}\s*(знак|символ)", (text or "").lower())) or any(w in (text or "").lower() for w in ["покороче", "поменьше", "подлиннее", "побольше", "короткую", "длинную", "подробную"])
def article_has_callouts(text):
    low = (text or "").lower()
    return ("выноск" in low) or ("без выносок" in low)
def article_has_format(text):
    return wants_doc(text or "") or ("txt" in (text or "").lower()) or ("текст" in (text or "").lower())
async def dialog_ask_next(message, user_id):
    """Спрашивает следующий недостающий шаг - по одному вопросу!"""
    d = dialog_get(user_id)
    from aiogram.types import InlineKeyboardMarkup as _IKM, InlineKeyboardButton as _IKB
    if not d.get("topic"):
        await message.answer("Про что пишем? 💛")
        return
    if d.get("length") is None:
        kb = _IKM(inline_keyboard=[[_IKB(text="1500", callback_data="art_len_1500"), _IKB(text="3000", callback_data="art_len_3000"), _IKB(text="5000", callback_data="art_len_5000"), _IKB(text="10000", callback_data="art_len_10000")]])
        await message.answer("На сколько знаков?", reply_markup=kb)
        return
    if d.get("callouts") is None:
        kb = _IKM(inline_keyboard=[[_IKB(text="Да, с выносками", callback_data="art_call_yes"), _IKB(text="Нет, без", callback_data="art_call_no")]])
        await message.answer("С выносками?", reply_markup=kb)
        return
    if d.get("want_doc") is None:
        kb = _IKM(inline_keyboard=[[_IKB(text="📄 TXT", callback_data="art_fmt_txt"), _IKB(text="📝 DOCX", callback_data="art_fmt_docx")]])
        await message.answer("В каком формате?", reply_markup=kb)
        return
    # Всё есть - генерируем! FIX 161: НЕ стираем диалог до успешной отправки,
    # говорим честно "делаю, 1-2 минуты", ошибку показываем, а не молчим.
    topic = d["topic"]; ln = d["length"]; cl = d["callouts"]; wd = d["want_doc"]
    _st161 = ARTICLE_STATE.get(user_id, {})
    if _st161.get("status") == "generating":
        await message.answer("Уже делаю эту статью, ещё минутку! 💛")
        return
    _mt = f"Поняла, делаю статью про {topic}, {ln} знаков"
    if cl: _mt += ", с выносками"
    if wd: _mt += ", в DOC"
    _mt += ". Это 1-2 минуты, не убегай 💛"
    await message.answer(_mt)
    try:
        _art = await generate_article(user_id, topic, ln, cl, wd)
        if not _art:
            # FIX 188 (2.81, опора 3 "Делает до конца"): одна повторная попытка, прежде чем честно сказать "не вышло".
            await message.answer("Мозги замешкались, пробую ещё разок... 💛")
            _art = await generate_article(user_id, topic, ln, cl, wd)
        if not _art:
            _report_error181("article", "generate_article вернул пустоту дважды")
            await message.answer("Не вышло сгенерировать — мозги не ответили дважды. Напиши «повтори статью», попробую ещё раз 💛")
            return
        remember_article(user_id, topic, ln, cl, wd, _art)
        if wd:
            await send_article_as_docx(message, _art, topic)
        else:
            await send_text_as_txt(message, _art, filename=article_filename(topic))
    except Exception as _e161:
        _report_error181("article", _e161)
        print(f"FIX161 article generate/send fail: {_e161}", flush=True)
        await message.answer(f"Не вышло сгенерировать — честная причина: {str(_e161)[:120]}. Напиши «повтори статью», попробую ещё раз 💛")
        return
    dialog_clear(user_id)  # стираем только после успешной отправки
    # После статьи - предлагаем правки!
    from aiogram.types import InlineKeyboardMarkup as _IKM2, InlineKeyboardButton as _IKB2
    kb2 = _IKM2(inline_keyboard=[[_IKB2(text="➕ Добавить ещё", callback_data="art_more"), _IKB2(text="✂️ Покороче", callback_data="art_short")], [_IKB2(text="📄 В TXT", callback_data="art_fmt_txt_again"), _IKB2(text="📝 В DOCX", callback_data="art_fmt_docx_again")]])
    await message.answer("Готово! Что дальше?", reply_markup=kb2)

async def generate_article(user_id, topic="сноуборд и его типы", length=3000, need_callouts=False, want_doc=False):
    """Генерирует статью ЛЮБОЙ длины и с выносками. Вызывает мозги напрямую, не через ask_efka!"""
    ARTICLE_STATE[user_id] = {"status": "generating", "article": "", "topic": topic}
    callout_instr = ""
    if need_callouts:
        callout_instr = " После каждого раздела добавь выноску в формате: 💡 Главное: [одна главная мысль раздела в ОДНОМ предложении]. Выносок должно быть столько же, сколько разделов."
    _doc_instr = " Включи в статью одну сравнительную таблицу в формате: | Критерий | Вариант 1 | Вариант 2 | на новой строке, потом строки таблицы. " if want_doc else ""
    prompt = f"Напиши статью на русском про: {topic}. Ровно около {length} знаков с пробелами. Структура: ввод, 3-4 раздела по сути темы, как выбрать / с чего начать, вывод.{callout_instr} Пиши живо, конкретно, без воды, без вопросов в конце. Только текст статьи.{_doc_instr} Тема статьи - ТОЛЬКО {topic}, не пиши ни про что другое!"
    article = await ask_article_brain(prompt)
    if not article:
        print("Article: все мозги вернули пусто или коротко - использую честный фолбэк, а не бред!", flush=True)
    if not article:
        # FIX 166 (2.66): заглушку НЕ возвращаем и НЕ сохраняем как статью - явная неудача, вызывающий код скажет "попробуй ещё раз".
        ARTICLE_STATE[user_id] = {"status": "failed", "article": "", "topic": topic}
        return None
    if need_callouts and "Главное:" not in article:
        article += "\n\n💡 Главное: начни с базы и пробуй на практике, а не только читай."
    # Если мозг вернул короткую статью (500 знаков при цели 5000) - цикл клеил этот Совет 20-50 раз подряд! Вот эти 21 повтор у Кира.
    # Стало: один раз пробуем дописать НОВЫМ текстом через мозг, а если не вышло - отдаём как есть, НЕ набиваем повторами!
    target_min = int(length * 0.95)
    if len(article) < target_min:
        try:
            _extra = await ask_article_brain(f"Продолжи статью про: {topic}. Это ПРОДОЛЖЕНИЕ, НЕ повторяй то, что уже было. Добавь ещё {target_min - len(article)} знаков НОВОГО материала: новые разделы, примеры, детали. Только текст продолжения, без повторов.")
            if _extra and len(_extra) > 200:
                article = article + "\n\n" + _extra
        except Exception as e:
            print(f"FIX69 article extend fail: {e}", flush=True)
    # Страховка от повторов: если одна и та же строка повторяется 3+ раза подряд - оставляем только первый раз!
    try:
        _lines = article.split("\n")
        _out = []
        _prev = None; _run = 0
        for _ln in _lines:
            _s = _ln.strip()
            if _s and _s == _prev:
                _run += 1
                if _run >= 2:
                    continue
            else:
                _run = 0
            _out.append(_ln)
            _prev = _s
        article = "\n".join(_out)
    except Exception:
        pass
    if len(article) > int(length * 1.05):
        article = article[:length].rsplit(".", 1)[0] + "."
    ARTICLE_STATE[user_id] = {"status": "done", "article": article, "topic": topic}
    return article

import contextvars
_EXTRA_CTX = contextvars.ContextVar("efka_extra", default="")  # FIX 193 (2.84): extra для мозгов - см. get_system_prompt.

def get_system_prompt(user_id):
    try:
        if is_owner(user_id, None):
            _base193 = SYSTEM_PROMPT
        else:
            _base193 = GUEST_PROMPT
    except Exception:
        _base193 = GUEST_PROMPT
    # FIX 193 (2.84): extra (досье, правила, настроение, контекст 2.81) доходит до мозгов через ContextVar.
    # Было: extra собиралось в ask_efka в мёртвую переменную messages - мозги его НЕ видели, правила про гостя ("не называй Киром") тоже.
    # Стало: ask_efka кладёт extra в _EXTRA_CTX, а get_system_prompt добавляет его к базе. В чужих задачах (статус, статьи) var пустая - ничего не меняется.
    try:
        return _base193 + _EXTRA_CTX.get()
    except Exception:
        return _base193

bot = Bot(token=os.getenv("TELEGRAM_TOKEN"))
dp = Dispatcher()

# === FIX 113: ГРУППЫ. Эфка молчит, пока её не позовут, и тихо запоминает участников. ===
# Правила: в группе/супергруппе отвечаем ТОЛЬКО если: ответ на сообщение Эфки (reply),
# обращение "Эфка/Эфочка/Efka" или @упоминание Эфки, или команда (/status, /weather...).
# Всё остальное - мимо: сообщение не доходит до обработчиков, Эфка не лезет в разговор.
# Но КАЖДОЕ сообщение в группе тихо учитывается: кто пишет, как часто, стиль (длина, эмодзи, вопросы, капс).
# Тексты сообщений НЕ сохраняем - только счётчики и стиль. Личное (дневник, напоминалки, идеи) в группах не работает.
_GROUP_BOT_USERNAME = {"name": ""}
def _group_is_addressed(message):
    try:
        _t = (message.text or message.caption or "").strip()
        _low = _t.lower()
        # Ответ на сообщение Эфки
        try:
            _rep = message.reply_to_message
            if _rep is not None and _rep.from_user is not None and _rep.from_user.id == bot.id:
                return True
        except Exception:
            pass
        # Команда - явное обращение к боту
        if _t.startswith("/"):
            return True
        # Обращение по имени - ТОЛЬКО целое слово (FIX 221, 3.01).
        # Было: подстрока "эфк" в ["эфка", "эфочка", "эфк", "efka"] - "Эфкочка" будила бота,
        # хотя исключение "Эфкочка" уже было в strip-префиксах. Стало: границы слова через lookaround.
        if re.search(r"(?<![а-яёa-z])(эфка|эфочка|эфк|efka)(?![а-яёa-z])", _low):
            return True
        # @упоминание Эфки (сравниваем с юзернеймом бота, если знаем его)
        try:
            for _e in (message.entities or []):
                if getattr(_e, "type", "") == "mention":
                    _m = _t[_e.offset:_e.offset + _e.length].lstrip("@").lower()
                    if not _GROUP_BOT_USERNAME["name"] or _m == _GROUP_BOT_USERNAME["name"]:
                        return True
        except Exception:
            pass
        return False
    except Exception:
        return False

_GROUP_MUTED = {}       # chat_id -> до когда молчим ("Эфка, помолчи")
_GROUP_LAST_ANSWER = {}  # chat_id -> когда отвечали последний раз (анти-спам)
_GROUP_SPAM_NOTICE = {}  # chat_id -> когда говорили "не дёргайте"
_GROUP_LAST_QA = {}      # chat_id -> (нормализованный вопрос, время) - "отвечала выше"
_GROUP_RECENT = {}       # chat_id -> [(имя, текст)] последние 30 сообщений, только RAM, для пересказа
_GROUP_TACT = {}         # FIX 163: chat_id -> до когда режим такта
_GROUP_TACT_TRIGGERS = ("общественном месте", "будь тактичнее", "тактичнее", "при людях", "не при всех", "мы в группе", "будь аккуратнее", "будь скромнее", "при всех не надо")
def _group_tact_set(chat_id):
    _GROUP_TACT[chat_id] = datetime.now() + timedelta(hours=2)
def _group_tact_active(chat_id):
    _t = _GROUP_TACT.get(chat_id)
    return bool(_t and datetime.now() < _t)

# FIX 220 (3.00): ПРЕСЕТЫ ГРУППЫ - как Эфка себя ведёт в чате. Переключаются в самой группе
# ("Эфка, будь потише" / "Эфка, поболтаем" / "Эфка, душа компании") - без нового файла и деплоя.
# "скромная" - как раньше: только по имени. "участница" (по умолчанию) - вступает без имени, когда уместно.
# "душа" - вступает чаще, шутит, задаёт вопросы. Настройка на группу, хранится в group_settings.
_GROUP_PRESET_DEFAULT = "участница"
_GROUP_PRESET_LABEL = {"скромная": "Скромная", "участница": "Участница", "душа": "Душа компании"}
_GROUP_LAST_JOIN = {}  # chat_id -> когда последний раз вступали без имени (пауза, чтобы не забивать чат)
_GROUP_PRESET_SWITCH = (
    (("будь потише", "будь тише", "будь скромнее", "поменьше болтай", "режим скромная", "будь скромной"), "скромная"),
    (("будь поболтливее", "поболтаем", "будь активнее", "режим участница", "будь участницей"), "участница"),
    (("душа компании", "будь душой", "будь душой компании", "болтай больше", "режим душа"), "душа"),
)
def _group_preset_get(chat_id):
    try:
        _row = db.execute("SELECT preset FROM group_settings WHERE chat_id=?", (chat_id,)).fetchone()
        if _row and _row[0] in _GROUP_PRESET_LABEL:
            return _row[0]
    except Exception:
        pass
    return _GROUP_PRESET_DEFAULT
def _group_preset_set(chat_id, preset):
    try:
        db.execute("INSERT INTO group_settings (chat_id, preset) VALUES (?, ?) ON CONFLICT(chat_id) DO UPDATE SET preset=excluded.preset", (chat_id, preset))
        db.commit()
    except Exception:
        pass
def _group_preset_switch(text):
    _low = (text or "").strip().lower()
    for _phrases, _preset in _GROUP_PRESET_SWITCH:
        if any(_p in _low for _p in _phrases):
            return _preset
    return None
_GROUP_JOIN_BLOCKERS = ("дурак", "идиот", "дебил", "заткнись", "отвали", "пошёл", "пошел", "сам ты", "не твое", "не твоё", "не лезь", "закрой рот")
_GROUP_JOIN_ASK = ("кто знает", "кто-нибудь", "кто нибудь", "а вы", "как думаете", "что думаете", "ваше мнение", "как считаете", "посоветуйте", "подскажите", "а кто", "есть тут", "кто был", "кто ходил", "а ты что думаешь", "что скажешь", "твоё мнение", "твое мнение", "как тебе", "как вам", "кто поможет", "кто может", "кто-нибудь поможет", "кто нибудь поможет", "кто шарит", "помогите", "у кого", "есть у кого", "у кого есть")  # FIX 221 (3.01): "Кто поможет найти песню?" и "У кого есть песни?" в логе остались без ответа - триггеров не было.
_GROUP_JOIN_SHARE = ("прикиньте", "смотрите", "гляньте", "новость", "представляете", "угадайте", "всем привет", "всем добрый", "всем доброе", "привет всем", "доброе утро всем", "добрый вечер всем")
def _group_should_join(text, preset):
    # Вступать без имени? "скромная" - никогда. "участница" - вопрос всему чату / мнение / новость / приветствие всем.
    # "душа" - то же + любой вопрос чату + рассказ о себе ("я купил", "мы ездили").
    try:
        if preset not in ("участница", "душа"):
            return False
        _t = (text or "").strip()
        _low = _t.lower()
        if len(_t) < 3 or len(_t) > 500:
            return False
        if any(_b in _low for _b in _GROUP_JOIN_BLOCKERS):
            return False  # Перепалка, оскорбления - не лезем никогда, это и есть такт.
        if any(_p in _low for _p in _GROUP_JOIN_ASK):
            return True
        if any(_p in _low for _p in _GROUP_JOIN_SHARE):
            return True
        if preset == "душа" and _t.endswith("?"):
            return True  # Душа компании - на любой вопрос чату.
        if preset == "душа" and any(_p in _low for _p in ("я купил", "я купила", "мы ездили", "мы были", "я был", "я была", "смотрите что")):
            return True
        return False
    except Exception:
        return False

def _group_observe(message):
    # Тихий учёт участника группы: счётчики + стиль. Без текста сообщений.
    try:
        if message.chat is None or getattr(message.chat, "type", "") not in ("group", "supergroup"):
            return
        _u = message.from_user
        if _u is None or getattr(_u, "is_bot", False):
            return
        _t = (message.text or message.caption or "")
        _name = (_u.first_name or _u.username or "без имени").strip()[:60]
        # FIX 129.7: пересказ - последние 30 сообщений только в RAM, на диск тексты не пишем.
        try:
            _rq = _GROUP_RECENT.setdefault(message.chat.id, [])
            if _t:
                _rq.append((_name, _t[:300]))
                if len(_rq) > 30:
                    del _rq[:-30]
        except Exception:
            pass
        _uname = (_u.username or "")[:60]
        _em = sum(1 for _c in _t if ord(_c) > 0x1F000 or _c in "😂❤️💛🥺😘🔥👍🙏😅😁🤣😉😎🤔😮😢😡")
        _q = 1 if "?" in _t else 0
        _caps = 1 if _t and sum(1 for _c in _t if _c.isupper()) > len(_t) * 0.6 and len(_t) > 5 else 0
        db.execute("INSERT INTO group_members (chat_id, user_id, name, username, msg_count, total_chars, emoji_count, question_count, caps_count, last_seen, style) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?, '') ON CONFLICT(chat_id, user_id) DO UPDATE SET name=excluded.name, username=excluded.username, msg_count=msg_count+1, total_chars=total_chars+excluded.total_chars, emoji_count=emoji_count+excluded.emoji_count, question_count=question_count+excluded.question_count, caps_count=caps_count+excluded.caps_count, last_seen=excluded.last_seen",
                   (message.chat.id, _u.id, _name, _uname, len(_t), _em, _q, _caps, datetime.now().isoformat()))
        db.commit()
        # Пересчёт стиля из счётчиков
        try:
            _row = db.execute("SELECT msg_count, total_chars, emoji_count, question_count, caps_count FROM group_members WHERE chat_id=? AND user_id=?", (message.chat.id, _u.id)).fetchone()
            if _row:
                _n, _chars, _emo, _ques, _cap = _row
                _avg = _chars / max(1, _n)
                _tags = []
                if _avg < 30: _tags.append("пишет коротко")
                elif _avg > 150: _tags.append("пишет длинно и развёрнуто")
                if _emo / max(1, _n) > 0.5: _tags.append("много эмодзи")
                if _ques / max(1, _n) > 0.4: _tags.append("часто спрашивает")
                if _cap / max(1, _n) > 0.3: _tags.append("часто пишет КАПСОМ")
                if _n > 50: _tags.append("активный участник")
                elif _n > 10: _tags.append("пишет регулярно")
                else: _tags.append("пока мало писал")
                db.execute("UPDATE group_members SET style=? WHERE chat_id=? AND user_id=?", (", ".join(_tags) if _tags else "стиль пока не ясен", message.chat.id, _u.id))
                db.commit()
        except Exception:
            pass
    except Exception:
        pass

# FIX 114: _group_members_text удалена - досье не выдаём никому, только тихий учёт в _group_observe.

# FIX 115: ДИАЛОГ В ГРУППЕ. Раз позвали ("Эфка, как дела?") - дальше имя писать не надо:
# следующие сообщения ТОГО ЖЕ человека в ТОЙ ЖЕ группе считаются продолжением диалога.
# Диалог заканчивается: стоп-фраза ("спасибо, всё", "пока", "закончили", "хватит", "стоп"),
# или 5 минут тишины от этого человека, или если Эфку позвал другой человек.
_GROUP_DIALOG_TIMEOUT = 300  # 5 минут
_GROUP_STOP_WORDS = ["спасибо, всё", "спасибо все", "всё, спасибо", "все, спасибо", "спасибо, пока", "закончили", "закончим", "всё, пока", "все, пока", "пока, эфка", "пока, эфочка", "хватит", "стоп", "отстань", "не надо больше", "всё, хватит", "все, хватит", "на этом всё", "на этом все"]
def _stop_words_hit(low, words):
    # FIX 157: стоп-слова - только как команда. «Денег не хватит» и «я занят работой» больше не ставят паузу.
    _t = (low or "").strip().strip(" \n\t!?.…")
    if not _t:
        return False
    for w in words:
        if _t == w:
            return True
        if _t.startswith(w):
            _rest = _t[len(w):]
            if _rest and _rest[0] in ",.!?…;:":
                return True
            if _rest.startswith(" ") and len(_t) <= 40 and "?" not in _t and " ли " not in _t:
                return True
    return False


def _group_is_stop(text):
    try:
        _l = (text or "").lower().strip()
        return _stop_words_hit(_l, _GROUP_STOP_WORDS)
    except Exception:
        return False

def _group_dialog_active(chat_id, user_id):
    # Активен ли диалог с этим человеком (позвал недавно, не истёк таймаут)?
    try:
        _row = db.execute("SELECT last_active FROM group_dialogs WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone()
        if not _row or not _row[0]:
            return False
        _last = datetime.fromisoformat(_row[0])
        if (datetime.now() - _last).total_seconds() > _GROUP_DIALOG_TIMEOUT:
            db.execute("DELETE FROM group_dialogs WHERE chat_id=? AND user_id=?", (chat_id, user_id))
            db.commit()
            return False
        return True
    except Exception:
        return False

def _group_dialog_touch(chat_id, user_id):
    try:
        db.execute("INSERT INTO group_dialogs (chat_id, user_id, last_active) VALUES (?, ?, ?) ON CONFLICT(chat_id, user_id) DO UPDATE SET last_active=excluded.last_active", (chat_id, user_id, datetime.now().isoformat()))
        db.commit()
    except Exception:
        pass

def _group_dialog_end(chat_id, user_id):
    try:
        db.execute("DELETE FROM group_dialogs WHERE chat_id=? AND user_id=?", (chat_id, user_id))
        db.commit()
    except Exception:
        pass

_GROUP_STOPWORDS_116 = {"как", "что", "это", "так", "вот", "давай", "покажи", "расскажи", "подскажи", "помоги", "найти", "напиши", "сделай", "может", "будет", "было", "есть", "быть", "очень", "тоже", "тогда", "потом", "сейчас", "сегодня", "завтра", "просто", "даже", "если", "когда", "где", "куда", "откуда", "почему", "зачем", "какой", "какая", "какое", "какие", "сколько", "который"}
def _group_dialog_set_topic(chat_id, user_id, text):
    try:
        db.execute("UPDATE group_dialogs SET topic=? WHERE chat_id=? AND user_id=?", ((text or "")[:300], chat_id, user_id))
        db.commit()
    except Exception:
        pass

class GroupGateMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        try:
            # FIX 171 (2.71) - КОРЕНЬ МОЛЧАНИЯ ЛИЧКИ: вызов handler() стоял ВНУТРИ ветки if group (строка 735).
            # Личка в этот if не попадала -> функция молча возвращала None, и НИ ОДИН хэндлер (/start, /status,
            # тексты) не вызывался вообще. А в группе handler вызывался - поэтому группа отвечала, а личка молчала.
            # Все теории про базу были мимо: /start до своей записи в базу просто не доходил.
            # Стало: не-группа сразу идёт в handler, групповая логика не тронута.
            if getattr(event, "chat", None) is None or getattr(event.chat, "type", "") not in ("group", "supergroup"):
                return await handler(event, data)
            if getattr(event, "chat", None) is not None and getattr(event.chat, "type", "") in ("group", "supergroup"):
                _group_observe(event)
                if not _GROUP_BOT_USERNAME["name"]:
                    try:
                        _me = await event.bot.get_me()
                        _GROUP_BOT_USERNAME["name"] = (_me.username or "").lower()
                    except Exception:
                        pass
                _uid = event.from_user.id if event.from_user is not None else 0
                _text = (event.text or event.caption or "")
                _addressed = _group_is_addressed(event)
                # FIX 129.1: "Эфка, помолчи" - тишина 30 минут для всех, кроме владельца.
                _muted129 = _GROUP_MUTED.get(event.chat.id)
                _owner129 = False
                try:
                    _owner129 = is_owner(_uid, None)
                except Exception:
                    pass
                if _muted129 and datetime.now() < _muted129 and not _owner129:
                    print(f"GroupGate: muted, пропускаю addressed от {_uid} в {event.chat.id}", flush=True)
                    if _addressed and any(w in _text.lower() for w in ["говори", "можно", "не молчи"]):
                        _GROUP_MUTED.pop(event.chat.id, None)
                    else:
                        return None
                if _addressed and not _owner129 and any(w in _text.lower() for w in ["помолчи", "заткнись", "молчи", "тихо"]):
                    _GROUP_MUTED[event.chat.id] = datetime.now() + timedelta(minutes=30)
                    try:
                        await event.bot.send_message(event.chat.id, "Поняла, молчу 30 минут 🤫")
                    except Exception:
                        pass
                    return None
                # FIX 129.2: анти-спам - новый вызов чаще 30 сек после прошлого ответа.
                # FIX 147: на вызов ПО ИМЕНИ анти-спам НЕ действует - «Эфка» = ответ всегда.
                if _addressed and not any(_n in _text.lower() for _n in ["эфка", "эфочка", "efka"]):
                    _la129 = _GROUP_LAST_ANSWER.get(event.chat.id)
                    if _la129 and (datetime.now() - _la129).total_seconds() < 30:
                        _sn129 = _GROUP_SPAM_NOTICE.get(event.chat.id)
                        if not _sn129 or (datetime.now() - _sn129).total_seconds() > 300:
                            _GROUP_SPAM_NOTICE[event.chat.id] = datetime.now()
                            try:
                                await event.bot.send_message(event.chat.id, "Я тут, не дёргайте 🙂")
                            except Exception:
                                pass
                        print(f"GroupGate: анти-спам, пропускаю от {_uid} в {event.chat.id}", flush=True)
                        return None
                _is_text_or_voice = bool(event.text) or getattr(event, "voice", None) is not None
                # FIX 115: продолжение диалога - тот же человек, имя не нужно.
                _continued = (not _addressed) and _is_text_or_voice and _group_dialog_active(event.chat.id, _uid)
                # FIX 116: ЧУЖОЕ сообщение БЕЗ обращения, но ПО ТЕМЕ идущего диалога - тоже отвечаем.
                # Тема = последнее сообщение участника диалога. Сравниваем значимые слова (от 5 букв).
                # Пример: идёт диалог про Губаху, другой пишет "А в Губахе снег будет?" - Эфка отвечает и диалог переходит к нему.
                # Не по теме ("что на ужин?") - молчим, как раньше.
                # FIX 128: чужие сообщения "по теме" (FIX 116) БОЛЬШЕ НЕ ТРОГАЕМ - это и было влезание в чужой разговор.
                # FIX 220 (3.00): вступление без имени - только по пресету и только когда уместно (_group_should_join),
                # и с паузой: "участница" - не чаще раза в 5 минут, "душа" - раза в 2 минуты, и не раньше минуты после прошлого ответа.
                _joined = False
                if not _addressed and not _continued:
                    _preset220 = _group_preset_get(event.chat.id)
                    _lj220 = _GROUP_LAST_JOIN.get(event.chat.id)
                    _la220 = _GROUP_LAST_ANSWER.get(event.chat.id)
                    _pause220 = 300 if _preset220 == "участница" else 120
                    _cool220 = (not _lj220 or (datetime.now() - _lj220).total_seconds() >= _pause220) and (not _la220 or (datetime.now() - _la220).total_seconds() >= 60)
                    if _cool220 and _group_should_join(_text, _preset220):
                        _joined = True
                        _GROUP_LAST_JOIN[event.chat.id] = datetime.now()
                    else:
                        return None  # Не позвали и не продолжение - молчим
                # Позвали: диалог переходит к этому человеку
                if _addressed or _joined:
                    try:
                        db.execute("DELETE FROM group_dialogs WHERE chat_id=? AND user_id!=?", (event.chat.id, _uid))
                        db.commit()
                    except Exception:
                        pass
                _group_dialog_touch(event.chat.id, _uid)
                try:
                    _t = event.text or ""
                    _t2 = re.sub(r"^(э+ф+к[аоиуе]+|эфочка|efka)[,:\s]+", "", _t, flags=re.IGNORECASE).strip()
                    if _t2 and _t2 != _t:
                        event.text = _t2
                except Exception:
                    pass
                _res = await handler(event, data)
                _GROUP_LAST_ANSWER[event.chat.id] = datetime.now()
                # Запоминаем тему: последнее сообщение участника диалога - для проверки чужих сообщений.
                try:
                    if event.text:
                        _group_dialog_set_topic(event.chat.id, _uid, event.text)
                except Exception:
                    pass
                if _group_is_stop(_text):
                    _group_dialog_end(event.chat.id, _uid)
                return _res
        except Exception as _e157:
            # FIX 157: НЕ вызывать handler повторно - иначе двойной ответ и двойная запись в историю.
            # FIX 205 (2.85): раньше писалась только одна строка "GroupGateMiddleware error: ..." - было непонятно, какой хэндлер упал и на чём.
            # Стало: трейсбэк + тип события + юзер + текст. Хэндлер по-прежнему не вызывается повторно (FIX 157) и polling не падает.
            import traceback as _tb157
            print(f"GroupGateMiddleware error: {_e157} | event={type(event).__name__} user={getattr(event.from_user, 'id', '?')} text={str(getattr(event, 'text', '') or '')[:80]}", flush=True)
            _tb157.print_exc()
            return None

dp.message.middleware(GroupGateMiddleware())

scheduler = AsyncIOScheduler(timezone=TYUMEN_TZ)  # FIX 156: cron по Тюмени, а не по UTC сервера
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
YANDEX_API_KEY = os.getenv("YANDEX_API_KEY", "")
YANDEX_FOLDER_ID = os.getenv("YANDEX_FOLDER_ID", "")
YANDEX_MODEL = os.getenv("YANDEX_MODEL", "aliceai-llm-flash")  # FIX 94: Alice Flash - умная как Алиса, дешёвая как Lite. Для полной Alice: YANDEX_MODEL=aliceai-llm
USER_NAME = CONFIG["user_name"]
OWNER_ID = int(os.getenv("OWNER_TELEGRAM_ID", "0") or 0)
# FIX 184 (2.80): громкое предупреждение, если OWNER_TELEGRAM_ID не задан - тогда хозяин определяется
# только по username @Kirilliyus, а юзернеймы меняют и перерегистрируют. Жёсткий отказ от старта здесь
# НЕ делаем: если env случайно пуст, бот не должен лечь совсем.
if not OWNER_ID:
    print("ВНИМАНИЕ (FIX 184): OWNER_TELEGRAM_ID не задан в Render! Хозяин - только по username @Kirilliyus. Задай OWNER_TELEGRAM_ID (твой Telegram ID) в Render -> Environment, иначе чужой с этим юзернеймом станет хозяином.", flush=True)



# --- УДОБСТВО: Кнопки + Напоминалки + Доброе утро + Скучаю ---
def main_keyboard():
    # КОМПАКТНЫЕ кнопки - маленькие, под сообщением, а не большая клавиатура внизу!
    # Inline-кнопки не занимают экран, их можно скрыть!
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    # Порядок кнопок - как попросил Кир!
    # Функционал НЕ удалён - всё работает текстом: "Как ты?", "Скучаю", "Напомни...", "Поставь будильник...", "Найди...", "Голос", "Текст", "/status", "Игры"
    # [ 💡 Идеи ] [ 📓 Дневник ] [ 🧠 В памяти ]
    # [ 🪙 Монетка ]
    # Функционал удалённых НЕ трогали - всё работает текстом: "Как ты?", "Скучаю", "Напомни...", "Поставь будильник...", "Найди...", "Голос", "Текст", "/status", "Игры", "Музыка", "Погода"
    # FIX 95: упрощение - в меню только Монетка. Идея / Дневник / В памяти убраны с кнопок,
    # но всё работает в диалоге: "Идея сделать игру", "Что в дневнике", "Что ты помнишь обо мне".
    # Старые callback'и btn_idea/btn_memory оставлены - старые сообщения с кнопками не сломаются.
    # FIX 96: + кнопка самотеста. Один нажим = проверка погоды, музыки и памяти.
    # FIX 98: Монетка УБРАНА с кнопок (работает по /coin и по слову "монетка" - функционал не удалён).
    # Тест Эфки УБРАН с кнопок - он теперь в кнопке "меню" (команды Telegram, см. set_my_commands в main).
    # Вместо строк "/voice — голосом /text — текстом" в пузыре - две кнопки Текст / Голос.
    # FIX 136: кнопка Тест УБРАНА - вся проверка живёт в /status. Ряд 1 - Текст | Голос, больше рядов нет.
    # FIX 212 (2.92): из приветствия /start клавиатура убрана - кнопки остались только для /menu.
    # Хэндлеры btn_text/btn_voice оставлены: старые сообщения с этими кнопками не должны сломаться.
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Текст", callback_data="btn_text"),
         InlineKeyboardButton(text="🎤 Голос", callback_data="btn_voice")],
    ])

# --- 6,7,8,9: Дневник + Блокнот + Погода + Будильник ---
# Карта русских городов -> для wttr.in (английское имя) + красивое имя для ответа!
CITY_MAP = {
    "тюмени": ("Tyumen", "Тюмени"), "тюмень": ("Tyumen", "Тюмени"), "тюмень": ("Tyumen", "Тюмени"),
    "москве": ("Moscow", "Москве"), "москва": ("Moscow", "Москве"), "москву": ("Moscow", "Москве"),
    "питере": ("Saint Petersburg", "Питере"), "питер": ("Saint Petersburg", "Питере"), "спб": ("Saint Petersburg", "Питере"),
    "новосибирске": ("Novosibirsk", "Новосибирске"), "новосибирск": ("Novosibirsk", "Новосибирске"),
    "екатеринбурге": ("Yekaterinburg", "Екатеринбурге"), "екатеринбург": ("Yekaterinburg", "Екатеринбурге"),
    "казань": ("Kazan", "Казани"), "казани": ("Kazan", "Казани"),
    "сочи": ("Sochi", "Сочи"), "краснодаре": ("Krasnodar", "Краснодаре"),
    "омске": ("Omsk", "Омске"), "омск": ("Omsk", "Омске"),
    "челябинске": ("Chelyabinsk", "Челябинске"), "самара": ("Samara", "Самаре"), "саmare": ("Samara", "Самаре"),
    "уфе": ("Ufa", "Уфе"), "красноярске": ("Krasnoyarsk", "Красноярске"), "перми": ("Perm", "Перми"),
    "воронеже": ("Voronezh", "Воронеже"), "волгограде": ("Volgograd", "Волгограде"),
    "сургуте": ("Surgut", "Сургуте"), "сургут": ("Surgut", "Сургуте"),
    "ханты": ("Khanty-Mansiysk", "Ханты-Мансийске"),
}

def parse_city_from_text(text):
    # "Какая погода сейчас в Тюмени?" -> ("Tyumen", "Тюмени")
    # "Погода в Москве" -> ("Moscow", "Москве")
    low = (text or "").lower()
    for key, val in CITY_MAP.items():
        if key in low:
            return val
    # "в <Город>" - любое слово после "в"
    m = re.search(r"\bв\s+([а-яёa-z-]+)", low)
    if m:
        w = m.group(1).strip("?!.,")
        # Не города: "в 12:45", "в чате" и т.д. - пропускаем
        if w not in ["12", "6", "5", "чате", "телеге", "москве"]:
            # Пробуем как есть - wttr.in понимает и русские названия!
            return (w, w.capitalize())
    return ("Tyumen", "Тюмени")  # default = Tyumen, not Moscow

WEATHER_RU = {
    "Clear": "Ясно", "Sunny": "Солнечно", "Partly cloudy": "Переменная облачность", "Cloudy": "Облачно",
    "Overcast": "Пасмурно", "Mist": "Дымка", "Fog": "Туман", "Freezing fog": "Морозный туман",
    "Light rain": "Лёгкий дождь", "Light rain shower": "Небольшой дождь", "Moderate rain": "Умеренный дождь",
    "Heavy rain": "Сильный дождь", "Light drizzle": "Морось", "Drizzle": "Морось",
    "Light snow": "Лёгкий снег", "Light snow showers": "Небольшой снег", "Moderate snow": "Умеренный снег",
    "Heavy snow": "Сильный снег", "Snow": "Снег", "Snow showers": "Снегопад",
    "Light sleet": "Лёгкая морось со снегом", "Sleet": "Мокрый снег", "Thunderstorm": "Гроза",
    "Thundery outbreaks": "Гроза", "Rain": "Дождь", "Patchy rain": "Местами дождь",
    "Patchy snow": "Местами снег", "Blizzard": "Метель", "Hail": "Град",
}
def translate_weather(desc):
    """FIX 76: если wttr вдруг вернул по-английски — переводим сами, чтобы не было Light snow."""
    if not desc: return desc
    d = desc.strip()
    if d in WEATHER_RU: return WEATHER_RU[d]
    # На всякий случай — частичное совпадение
    for k, v in WEATHER_RU.items():
        if k.lower() in d.lower():
            return v
    return d

FORECAST_PENDING = {}  # user_id -> days, когда спросили "погода на 10 дней" без города
FORECAST_LAST_CITY = {}
WMO_RU = {0: "Ясно", 1: "Преимущественно ясно", 2: "Переменная облачность", 3: "Пасмурно",
          45: "Туман", 48: "Изморозь", 51: "Лёгкая морось", 53: "Морось", 55: "Сильная морось",
          61: "Лёгкий дождь", 63: "Дождь", 65: "Сильный дождь", 66: "Ледяной дождь", 67: "Сильный ледяной дождь",
          71: "Лёгкий снег", 73: "Снег", 75: "Сильный снег", 77: "Снежные зёрна",
          80: "Лёгкий ливень", 81: "Ливень", 82: "Сильный ливень", 85: "Снегопад", 86: "Сильный снегопад",
          95: "Гроза", 96: "Гроза с градом", 99: "Гроза с сильным градом"}
RU_MONTHS = ["", "января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
RU_WEEKDAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]
RU_WEEKDAYS_SHORT = ["пн.", "вт.", "ср.", "чт.", "пт.", "сб.", "вс."]
# Было: мешанина ☁️ (серый) + ❄️ (снежинка) + 🌨 (облако со снегом) — выглядело как разные наборы. Стало: один набор, снег — всегда 🌨️, пасмурно — 🌥️ вместо серого ☁️.
WMO_EMOJI = {0: "☀️", 1: "🌤️", 2: "⛅", 3: "🌥️", 45: "🌫️", 48: "🌫️",
             51: "🌦️", 53: "🌦️", 55: "🌦️", 61: "🌦️", 63: "🌧️", 65: "🌧️",
             66: "🌧️", 67: "🌧️", 71: "🌨️", 73: "🌨️", 75: "🌨️", 77: "🌨️",
             80: "🌦️", 81: "🌧️", 82: "⛈️", 85: "🌨️", 86: "🌨️",
             95: "⛈️", 96: "⛈️", 99: "⛈️"}

def _days_word(n):
    # FIX 131: склонение: 1 день, 2-4 дня, 5-20 дней, 21 день, 22-24 дня, 25-30 дней.
    n = int(n)
    if n % 10 == 1 and n % 100 != 11:
        return "день"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "дня"
    return "дней"

async def get_forecast(city_en, city_ru, days):
    """FIX 78: прогноз Open-Meteo. Формат: '❄️ 30.11 (пн.) — -7°C, снег' — смайлик погоды перед датой + дата 30.11 (пн.)."""
    try:
        days = max(1, min(int(days), 30))
        _requested = days
        days = max(1, min(days, 16))
        _COORDS = {"Tyumen": (57.15, 65.54), "Moscow": (55.75, 37.61), "Saint Petersburg": (59.93, 30.33), "Novosibirsk": (55.00, 82.95), "Yekaterinburg": (56.83, 60.60), "Kazan": (55.78, 49.12), "Sochi": (43.58, 39.72), "Krasnodar": (45.03, 38.97), "Omsk": (54.98, 73.36), "Chelyabinsk": (55.16, 61.40), "Samara": (53.19, 50.15), "Ufa": (54.73, 55.95), "Krasnoyarsk": (56.01, 92.86), "Perm": (58.01, 56.29), "Voronezh": (51.67, 39.18), "Volgograd": (48.70, 44.51), "Surgut": (61.25, 73.39), "Khanty-Mansiysk": (61.00, 69.00)}
        _latlon = _COORDS.get(str(city_en))
        async with aiohttp.ClientSession(headers={"User-Agent": "EfkaBot/1.0"}) as s:
            lat = lon = None
            if _latlon:
                lat, lon = _latlon
            else:
                try:
                    async with s.get(f"https://geocoding-api.open-meteo.com/v1/search?name={city_en}&count=1&language=ru&format=json", timeout=10) as r:
                        geo = await r.json()
                    if geo.get("results"):
                        lat, lon = geo["results"][0]["latitude"], geo["results"][0]["longitude"]
                except Exception:
                    lat = lon = None
            if lat is None:
                return f"Не нашла город {city_ru} для прогноза! Напиши другой город!"
            url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                   f"&daily=temperature_2m_max,temperature_2m_min,weathercode&timezone=auto&forecast_days={days}")
            data = {}
            async with s.get(url, timeout=15) as r2:
                if r2.status == 200:
                    try: data = await r2.json()
                    except Exception: data = {}
            if not data.get("daily", {}).get("time"):
                try:
                    from datetime import date as _d0, timedelta as _td0
                    _start = _d0.today().isoformat(); _end = (_d0.today() + _td0(days=days-1)).isoformat()
                    url2 = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                            f"&daily=temperature_2m_max,temperature_2m_min,weathercode&timezone=auto&start_date={_start}&end_date={_end}")
                    async with s.get(url2, timeout=15) as r3:
                        if r3.status == 200:
                            try: data = await r3.json()
                            except Exception: pass
                except Exception:
                    pass
        daily = data.get("daily", {})
        dates, tmax, tmin, codes = daily.get("time", []), daily.get("temperature_2m_max", []), daily.get("temperature_2m_min", []), daily.get("weathercode", [])
        if not dates:
            # FIX 104: Open-Meteo с Render молчит - раньше падали сразу в wttr, а он даёт только 3 дня.
            # Стало: сначала MET Norway (api.met.no, бесплатно, без ключа) - он даёт 10 дней. wttr - только последним.
            try:
                import json as _jm
                async with aiohttp.ClientSession(headers={"User-Agent": "EfkaBot/1.0 efka-bot"}) as _sm:
                    async with _sm.get(f"https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={lat}&lon={lon}", timeout=20) as _rm:
                        _tm = await _rm.text()
                        _dm = _jm.loads(_tm)
                _ts = _dm.get("properties", {}).get("timeseries", [])
                _by_day = {}
                for _e in _ts:
                    _tt = _e.get("time", "")[:10]
                    _inst = _e.get("data", {}).get("instant", {}).get("details", {})
                    _tp = _inst.get("air_temperature")
                    if _tp is None:
                        continue
                    _sym = ""
                    try:
                        _sym = _e.get("data", {}).get("next_1_hours", {}).get("summary", {}).get("symbol_code", "") or _e.get("data", {}).get("next_6_hours", {}).get("summary", {}).get("symbol_code", "") or ""
                    except Exception:
                        _sym = ""
                    _d104 = _by_day.setdefault(_tt, {"mn": _tp, "mx": _tp, "syms": []})
                    _d104["mn"] = min(_d104["mn"], _tp); _d104["mx"] = max(_d104["mx"], _tp)
                    if _sym:
                        _d104["syms"].append(_sym)
                from datetime import date as _d1040
                _lines104 = []
                for _ds104 in sorted(_by_day)[:days]:
                    try:
                        _y104, _m104, _dd104 = map(int, _ds104.split("-"))
                        _dt104 = _d1040(_y104, _m104, _dd104)
                        _wd104 = RU_WEEKDAYS_SHORT[_dt104.weekday()]
                        _v104 = _by_day[_ds104]
                        _sym104 = max(set(_v104["syms"]), key=_v104["syms"].count) if _v104["syms"] else ""
                        _sl = _sym104.lower()
                        _em104 = "🌨️" if "snow" in _sl else "🌧️" if "rain" in _sl else "⛈️" if "thunder" in _sl else "🌫️" if "fog" in _sl else "☀️" if "clearsky" in _sl else "🌤" if "partlycloudy" in _sl else "🌥️" if "cloudy" in _sl else "🌤"
                        _desc104 = {"clearsky": "ясно", "partlycloudy": "переменная облачность", "cloudy": "облачно", "rain": "дождь", "snow": "снег", "thunder": "гроза", "fog": "туман"}.get(_sl.split("_")[0], "")
                        _mx104 = int(round(_v104["mx"])); _mn104 = int(round(_v104["mn"]))
                        _lines104.append(f"{_em104.replace(chr(0xfe0f), '')} {_dd104:02d}.{_m104:02d}  •  {_wd104}  •  {_mx104:+d}°C ({_mn104:+d}°C)" + (f"  •  {_desc104}" if _desc104 else ""))
                    except Exception:
                        continue
                if _lines104:
                    # FIX 110: честный источник - прогноз реально пришёл от MET Norway, а не от Open-Meteo.
                    return f"Погода в {city_ru} на {len(_lines104)} {_days_word(len(_lines104))}:\nИсточник: MET Norway (api.met.no)\n\n" + "\n".join(_lines104)
            except Exception:
                pass
            try:
                import json as _jw
                async with aiohttp.ClientSession() as _sw:
                    async with _sw.get(f"https://wttr.in/{city_en}?format=j1&lang=ru", timeout=15) as _rw:
                        _tw = await _rw.text(); _dw = _jw.loads(_tw)
                _wlist = _dw.get("weather", [])
                if _wlist:
                    from datetime import date as _dw0
                    _lines = []
                    for _wd in _wlist:
                        _ds = _wd.get("date","")
                        try:
                            _y,_m,_d = map(int, _ds.split("-")); _dt = _dw0(_y,_m,_d); _wd_s = RU_WEEKDAYS_SHORT[_dt.weekday()]
                            _mx = _wd.get("maxtempC","?"); _mn = _wd.get("mintempC","?"); _desc = ""
                            _hrs = _wd.get("hourly", [])
                            if _hrs: _desc = translate_weather(_hrs[4].get("weatherDesc",[{}])[0].get("value","")) if len(_hrs)>4 else translate_weather(_hrs[0].get("weatherDesc",[{}])[0].get("value",""))
                            # FIX 97: было "+{_mx}" -> для -8 давало "+-8°C", и смайлик был один 🌤 на всё.
                            # Стало: f"{int:+d}" даёт -8 / +5 правильно, смайлик - по описанию погоды.
                            try: _mx_i = int(float(_mx))
                            except Exception: _mx_i = None
                            try: _mn_i = int(float(_mn))
                            except Exception: _mn_i = None
                            _mx_t = f"{_mx_i:+d}°C" if _mx_i is not None else f"{_mx}°C"
                            _mn_t = f"{_mn_i:+d}°C" if _mn_i is not None else f"{_mn}°C"
                            _dl = (_desc or "").lower()
                            _em = "🌨️" if "снег" in _dl else "🌧️" if ("дождь" in _dl or "ливень" in _dl or "морось" in _dl) else "⛈️" if "гроз" in _dl else "🌫️" if ("туман" in _dl or "дымк" in _dl) else "☀️" if ("солнеч" in _dl or "ясно" in _dl) else "☁️" if ("облач" in _dl or "пасмур" in _dl) else "🌤"
                            _em_c = _em.replace(chr(0xfe0f), "")
                            if _mx_i is not None and _mn_i is not None:
                                _lines.append(f"{_em_c} {_d:02d}.{_m:02d}  •  {_wd_s}  •  {_mx_i:+d}°C ({_mn_i:+d}°C)" + (f"  •  {_desc.lower()}" if _desc else ""))
                            else:
                                _lines.append(f"{_em_c} {_d:02d}.{_m:02d}  •  {_wd_s}  •  {_mx_t} (ночью {_mn_t})" + (f"  •  {_desc.lower()}" if _desc else ""))
                        except Exception: continue
                    if _lines:
                        # FIX 110: честный источник - прогноз реально пришёл от wttr.in.
                        return f"Погода в {city_ru} на {len(_lines)} {_days_word(len(_lines))}:\nИсточник: wttr.in\n\n" + "\n".join(_lines)
            except Exception:
                pass
            return "Не смогла получить прогноз! Попробуй позже!"
        from datetime import date as _date
        lines = []
        for i, dstr in enumerate(dates):
            y, m, d = map(int, dstr.split("-"))
            dt = _date(y, m, d)
            wd = RU_WEEKDAYS[dt.weekday()]
            mx = tmax[i] if i < len(tmax) else "?"
            mn = tmin[i] if i < len(tmin) else "?"
            # Температура: показываем дневной максимум + ночь минимум, как в твоём примере: -8°C
            desc = WMO_RU.get(codes[i] if i < len(codes) else -1, "")
            temp_txt = f"{mx:+.0f}°C" if isinstance(mx, (int, float)) else f"{mx}°C"
            if isinstance(mn, (int, float)) and mn != mx:
                temp_txt += f" (ночью {mn:+.0f}°C)"
            _code = codes[i] if i < len(codes) else -1
            _emoji = WMO_EMOJI.get(_code, "🌤")
            _wd_short = RU_WEEKDAYS_SHORT[dt.weekday()]
            # FIX 106: формат Кира - "🌥 29.11  •  вс.  •  -4°C (-12°C)  •  облачно". Смайлик без VS16, как в примере.
            _mx_n = mx if isinstance(mx, (int, float)) else None
            _mn_n = mn if isinstance(mn, (int, float)) else None
            _em_clean = _emoji.replace("\ufe0f", "")
            if _mx_n is not None and _mn_n is not None:
                _line = f"{_em_clean} {d:02d}.{m:02d}  •  {_wd_short}  •  {_mx_n:+.0f}°C ({_mn_n:+.0f}°C)"
            else:
                _line = f"{_em_clean} {d:02d}.{m:02d}  •  {_wd_short}  •  {temp_txt}"
            if desc:
                _line += f"  •  {desc.lower()}"
            lines.append(_line)
        # FIX 106: заголовок без смайлика в начале, пустая строка после него - её добавляет тест ("Тест 1/3\n\n" + это).
        # FIX 110: шапка с источником - прогноз реально пришёл от Open-Meteo.
        # В Тесте 1/4 это выглядит так: "Погода в Тюмени на 10 дней\nИсточник: Open-Meteo".
        # Если сработает запасной сервис - источник в шапке будет его, а не Open-Meteo.
        title = f"Погода в {city_ru} на {len(lines)} {_days_word(len(lines))}:\nИсточник: Open-Meteo"
        return title + "\n\n" + "\n".join(lines)
    except Exception as e:
        return f"Не смогла получить прогноз... ({e}) Попробуй позже!"

async def get_weather(city="Tyumen"):
    """Погода без ключа - через wttr.in (FIX: wttr возвращает text/plain, r.json() падает!)"""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"https://wttr.in/{city}?format=j1&lang=ru", timeout=10) as r:
                txt = await r.text()
                import json as _json
                try:
                    data = _json.loads(txt)
                except Exception:
                    # Fallback: простой текстовый формат
                    async with s.get(f"https://wttr.in/{city}?format=%C+%t+%h+%w&lang=ru", timeout=10) as r2:
                        txt2 = await r2.text()
                    # Находим красивое имя города для ответа!
                    _disp = "Москве"
                    for _k, _v in CITY_MAP.items():
                        if _v[0].lower() == str(city).lower():
                            _disp = _v[1]; break
                    else:
                        _disp = str(city).capitalize()
                    return f"Погода в {_disp}: {translate_weather(txt2.strip())}\n\nОдевайся по погоде!"

                cur = data.get("current_condition", [{}])[0]
                temp = cur.get("temp_C", "?")
                feels = cur.get("FeelsLikeC", "?")
                desc = translate_weather(cur.get("weatherDesc", [{}])[0].get("value", ""))
                hum = cur.get("humidity", "?")
                wind = cur.get("windspeedKmph", "?")
                # Что надеть?
                try:
                    tc = int(temp)
                except Exception:
                    tc = 0
                if tc < -10:
                    wear = "Одевайся очень тепло! Пуховик, шапка, шарф, перчатки! 🧣"
                elif tc < 0:
                    wear = "Одевайся тепло! Куртка, шапка, не забудь шарф! 🧥"
                elif tc < 10:
                    wear = "Куртка и шапка! Не замерзни!"
                elif tc < 20:
                    wear = "Легкая куртка или кофта! 🍂"
                else:
                    wear = "Тепло! Можно в футболке! ☀️"
                _disp2 = "Москве"
                for _k2, _v2 in CITY_MAP.items():
                    if _v2[0].lower() == str(city).lower():
                        _disp2 = _v2[1]; break
                else:
                    _disp2 = str(city).capitalize()
                return f"Погода в {_disp2}: {temp}°C (ощущается {feels}°C)\n{desc}\nВлажность: {hum}% | Ветер: {wind} км/ч\n\n{wear}"
    except Exception as e:
        return f"Не смогла узнать погоду... ({e}) Попробуй позже!"

def save_idea(user_id, idea_text):
    db.execute("INSERT INTO ideas VALUES (?, ?, ?)", (user_id, idea_text, datetime.now().isoformat()))
    db.commit()

def get_ideas(user_id, limit=10):
    cur = db.execute("SELECT idea, time FROM ideas WHERE user_id=? ORDER BY rowid DESC LIMIT ?", (user_id, limit))
    rows = list(cur.fetchall())
    if not rows:
        return ""
    out = ""
    for idea, tm in reversed(rows):
        out += f"• {idea} ({tm[:10]})\n"
    return out

def get_diary(user_id, days_back=1):
    # Что делал вчера / недавно - из history + memories
    from datetime import datetime as _dt, timedelta as _td
    target = (_dt.now() - _td(days=days_back)).date().isoformat()
    cur = db.execute("SELECT role, content, time FROM history WHERE user_id=? AND time LIKE ? ORDER BY rowid ASC LIMIT 30", (user_id, target + "%"))
    rows = list(cur.fetchall())
    mem = get_memories(user_id, limit=5)
    out = ""
    if rows:
        out += f"Что было {target}:\n"
        for role, content, tm in rows[:20]:
            who = "Ты" if role == "user" else "Эфка"
            out += f"[{tm[11:16]}] {who}: {content[:120]}\n"
    if mem:
        out += f"\nВоспоминания:{mem}"
    return out

async def _send_reminder_later(user_id, delay_sec, text, bot_obj):
    try:
        await asyncio.sleep(delay_sec)
        # FIX 157: напоминание могли удалить, пока задача спала - проверяем done.
        try:
            _chk157 = db.execute("SELECT COUNT(*) FROM reminders WHERE user_id=? AND text=? AND done=0", (user_id, text)).fetchone()
            if _chk157 and _chk157[0] == 0:
                return
        except Exception:
            pass
        await bot_obj.send_message(user_id, f"⏰ Напоминаю!\n\n{text}\n\nТы просил напомнить! 💛", reply_markup=None)
    except Exception:
        pass

def parse_natural_remind(text):
    from datetime import datetime as _dt, timedelta as _td
    low = (text or "").lower()
    if "напомни" not in low:
        return None, None, None
    s = text
    for w in ["Напомни", "напомни", "НАПОМНИ", "пожалуйста", "плиз"]:
        s = s.replace(w, "")
    s = s.strip(" ,.!:")
    m_time = re.search(r"в\s*(\d{1,2}):(\d{2})", s)
    if m_time:
        h, mi = int(m_time.group(1)), int(m_time.group(2))
        rest = re.sub(r"в\s*\d{1,2}:\d{2}", "", s).strip(" ,.!:")
        rest = re.sub(r"^(что|мне|о том,? что|чтобы)\s+", "", rest, flags=re.IGNORECASE).strip()
        if not rest:
            rest = "без текста"
        now = _dt.now()
        target = now.replace(hour=h, minute=mi, second=0, microsecond=0)
        if target <= now:
            target = target + _td(days=1)
        delay = (target - now).total_seconds()
        return delay, rest, f"в {h:02d}:{mi:02d}"
    m_through = re.search(r"через\s+(\d+)\s*(минут(?:у|ы|а)?|час(?:а|ов)?|секунд(?:у|ы)?|м|ч)", s, re.IGNORECASE)
    if m_through:
        num = int(m_through.group(1)); unit = m_through.group(2).lower()
        rest = re.sub(r"через\s+\d+\s*(?:минут(?:у|ы|а)?|час(?:а|ов)?|секунд(?:у|ы)?|м|ч)", "", s, flags=re.IGNORECASE).strip(" ,.!:")
        rest = re.sub(r"^(что|мне|о том,? что|чтобы)\s+", "", rest, flags=re.IGNORECASE).strip()
        rest = re.sub(r"^(а|и)\s+", "", rest).strip()
        if not rest:
            rest = "без текста"
        if unit.startswith("час") or unit == "ч":
            sec = num * 3600; label = f"через {num} ч."
        elif unit.startswith("сек"):
            sec = num; label = f"через {num} сек."
        else:
            sec = num * 60; label = f"через {num} мин."
        return sec, rest, label
    return None, None, None

def parse_remind(text):
    # /remind 60 позвонить маме  |  /remind через час позвонить маме  |  /remind 10м купить хлеб
    s = text.replace("/remind", "").strip()
    if not s:
        return None, None
    # "через час", "через 30 минут", "через 10 мин"
    m = re.match(r"(?:через\s+)?(\d+)\s*(час(?:а|ов)?|мин(?:ут|уты)?|м|с(?:ек|екунд)?)", s, re.IGNORECASE)
    if m:
        num = int(m.group(1)); unit = m.group(2).lower(); rest = s[m.end():].strip()
        if unit.startswith("час"):
            sec = num * 3600; label = f"через {num} ч."
        elif unit.startswith("мин") or unit == "м":
            sec = num * 60; label = f"через {num} мин."
        else:
            sec = num; label = f"через {num} сек."
        rest = re.sub(r"^(а|и)\s+", "", (rest or "").strip()).strip()
        return sec, (rest or "без текста", label)
    # просто число = минут
    m2 = re.match(r"(\d+)\s+(.+)", s)
    if m2:
        return int(m2.group(1)) * 60, (m2.group(2), f"через {m2.group(1)} мин.")
    return None, None
  # Твой Telegram ID, Кир! Если 0 - определяем по имени Kirilliyus
STOP_WORDS = ["стоп", "хватит", "не пиши", "занят", "давай позже", "отстань", "не сейчас", "оставь меня", "дай мне побыть", "перестань", "потом поговорим"]
async def handle_ping(request):
    return web.Response(text="Efka is alive")
async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_ping)
    app.router.add_get("/ping", handle_ping)
    app.router.add_get("/health", handle_ping)
    port = int(os.getenv("PORT", 10000))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Web server on {port}", flush=True)
# === ПАМЯТЬ НАВСЕГДА: Render стирает bot.db при каждом деплое! ===
# Решение: бэкап всей памяти в GitHub файл memory_backup.json!
# При старте - восстанавливаем из GitHub, если bot.db пустой!
# После каждого сообщения - сохраняем в GitHub (не чаще 1 раза в 300 сек, в фоне)!
# Нужно 1 раз в Render -> Environment: GITHUB_TOKEN (repo) + GITHUB_REPO=kirilliyus-ui/efka-bot
import base64 as _b64
_memory_backup_state = {"last": 0, "in_progress": False}
def _gh_headers():
    _tok = os.getenv("GITHUB_TOKEN", "")
    return {"Authorization": f"token {_tok}", "Accept": "application/vnd.github.v3+json"} if _tok else {}
def backup_memory_to_github(force=False):
    # Сохраняем users + ideas + memories + history в GitHub
    # Теперь: без токена - пишет причину в /status, а время ставится ТОЛЬКО после успешного PUT в GitHub!
    try:
        import time as _tm, urllib.request, urllib.error, json as _js
        if not os.getenv("GITHUB_TOKEN"):
            STABILITY["last_backup"] = "нет GITHUB_TOKEN в Render"
            print("Memory backup SKIP: no GITHUB_TOKEN in Render Environment", flush=True)
            return False
        now = _tm.time()
        if not force and now - _memory_backup_state["last"] < 300:  # FIX 165: бэкап не чаще 1 раза в 5 мин, а не 60 сек
            return True
        # FIX 167 (2.67): бэкап читает БД СВОИМ соединением - общего db с обработчиками больше не касается, гонки курсоров нет.
        # WAL позволяет читать, пока event loop пишет. Закрываем в finally ниже через _bdb167.
        import sqlite3 as _sq167
        _bdb167 = _sq167.connect("bot.db", check_same_thread=False, timeout=10)
        data = {"users": [], "ideas": [], "memories": [], "history": [], "shopping": [], "episodic": [], "memory_rules": [], "open_threads": [], "tasks": [], "model_stats": [], "mood_log": [], "projects": [], "macros": []}
        try:
            for r in _bdb167.execute("SELECT id, user_id, date, text, importance FROM episodic").fetchall():
                data["episodic"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT id, user_id, rule, created FROM memory_rules").fetchall():
                data["memory_rules"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT id, user_id, topic, created, last_touch, status FROM open_threads").fetchall():
                data["open_threads"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT id, user_id, text, deadline, priority, depends_on, status, created FROM tasks").fetchall():
                data["tasks"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT model, calls, fails, total_ms, last FROM model_stats").fetchall():
                data["model_stats"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT id, user_id, time, mood, intensity, note FROM mood_log").fetchall():
                data["mood_log"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT id, user_id, name, status, progress, last_touch, notes FROM projects").fetchall():
                data["projects"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT id, user_id, trigger, response, created FROM macros").fetchall():
                data["macros"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT user_id, name, last_message, facts, paused_until, style, voice_mode FROM users").fetchall():
                data["users"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT user_id, idea, time FROM ideas").fetchall():
                data["ideas"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT user_id, date, summary, mood, important FROM memories").fetchall():
                data["memories"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT user_id, role, content, time FROM history ORDER BY rowid DESC LIMIT 200").fetchall():
                data["history"].append(list(r))
        except: pass
        try:
            for r in _bdb167.execute("SELECT user_id, item, time FROM shopping").fetchall():
                data["shopping"].append(list(r))
        except: pass
        content = _b64.b64encode(_js.dumps(data, ensure_ascii=False).encode()).decode()
        # FIX 184 (2.80): не заливаем неизменённый бэкап - было до 288 коммитов/сутки с одинаковым содержимым.
        import hashlib as _hl184
        _hash184 = _hl184.sha256(content.encode()).hexdigest()
        if not force and _memory_backup_state.get("last_hash") == _hash184:
            print("Memory backup SKIP: содержимое не изменилось", flush=True)
            try: _bdb167.close()
            except Exception: pass
            return True
        repo = os.getenv("GITHUB_REPO", "kirilliyus-ui/efka-bot")
        path = os.getenv("GITHUB_MEMORY_FILE", "memory_backup.json")
        url = f"https://api.github.com/repos/{repo}/contents/{path}"
        # Узнаем sha существующего файла
        sha = None
        try:
            req = urllib.request.Request(url, headers=_gh_headers())
            with urllib.request.urlopen(req, timeout=10) as resp:
                sha = _js.loads(resp.read()).get("sha")
        except: pass
        body = {"message": "Efka memory backup", "content": content}
        if sha: body["sha"] = sha
        req = urllib.request.Request(url, data=_js.dumps(body).encode(), headers={**_gh_headers(), "Content-Type": "application/json"}, method="PUT")
        with urllib.request.urlopen(req, timeout=15) as resp:
            _memory_backup_state["last"] = _tm.time()  # FIX 166: метка - ТОЛЬКО после успешного PUT, иначе сбой прятал повтор на 5 мин
            _memory_backup_state["last_hash"] = _hash184  # FIX 195 (2.84): хеш - ТОЛЬКО после успешного PUT. Было: ставился до PUT - после сбоя GitHub бэкап молча пропускался до следующего изменения данных.
            print(f"Memory backup OK: {len(data['users'])} users, {len(data['ideas'])} ideas", flush=True)
            try:
                                STABILITY["last_backup"] = datetime.now().strftime("%H:%M")
            except Exception:
                pass
            try: _bdb167.close()
            except Exception: pass
            return True
    except Exception as e:
        try: _bdb167.close()
        except Exception: pass
        _report_error181("backup", e)
        print(f"Memory backup fail: {e}", flush=True)
        STABILITY["last_backup"] = f"ошибка: {str(e)[:60]}"
        return False
def restore_memory_from_github():
    # Восстанавливаем память из GitHub при старте, если bot.db пустой!
    try:
        import urllib.request, json as _js, base64 as _b64x
        if not os.getenv("GITHUB_TOKEN"):
            print("No GITHUB_TOKEN - skip memory restore", flush=True)
            return
        # Если в базе уже есть пользователи - не трогаем!
        try:
            cnt = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if cnt > 0:
                print(f"Memory already in bot.db: {cnt} users - skip restore", flush=True)
                return
        except: pass
        repo = os.getenv("GITHUB_REPO", "kirilliyus-ui/efka-bot")
        path = os.getenv("GITHUB_MEMORY_FILE", "memory_backup.json")
        url = f"https://raw.githubusercontent.com/{repo}/main/{path}"
        req = urllib.request.Request(url, headers=_gh_headers())
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = _js.loads(resp.read().decode())
        for r in data.get("users", []):
            db.execute("INSERT OR REPLACE INTO users VALUES (?,?,?,?,?,?,?)", tuple(r))
        for r in data.get("ideas", []):
            db.execute("INSERT INTO ideas VALUES (?,?,?)", tuple(r))
        for r in data.get("memories", []):
            db.execute("INSERT INTO memories VALUES (?,?,?,?,?)", tuple(r))
        # FIX 157: бэкап пишет history ORDER BY rowid DESC (последние 200) - при восстановлении переворачиваем обратно, иначе диалог задом наперёд.
        for r in reversed(data.get("history", [])):
            db.execute("INSERT INTO history VALUES (?,?,?,?)", tuple(r))
        # FIX 158: восстанавливаем новые таблицы 2.58 - только если в бэкапе они есть, иначе не трогаем.
        if data.get("episodic"):
            db.execute("DELETE FROM episodic")
            for r in data.get("episodic", []):
                db.execute("INSERT INTO episodic VALUES (?,?,?,?,?)", tuple(r))
        if data.get("memory_rules"):
            db.execute("DELETE FROM memory_rules")
            for r in data.get("memory_rules", []):
                db.execute("INSERT INTO memory_rules VALUES (?,?,?,?)", tuple(r))
        if data.get("open_threads"):
            db.execute("DELETE FROM open_threads")
            for r in data.get("open_threads", []):
                db.execute("INSERT INTO open_threads VALUES (?,?,?,?,?,?)", tuple(r))
        if data.get("tasks"):
            db.execute("DELETE FROM tasks")
            for r in data.get("tasks", []):
                db.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)", tuple(r))
        if data.get("model_stats"):
            db.execute("DELETE FROM model_stats")
            for r in data.get("model_stats", []):
                db.execute("INSERT INTO model_stats VALUES (?,?,?,?,?)", tuple(r))
        if data.get("mood_log"):
            db.execute("DELETE FROM mood_log")
            for r in data.get("mood_log", []):
                db.execute("INSERT INTO mood_log VALUES (?,?,?,?,?,?)", tuple(r))
        if data.get("projects"):
            db.execute("DELETE FROM projects")
            for r in data.get("projects", []):
                db.execute("INSERT INTO projects VALUES (?,?,?,?,?,?,?)", tuple(r))
        if data.get("macros"):
            db.execute("DELETE FROM macros")
            for r in data.get("macros", []):
                db.execute("INSERT INTO macros VALUES (?,?,?,?,?)", tuple(r))
        for r in data.get("shopping", []):
            db.execute("INSERT INTO shopping VALUES (?,?,?)", tuple(r))
        db.commit()
        print(f"Memory RESTORED from GitHub: {len(data.get('users',[]))} users, {len(data.get('ideas',[]))} ideas!", flush=True)
    except Exception as e:
        if "404" in str(e):
            print("Memory: no backup yet - first run, will create on first /backup", flush=True)
        else:
            print(f"Memory restore fail: {e}", flush=True)

db = sqlite3.connect("bot.db", check_same_thread=False)
# FIX 154: WAL + busy_timeout - база не бьётся при параллельных записях, читатели не блокируют писателей.
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")
db.execute("PRAGMA busy_timeout=5000")
import threading
DB_LOCK = threading.Lock()
db.execute("CREATE TABLE IF NOT EXISTS proactive_log (user_id INTEGER, time TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY, name TEXT, last_message TEXT, facts TEXT, paused_until TEXT, style TEXT, voice_mode INTEGER DEFAULT 0)")
db.execute("CREATE TABLE IF NOT EXISTS history (user_id INTEGER, role TEXT, content TEXT, time TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS ideas (user_id INTEGER, idea TEXT, time TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS memories (user_id INTEGER, date TEXT, summary TEXT, mood TEXT, important TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, target TEXT, done INTEGER DEFAULT 0)")
db.execute("CREATE TABLE IF NOT EXISTS shopping (user_id INTEGER, item TEXT, time TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS episodic (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, date TEXT, text TEXT, importance INTEGER DEFAULT 1)")
db.execute("CREATE TABLE IF NOT EXISTS memory_rules (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, rule TEXT, created TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS open_threads (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, topic TEXT, created TEXT, last_touch TEXT, status TEXT DEFAULT 'open')")
db.execute("CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, text TEXT, deadline TEXT, priority INTEGER DEFAULT 0, depends_on TEXT, status TEXT DEFAULT 'open', created TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS model_stats (model TEXT PRIMARY KEY, calls INTEGER DEFAULT 0, fails INTEGER DEFAULT 0, total_ms INTEGER DEFAULT 0, last TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS mood_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, time TEXT, mood TEXT, intensity INTEGER DEFAULT 1, note TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS projects (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, status TEXT DEFAULT 'open', progress INTEGER DEFAULT 0, last_touch TEXT, notes TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS macros (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, trigger TEXT, response TEXT, created TEXT)")
try:
    db.execute("ALTER TABLE reminders ADD COLUMN repeat TEXT DEFAULT ''")
    db.commit()
except Exception:
    pass
try:
    db.execute("ALTER TABLE reminders ADD COLUMN last_fired TEXT DEFAULT ''")
    db.commit()
except Exception:
    pass
try:
    db.execute("ALTER TABLE shopping ADD COLUMN weekend INTEGER DEFAULT 0")
    db.commit()
except Exception:
    pass
db.execute("CREATE TABLE IF NOT EXISTS last_articles (user_id INTEGER PRIMARY KEY, topic TEXT, length INTEGER, callouts INTEGER, want_doc INTEGER, text TEXT)")
db.execute("CREATE TABLE IF NOT EXISTS group_members (chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT, msg_count INTEGER DEFAULT 0, total_chars INTEGER DEFAULT 0, emoji_count INTEGER DEFAULT 0, question_count INTEGER DEFAULT 0, caps_count INTEGER DEFAULT 0, last_seen TEXT, style TEXT, PRIMARY KEY (chat_id, user_id))")
db.execute("CREATE TABLE IF NOT EXISTS group_dialogs (chat_id INTEGER, user_id INTEGER, last_active TEXT, PRIMARY KEY (chat_id, user_id))")
db.execute("CREATE TABLE IF NOT EXISTS group_settings (chat_id INTEGER PRIMARY KEY, preset TEXT)")  # FIX 220 (3.00): пресет группы - "скромная"/"участница"/"душа", переживает перезапуск
# FIX 165 (2.65): индексы - частые запросы не сканируют всю таблицу.
db.execute("CREATE INDEX IF NOT EXISTS idx_history_user_time ON history(user_id, time)")
db.execute("CREATE INDEX IF NOT EXISTS idx_reminders_user ON reminders(user_id, done)")
db.execute("CREATE INDEX IF NOT EXISTS idx_group_dialogs_chat ON group_dialogs(chat_id)")
db.execute("CREATE INDEX IF NOT EXISTS idx_episodic_user ON episodic(user_id, date)")
db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_user ON tasks(user_id, status)")
try:
    db.execute("ALTER TABLE group_dialogs ADD COLUMN topic TEXT")
    db.commit()
except Exception:
    pass  # колонка уже есть
db.commit()
restore_memory_from_github()  # Восстановить память после деплоя!

# === 1+2+3+6+7+9+10 - bot_FINAL_46 ===
async def restore_reminders_job():
    """После деплоя - восстанавливаем напоминалки из базы!"""
    try:
        from datetime import datetime as _dt
        rows = db.execute("SELECT id, user_id, text, target FROM reminders WHERE done=0").fetchall()
        for _id, _uid, _txt, _tgt in rows:
            try:
                _target = _dt.fromisoformat(_tgt)
                _delay = (_target - _dt.now()).total_seconds()
                if _delay < 0:
                    _delay = 0
                asyncio.create_task(_send_reminder_later(_uid, _delay, _txt, bot))
                print(f"Restored reminder {_id} for {_uid}", flush=True)
            except Exception as e:
                print(f"Restore reminder fail: {e}", flush=True)
    except Exception as e:
        print(f"restore_reminders fail: {e}", flush=True)

def clothing_advice(temp_c):
    try:
        _tc = float(temp_c)
    except Exception:
        return ""
    if _tc <= -20:
        return "Одевайся очень тепло: пуховик, шапка, шарф, варежки!"
    if _tc <= -10:
        return "Одевай тёплую куртку, шапку и шарф!"
    if _tc <= 0:
        return "Одевай куртку и шапку!"
    if _tc <= 10:
        return "Одевай куртку, без шапки можно!"
    if _tc <= 20:
        return "Можно лёгкую куртку или толстовку!"
    return "Можно в футболке!"

async def morning_job():
    try:
        _w = await get_weather("Tyumen")
        _m = re.search(r"(-?\d+)", _w or "")
        _adv = clothing_advice(_m.group(1)) if _m else ""
        await bot.send_message(OWNER_ID, f"Доброе утро!\n\n{_w}\n\n{_adv}" + (briefing_text158(OWNER_ID) or "") + (project_nudge159(OWNER_ID) or ""))
    except Exception as e:
        print(f"morning fail: {e}", flush=True)

async def night_job():
    try:
        await bot.send_message(OWNER_ID, "Спокойной ночи! Как прошёл день? Расскажи в двух словах, я запишу в дневник!")
    except Exception as e:
        print(f"night fail: {e}", flush=True)

async def self_ping_job():
    try:
        import time as _tm
        print(f"Efka self-ping OK {_tm.time()}", flush=True)
        asyncio.create_task(asyncio.to_thread(backup_memory_to_github))  # FIX 165: бэкап в фоне, ответ не ждёт GitHub
        # FIX 159: проверка привычек - на каждом self-ping.
        try:
            await check_recurring159()
        except Exception:
            pass
    except Exception:
        pass


async def transcribe_voice(file_path):
    # Алиса-стиль: голос -> текст через Groq Whisper (бесплатно, уже есть ключ Groq)!
    try:
        import aiohttp as _aio2
        key = os.getenv("GROQ_API_KEY", "")
        if not key:
            return None
        with open(file_path, "rb") as f:
            data = aiohttp.FormData()
            data.add_field("file", f, filename="voice.ogg", content_type="audio/ogg")
            data.add_field("model", "whisper-large-v3")
            data.add_field("language", "ru")
            async with _aio2.ClientSession() as s:
                async with s.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                  headers={"Authorization": f"Bearer {key}"}, data=data, timeout=30) as r:
                    if r.status == 200:
                        j = await r.json()
                        return (j.get("text") or "").strip()
                    print(f"Whisper fail {r.status}", flush=True)
                    return None
    except Exception as e:
        print(f"Whisper error: {e}", flush=True)
        return None

# === ИГРЫ КАК У АЛИСЫ: Города, Угадай число, Камень-ножницы ===
GAME_STATE = {}
def game_keyboard(game):
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    if game == "rps":
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🪨 Камень", callback_data="game_rps_rock"),
             InlineKeyboardButton(text="✂️ Ножницы", callback_data="game_rps_scissors"),
             InlineKeyboardButton(text="📄 Бумага", callback_data="game_rps_paper")],
            [InlineKeyboardButton(text="❌ Стоп игра", callback_data="game_stop")],
        ])
    if game == "guess":
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Стоп игра", callback_data="game_stop")],
        ])
    if game == "cities":
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Стоп игра", callback_data="game_stop")],
        ])
    return None
def cities_next_letter(city):
    """FIX 75: буква для следующего хода в Городах. Пропускаем Ь, Ы, Ъ, Й — берём первую играбельную букву с конца. Тюмень -> Н, Казань -> Н, Красноярск -> К."""
    _skip = {"Ь", "Ы", "Ъ", "Й"}
    for ch in reversed((city or "").strip().upper()):
        if ch.isalpha() and ch not in _skip:
            return ch
    return "А"

def parse_timer(text):
    # "Поставь таймер на 5 минут" / "таймер 30 секунд" / "таймер 1 час"
    low = (text or "").lower()
    m = re.search(r"(\d+)\s*(секунд|сек|минут|мин|час|часа|часов)", low)
    if not m:
        return None, None
    n = int(m.group(1)); unit = m.group(2)
    if "сек" in unit: sec = n
    elif "мин" in unit: sec = n * 60
    else: sec = n * 3600
    label = f"{n} {unit}"
    return sec, label

_SEARCH_CACHE157 = {}


async def search_internet(query):
    """Бесплатный поиск в интернете через DuckDuckGo + Wikipedia. Без ключей."""
    import urllib.parse
    import time as _time157
    results = []
    # FIX 157: кэш поиска на 1 час - повторный вопрос не лезет в интернет.
    _q157 = (query or "").strip().lower()
    _cached157 = _SEARCH_CACHE157.get(_q157)
    if _cached157 and (_time157.time() - _cached157[0]) < 3600:
        return _cached157[1]
    # 0. FIX 148: «кто такой / что такое» - сразу справка из Wikipedia (REST API, без ключа), а не только сниппеты.
    try:
        _m148 = re.search(r"(?:кто так[а-я]+|что такое|что это|расскажи про|расскажи о|что значит)\s+([^\n\?]+)", (query or ""), re.I)
        if _m148:
            _subj148 = _m148.group(1).strip().strip(".,!").strip()
            if _subj148:
                import aiohttp as _aio148
                async with _aio148.ClientSession(headers={"User-Agent": "EfkaBot/1.0"}) as _s148:
                    async with _s148.get("https://ru.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(_subj148), timeout=10) as _r148:
                        if _r148.status == 200:
                            _d148 = await _r148.json()
                            _ext148 = (_d148.get("extract") or "").strip()
                            if _ext148:
                                results.append(f"Wikipedia - {_d148.get('title', _subj148)}: {_ext148[:900]}")
    except Exception:
        pass
    # 1. DuckDuckGo HTML
    try:
        import aiohttp as _aio
        async with _aio.ClientSession(headers={"User-Agent": "Mozilla/5.0"}) as s:
            url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
            async with s.get(url, timeout=10) as r:
                html = await r.text()
                # Парсим заголовки и сниппеты
                titles = re.findall(r'class="result__a"[^>]*>(.*?)</a>', html)
                snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', html)
                for i, title in enumerate(titles[:5]):
                    title = re.sub(r'<[^>]+>', '', title).strip()
                    snip = ""
                    if i < len(snippets):
                        snip = re.sub(r'<[^>]+>', '', snippets[i]).strip()
                    if title:
                        results.append(f"{title}: {snip}")
    except Exception as e:
        print(f"DDG search error: {e}", flush=True)
    # 2. Wikipedia как запасной
    if not results:
        try:
            import aiohttp as _aio2
            async with _aio2.ClientSession(headers={"User-Agent": "EfkaBot/1.0"}) as s:
                url = "https://ru.wikipedia.org/w/api.php?action=query&list=search&srsearch=" + urllib.parse.quote(query) + "&format=json"
                async with s.get(url, timeout=10) as r:
                    data = await r.json()
                    for item in data.get("query", {}).get("search", [])[:3]:
                        title = item.get("title", "")
                        snip = re.sub(r'<[^>]+>', '', item.get("snippet", ""))
                        results.append(f"{title}: {snip}")
        except Exception as e:
            pass  # Wiki часто блокирует Render (403) - молчим, это не страшно
    _out157 = "\n".join(results[:5]) if results else ""
    if len(_SEARCH_CACHE157) > 200:
        _SEARCH_CACHE157.clear()
    _SEARCH_CACHE157[_q157] = (_time157.time(), _out157)
    return _out157

def _media_links191(query):
    # FIX 191 (2.82): все 7 сервисов Кира - музыка и видео, ссылки-анкеры, как договорились.
    # Было: только Яндекс Музыка + YouTube (FIX 104). Стало: + VK Музыка, Spotify, RuTube, VK Видео, Кинопоиск.
    # FIX 218 (2.98): VK Музыка и VK Видео - на своих доменах music.vk.com и vkvideo.ru, а не на общем
    # поиске vk.com/search?c[section]=audio/video (не тот поиск, не те результаты).
    # & в href экранируем в &amp; - иначе Telegram не парсит HTML.
    import urllib.parse as _up191
    _q = _up191.quote((query or "").strip(), safe="")  # FIX 202 (2.84): слэш в названии ломал ссылку Spotify (запрос в пути), а quote по умолчанию оставляет /
    _links = [
        ("🎧 Яндекс Музыка", f"https://music.yandex.ru/search?text={_q}", "Послушать"),
        ("🎧 VK Музыка", f"https://music.vk.com/search?q={_q}", "Послушать"),
        ("🎧 Spotify", f"https://open.spotify.com/search/{_q}", "Послушать"),
        ("▶ YouTube", f"https://www.youtube.com/results?search_query={_q}", "Посмотреть"),
        ("▶ RuTube", f"https://rutube.ru/search/?query={_q}", "Посмотреть"),
        ("▶ VK Видео", f"https://vkvideo.ru/search?q={_q}", "Посмотреть"),
        ("🎬 Кинопоиск", f"https://www.kinopoisk.ru/index.php?kp_query={_q}", "Посмотреть"),
    ]
    _out = []
    for _name, _url, _verb in _links:
        _out.append(f"{_name}: <a href=\"{_url.replace(chr(38), chr(38) + 'amp;')}\">{_verb}</a>")
    # FIX 216 (2.96): голую ссылку YouTube-дубль убрали: клиент Кира анкеры отрисовывает, а дубль
    # (анкер "Посмотреть" + голая ссылка строкой ниже) только мусорит выдачу.
    # В историю всё равно уйдёт "[ссылки на музыку/видео]", потому что ответ содержит <a href + "Послушать".
    return "\n".join(_out)


async def search_yandex_music(query):
    """Поиск музыки и видео по всем 7 сервисам Кира. Без ключа, через открытый поиск."""
    q = query.strip()
    # FIX 208 (2.88): "Найди мне песню группы Кино - Кукушка" -> "Кино - Кукушка".
    # Было: чистились только префиксы "найди/включи/музыка/песня" в один проход -
    # "мне", "песню", "группы" оставались в запросе. Стало: повторяем чистку,
    # пока есть совпадение, самые длинные фразы - первыми.
    _strip208 = ["найди мне песню группы", "найди мне песню", "найди песню группы", "найди песню",
                 "найди музыку", "включи музыку", "включи песню", "поищи песню", "найди мне",
                 "найди", "поищи", "поискать", "включи", "мне", "песню", "песни", "песня",
                 "группы", "группу", "группа", "трек", "музыку", "музыка", "исполнителя",
                 "альбом", "послушать"]
    _changed208 = True
    while _changed208:
        _changed208 = False
        for w in _strip208:
            if q.lower().startswith(w):
                q = q[len(w):].strip(" :-,")
                _changed208 = True
                break
    if not q:
        return "Что найти? Напиши, например: Найди Кино - Кукушка"
    # FIX 191 (2.82): было только Яндекс Музыка + YouTube. Стало: вся семёрка - см. _media_links191.
    # FIX 99/104: коротко, ссылки спрятаны в слова "Послушать" / "Посмотреть" (HTML-анкеры).
    return _media_links191(q)


# FIX 211 (2.91): музыка - контекст диалога. Было: ветка срабатывала только на "Включи/Найди песню..."
# в начале, а всё остальное ("Поищи. Но хочется версию...", "В Ютубе должна быть", "Давай",
# "Не видно ссылки", "Скинь ещё раз ссылку", "Первая", "Я про Comfortably Numb") падало мозгу,
# а мозг врал "Не нашла эту версию", "[поиск в Ютубе]", "не могу вставить ссылку".
# Стало: гейт ловит ВСЕ музыкальные реплики, помнит последний запрос 30 минут и отвечает
# ссылками из кода - мозг к музыке больше не допускается.
_MUSIC_CTX211 = {}  # user_id -> {"query": str, "track": str, "links": str, "ts": float}
_MUSIC_PENDING217 = {}  # user_id -> ts, когда гейт спросил "Какую песню найти?" и ждёт название (FIX 217)
_MUSIC_PHRASES211 = ["можешь найти", "можешь поискать", "найди мне песню группы", "найди мне песню", "найди песню группы", "найди песню", "найди музыку", "найди мне", "включи музыку", "включи песню", "поставь музыку", "я про", "в ютубе", "должна быть", "не видно ссылки", "скинь ещё раз", "скинь еще раз", "ещё раз", "еще раз", "скинь ссылку", "дай ссылку", "отправь ссылку", "пришли ссылку", "хочется версию", "хочется"]
_MUSIC_WORDS211 = {"можешь", "найди", "найти", "поищи", "поискать", "поиск", "включи", "поставь", "послушать", "мне", "песню", "песни", "песня", "группы", "группу", "группа", "трек", "музыку", "музыка", "исполнителя", "альбом", "хочется", "хочу", "версию", "версия", "от", "года", "в", "но", "давай", "пожалуйста", "их", "самую", "популярную", "популярная", "это", "про", "скинь", "ссылку", "ссылка", "ссылки", "видео", "клип", "ютубе", "ютуб", "youtube", "должна", "быть", "ещё", "еще", "раз", "я", "с", "на", "по", "о", "а", "и", "у", "к", "за", "для", "что", "как", "так", "же", "то", "ли", "бы", "не", "ни", "ну", "вот", "да", "нет", "видно",
    # FIX 215 (2.95): вспомогательные глаголы/прилагательные/местоимения - НЕ название песни.
    # Было: "могу", "нужна", "конкретная" не были в стоп-словах - "Не могу найти песню" искала "могу",
    # а "Мне нужна конкретная песня" - "нужна конкретная". Если название состоит только из таких
    # слов ("Найди песню Моя") - лучше спросить название, чем искать мусор.
    "могу", "можем", "может", "могут", "нужна", "нужен", "нужно", "нужны", "конкретная", "конкретную", "конкретный", "конкретное", "конкретно",
    "какая", "какой", "какую", "какое", "какая-то", "какой-то", "какую-то", "какую-нибудь", "любая", "любую", "любой", "любое",
    "одна", "одну", "один", "одно", "просто", "поможешь", "помоги", "помочь", "помощь", "ищу", "ищешь", "искать", "ищем",
    "скажи", "подскажи", "название", "называется", "есть", "такая", "такой", "такое", "такие",
    "этот", "эту", "этой", "этим", "этого", "того", "том", "та", "те", "ту", "тот",
    "моя", "мою", "моё", "мой", "мои", "твоя", "свою", "себе", "себя", "нам", "нас", "тебе", "тебя", "тобой", "мной",
    "его", "ее", "её", "ей", "ему", "им", "их", "него", "неё", "ним", "ней", "нем", "нём", "нею", "них", "ними", "вам", "вас", "вами",
    # FIX 216 (2.96): глагольные формы - НЕ название песни.
    # Было: "Найдешь песню?" -> чистка выкидывала только "песню", а "найдёшь" уходило в поиск.
    # Сюда же: "ты", "яндекс" - иначе "Ты умеешь искать песни?" искало бы "ты яндекс".
    "найдешь", "найдёшь", "найдете", "найдёте", "найдем", "найдём", "найдет", "найдёт", "найдут", "найду",
    "поищешь", "поищет", "поищем", "поищете", "поищут", "поищу",
    "включишь", "включит", "включим", "включите", "включаешь",
    "поставишь", "поставит", "поставим", "поставите", "поставят", "поставлю",
    "сможешь", "сможете", "сможет", "сможем", "смогут", "сумеешь",
    "умеешь", "умеет", "умеете", "умеем", "умеют", "умею",
    "ты", "вы", "яндекс", "яндексе", "твой", "твоя", "твоё", "твои", "ваш", "ваша", "ваше", "ваши",
    # FIX 216b (2.96): падежи музыкальных слов - НЕ название песни.
    # Было: "Найди песню в Яндекс Музыке" -> "Музыке" (были только "музыка/музыку").
    "музыке", "музыки", "музыкой", "песне", "песней", "песен", "песенке", "песенку",
    "треке", "трека", "треку", "треком", "треки", "треков",
    "альбоме", "альбома", "альбому", "альбомом", "альбомы",
    "клипе", "клипа", "клипу", "клипом", "клипы",
    "исполнителе", "исполнителю", "исполнителем", "исполнители",
    "группе", "группой", "групп",
    # FIX 216c (2.96): предлоги/частицы - НЕ название песни.
    # Было: "Найди песню из альбома" -> "из".
    "из", "со", "об", "обо", "при", "без", "до", "после", "через", "между", "перед", "над", "под",
    "около", "возле", "против", "ради", "или", "либо", "ко", "из-за", "из-под",
    "ведь", "даже", "только", "уже", "снова", "опять",
    # FIX 217b (2.97): вопросительные слова - НЕ название песни.
    # Было: "А где ссылка?" -> чистка оставляла "где" и искала "где", вместо пересылки ссылок из контекста.
    "где", "куда", "откуда", "когда", "почему", "зачем", "чей", "чья", "чьё", "чьи", "сколько",
    "каков", "какова", "каково", "каковы", "каким", "какими", "каком",
    "что-то", "что-нибудь", "чего", "чему", "чем", "чём",
    "кто", "кого", "кому", "кем", "ком", "чей-то",
    # FIX 217c (2.97): глаголы пения/исполнения - НЕ название песни.
    # Было: "Кто поёт эту песню?" -> "поёт".
    "поёт", "поет", "поют", "поёшь", "поешь", "пою", "поём", "поем", "поёте", "поете", "петь",
    "спеть", "споёт", "споет", "споют", "спою",
    "исполняет", "исполняют", "исполняешь", "исполняю", "исполняем", "исполняете",
    "играет", "играют", "играешь", "играю", "играем", "играете",
    "звучит", "звучат", "звучишь", "звучу", "звучим", "звучите"}
def _music_clean211(text):
    # Чистка запроса от служебных слов, регистр запроса сохраняем ("Кино - Кукушка", "Comfortably Numb").
    _t = (text or "").strip()
    for _ph in sorted(_MUSIC_PHRASES211, key=len, reverse=True):
        _t = re.sub(re.escape(_ph), " ", _t, flags=re.I)
    _out = []
    for _w in re.split(r"[\s,.;:!?«»\"'()\[\]]+", _t):  # FIX 211b: дефис - НЕ разделитель, иначе "Кино - Кукушка" -> "Кино Кукушка"
        if _w and _w.lower() not in _MUSIC_WORDS211:
            _out.append(_w)
    return " ".join(_out).strip()
async def _music_gate211(user_id, user_text):
    import time as _time211
    _low = (user_text or "").lower().strip()
    _ctx = _MUSIC_CTX211.get(user_id) or {}
    if _ctx and _time211.time() - _ctx.get("ts", 0) > 1800:
        _ctx = {}
        _MUSIC_CTX211.pop(user_id, None)
    # Выбор из предложенного ловим ВСЕГДА, даже без контекста: иначе "Первая" после
    # предложения мозга падает мозгу, а мозг отвечает "Не поняла". Игры/поездку не трогаем.
    if _low in ("первая", "первый", "первое", "1", "давай первую", "давай первый", "первая!", "первый!"):
        if user_id in GAME_STATE or user_id in GUBAKHA_PENDING:
            return None
        if _ctx.get("links"):
            return "Вот 🙂\n" + _ctx["links"]
        _MUSIC_PENDING217[user_id] = _time211.time()
        return "Первую из чего? Напиши: Найди Pink Floyd - Comfortably Numb 🙂"
    # FIX 217 (2.97): ждём название после вопроса "Какую песню найти?".
    # Было: "Найдёшь песню?" -> "Что найти?" -> "Comfortably Numb" падало мозгу, а мозг врал
    # "Поиск уже выполнен - вот ссылка: [ссылка]" и "поищите сами" - ссылок не было вообще.
    # Стало: следующий ответ - это название, ищем его кодом. Не название (фича, small talk,
    # команда) - pending сбрасываем и не перехватываем, пусть обработает обычный поток.
    _pend217 = _MUSIC_PENDING217.get(user_id) or 0
    if _pend217 and _time211.time() - _pend217 > 1800:
        _pend217 = 0
        _MUSIC_PENDING217.pop(user_id, None)
    if _pend217 and not _low.startswith("/"):
        _not_title217 = ("стать", "факт", "погод", "напомн", "запомн", "опрос", "поезд", "тур", "рецепт", "перев", "игр", "фильм", "сериал", "книг", "мульт", "анекдот", "шутк", "новость", "новост", "курс", "валют", "доллар", "евро", "рубл", "цен", "стоим", "адрес", "телефон", "контакт", "работ", "ваканс")
        _smalltalk217 = ("привет", "пока", "спасибо", "благодарю", "да", "нет", "ага", "угу", "ок", "окей", "хорошо", "понял", "поняла", "ладно", "не знаю", "не помню", "забыл", "забыла")
        if _low.strip() in _smalltalk217 or any(m in _low for m in _not_title217):
            _MUSIC_PENDING217.pop(user_id, None)
        else:
            # FIX 217d (2.97): пустая чистка = переспросить название, а НЕ fallback на сырой текст.
            # Было: "Найди мне песню" при pending падало в search_yandex_music сырым текстом,
            # тот срезал его до пустого и отвечал своим "Что найти?" - pending при этом не трогался.
            _q217 = _music_clean211(user_text)
            if not _q217:
                return "Какую песню найти? Напиши название или исполнителя, например: Найди Кино - Кукушка 🙂"
            _links217 = await search_yandex_music(_q217)
            _MUSIC_PENDING217.pop(user_id, None)
            _MUSIC_CTX211[user_id] = {"query": _q217, "track": _q217, "links": _links217, "ts": _time211.time()}
            return _links217
    if any(w in _low for w in ("поиграем", "играть", "в города", "угадай", "камень", "ножницы")):
        return None  # "давай поиграем" - игра, а не музыка
    _strong = any(w in _low for w in ("песн", "трек", "музык", "альбом", "клип", "послушать", "включи", "поставь музыку"))
    # FIX 216 (2.96): глаголы - по префиксу: "найд" ловит найди/найти/найдёшь/найдёт/найдут/найду, "поищ" - поищи/поищешь/поищет, "включ"/"постав" - включишь/поставишь. Иначе "Найдёшь песню?" при контексте пересылала старые ссылки вместо вопроса про название.
    _verb = any(v in _low for v in ("найд", "поищ", "поиск", "можешь найти", "можешь поискать", "включ", "постав"))
    _weak = any(w in _low for w in ("видео", "ютуб", "youtube", "rutube", "версию", "версия", "ссылку", "ссылка", "ссылки", "скинь", "давай", "первая", "первый", "первое", "вторая", "второй", "второе", "я про", "не видно", "ещё раз", "еще раз"))
    _is_music = _strong or (_verb and any(w in _low for w in ("песн", "трек", "музык", "альбом", "клип", "послушать")))
    # FIX 215b (2.95): "Найди Кино - Кукушка" - глагол + название, без слова "песня".
    # Было: гейт возвращал None, запрос падал мозгу, а промпт врёт мозгу "ссылки уже даны" - ссылок не было.
    # Не-музыкальные "Найди..." не трогаем - по маркерам других фич.
    if not _is_music and _low.startswith(("найд", "поищ")) and not any(m in _low for m in ("стать", "факт", "погод", "напомн", "запомн", "опрос", "поезд", "тур", "рецепт", "перев", "игр", "фильм", "сериал", "книг", "мульт", "анекдот", "шутк", "новость", "новост", "курс", "валют", "доллар", "евро", "рубл", "цен", "стоим", "адрес", "телефон", "контакт", "работ", "ваканс")):
        _is_music = True
    if not _is_music:
        if not (_weak and (_ctx or (_low.startswith("я про") and re.search(r"[a-z]", _low)))):
            return None
    _clean = _music_clean211(user_text)
    if not _clean and _ctx.get("links"):
        # FIX 215 (2.95): новый запрос без названия - НЕ пересылаем старые ссылки.
        # Было: "Найди мне песню" при любом контексте отвечала "Вот, держи" ссылками на прошлый
        # запрос (в диалоге Кира - ссылки на "могу"). Повтор - только для повторов.
        _fresh215 = (any(w in _low for w in ("песн", "трек", "музык", "альбом", "клип", "послушать"))
                      and (_verb or "нужн" in _low or "ищу" in _low or "искать" in _low
                           or "поможешь" in _low or "помоги" in _low or "помочь" in _low))
        if _fresh215:
            _MUSIC_PENDING217[user_id] = _time211.time()
            return "Какую песню найти? Напиши название или исполнителя, например: Найди Кино - Кукушка 🙂"
        # "Давай", "В Ютубе должна быть", "Не видно ссылки", "Скинь ещё раз ссылку" - повтор ссылок, а не мозг.
        return "Вот, держи 🙂\n" + _ctx["links"]
    if _low.startswith("я про"):
        _q = _clean or None
        if not _q:
            return None
    elif _ctx.get("query") and (any(k in _low for k in ("верси", "гилмор", "гимор", "помпе", "концерт", "live", "акустич", "студийн")) or re.search(r"(?:19|20)\d{2}", user_text or "")):
        # Уточнение версии: "Поищи. Но хочется версию от Девида Гилмора 2006 года в Помпеях" -> трек из контекста + спеки.
        _specs = []
        if "гилмор" in _low or "гимор" in _low:
            _specs.append("David Gilmour")
        if "помпе" in _low:
            _specs.append("Pompeii")
        _specs += re.findall(r"(?:19|20)\d{2}", user_text or "")
        _q = ((_ctx.get("track") or _ctx["query"]) + " " + " ".join(_specs)).strip()
    else:
        _q = _clean or None
        if not _q:
            if _ctx.get("links"):
                return "Вот 🙂\n" + _ctx["links"]
            if "популярн" in _low:
                _MUSIC_PENDING217[user_id] = _time211.time()
                return "Чью песню ищешь? Напиши, например: Найди Pink Floyd - Comfortably Numb 🙂"
            _MUSIC_PENDING217[user_id] = _time211.time()
            return "Что найти? Напиши, например: Найди Кино - Кукушка"
    _links = await search_yandex_music(_q)
    _MUSIC_CTX211[user_id] = {"query": _q, "track": _q, "links": _links, "ts": _time211.time()}
    return _links


# FIX 209 (2.89): факт без дублей и повторов.
_LAST_FACTS209 = {}  # user_id -> [последние 5 фактов]
_FACT_BUSY209 = set()  # user_id, которым прямо сейчас генерируем факт
async def _get_fact209(user_id):
    """Один факт: проверка в КОДЕ, а не в промпте. FIX 210 (2.90)."""
    # Было (2.89): "Не повторяй эти факты" в промпте - мозг понял это как невыполнимое
    # ограничение, извинялся "Не нашла подходящий факт" и переходил на формальное "вам",
    # а осьминога при этом всё равно разок повторил. Стало: промпт чистый, а повтор,
    # извинения и чистое вступление ("Не знаю, сейчас гляну") ловим кодом и повторяем
    # с другой темой. strip_openers возвращает оригинал, если после чистки пусто, -
    # поэтому пустое/извинение считаем браком здесь, а не верим чистке.
    import difflib as _dl210
    _topics210 = ["космос", "история", "животные", "технологии", "наука", "география", "спорт", "искусство"]
    _prev210 = _LAST_FACTS209.get(user_id) or []
    def _norm210(t):
        _t = re.sub(r"[^\w\s]", " ", (t or "").lower(), flags=re.U)
        return re.sub(r"\s+", " ", _t).strip()
    def _bad210(t):
        _l = (t or "").strip().lower()
        if not _l or len(_l) < 15:
            return True
        if _l.startswith(("не нашла", "не знаю", "не смогла", "не могу", "извини", "прости", "к сожалению")):
            return True
        if "не нашла подходящий" in _l or "пользователь просит" in _l:
            return True
        return False
    def _dup210(t):
        # FIX 210b: SequenceMatcher один не годится - короткий факт внутри длинного
        # ("У осьминогов три сердца!" в "...три сердца! Одно гонит...") даёт всего 0.46.
        # Дубль = подстрока ИЛИ 80% слов короткого факта есть в длинном ИЛИ ratio > 0.55.
        _n = _norm210(t)
        _nw = set(_n.split())
        for _p in _prev210:
            _pn = _norm210(_p)
            if not _n or not _pn:
                continue
            if _n in _pn or _pn in _n:
                return True
            _pw = set(_pn.split())
            _small, _big = (_nw, _pw) if len(_nw) <= len(_pw) else (_pw, _nw)
            if _small and len(_small & _big) / len(_small) >= 0.8:
                return True
            if _dl210.SequenceMatcher(None, _n, _pn).ratio() > 0.55:
                return True
        return False
    _base210 = "Расскажи один интересный факт из любой сферы - наука, космос, история, животные, технологии. Коротко и интересно, без имени и максимум 1 смайл. Сразу факт, без вступлений: без «не знаю», «сейчас гляну», «о, нашла», «ого», «конечно»."
    for _att210 in range(3):
        _prompt210 = _base210 if _att210 == 0 else _base210 + f" Тема: {_topics210[_att210 % len(_topics210)]}."
        try:
            _f210 = await ask_efka(user_id, _prompt210)
        except Exception:
            _f210 = None
        _f210 = strip_openers(_f210) if _f210 else ""
        if _bad210(_f210) or _dup210(_f210):
            continue
        _lst210 = _LAST_FACTS209.setdefault(user_id, [])
        _lst210.append(_f210)
        del _lst210[:-5]
        return _f210
    _fallback210 = "Мозг работает! Интересный факт: у медуз нет мозга, но они живут уже 650 миллионов лет!"
    _lst210 = _LAST_FACTS209.setdefault(user_id, [])
    _lst210.append(_fallback210)
    del _lst210[:-5]
    return _fallback210

def needs_internet(text):
    low = (text or "").lower()
    triggers = ["новост", "что случилось", "что произошло", "погода", "курс", "цена", "сколько стоит", "кто выиграл", "счет", "актуальн", "сейчас", "сегодня", "вчера", "2026", "найди", "поищи", "интернет", "гугл", "что в мире", "последние", "кто такой", "кто такая", "что такое", "что это", "расскажи про", "расскажи о", "что значит", "чем известен", "чем известна", "биографи", "где находится", "когда будет", "кто победил", "что за", "телеграм", "telegram", "вконтакте", "сообществ"]
    return any(w in low for w in triggers)

async def generate_efka_voice(text):
    try:
        import edge_tts
    except ImportError:
        print("edge-tts not installed", flush=True)
        return None
    clean = re.sub(r'[\U0001F000-\U0001FAFF\U00002600-\U000027BF]', '', text or "")
    clean = clean.strip()
    # Edge TTS fails on empty or too long text
    if not clean:
        print("Edge TTS: empty text, skip", flush=True)
        return None
    if len(clean) > 800:
        clean = clean[:800]
    # Try Dariya first, then Svetlana as fallback - WITHOUT rate/pitch, they cause "No audio was received" on Render
    for voice in ["ru-RU-SvetlanaNeural", "ru-RU-DariyaNeural", "ru-RU-DmitryNeural"]:
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
        tmp.close()
        try:
            communicate = edge_tts.Communicate(clean, voice)
            await communicate.save(tmp.name)
            import os as _os
            if _os.path.getsize(tmp.name) > 1000:
                print(f"Edge TTS OK: {voice}, size={_os.path.getsize(tmp.name)}", flush=True)
                return tmp.name
            else:
                print(f"Edge TTS empty file for {voice}, trying next", flush=True)
                _os.remove(tmp.name)
        except Exception as e:
            print(f"Edge TTS error for {voice}: {e}", flush=True)
            try:
                import os as _os2
                if _os2.path.exists(tmp.name):
                    _os2.remove(tmp.name)
            except Exception:
                pass
            continue
    print("Edge TTS: all voices failed", flush=True)
    return None


async def send_voice_safe(message_or_chat, audio_path, answer_text=""):
    """Отправить голосовое, если запрещено - отправить как аудио-файл."""
    try:
        # message_or_chat can be Message or (bot, chat_id)
        if hasattr(message_or_chat, 'answer_voice'):
            await message_or_chat.answer_voice(types.FSInputFile(audio_path))
        else:
            bot_obj, chat_id = message_or_chat
            await bot_obj.send_voice(chat_id, types.FSInputFile(audio_path))
        return True
    except Exception as e:
        print(f"Voice send failed ({e}), trying audio file", flush=True)
        try:
            if hasattr(message_or_chat, 'answer_audio'):
                await message_or_chat.answer_audio(types.FSInputFile(audio_path))
            else:
                bot_obj, chat_id = message_or_chat
                await bot_obj.send_audio(chat_id, types.FSInputFile(audio_path))
            return True
        except Exception as e2:
            print(f"Audio send failed too: {e2}", flush=True)
            if hasattr(message_or_chat, 'answer') and answer_text:
                await message_or_chat.answer(answer_text)
            return False

def get_history(user_id, limit=30):
    cur = db.execute("SELECT role, content FROM history WHERE user_id=? ORDER BY rowid DESC LIMIT ?", (user_id, limit))
    rows = list(cur.fetchall())
    return [{"role": r, "content": c} for r, c in reversed(rows)]
def get_memories(user_id, limit=8):
    cur = db.execute("SELECT date, summary, mood, important FROM memories WHERE user_id=? ORDER BY rowid DESC LIMIT ?", (user_id, limit))
    out = ""
    for d, s, m, i in reversed(list(cur.fetchall())):
        out += f"\n[{d}] {s} | {m} | {i}"
    return out

# === ПРАВИЛО ИМЕНИ КИРА: называть РЕДКО, только когда необходимо! ===
# Кир пожаловался: "Она опять меня по имени в каждом сообщении называет!"
# Правило: имя - только в 1 из ~12 сообщений, и только когда это реально нужно:
# - поддержка / утешение / важный момент, - долгое молчание, - доброе утро
# В обычных ответах - БЕЗ имени! Никакого "Кирюша" в каждом сообщении!
_name_counter = {"n": 0}
_OPENERS155 = [r"не знаю,?\s+(сейчас\s+)?(гляну|посмотрю|проверю|узнаю)[,.!…\s]*", r"сейчас\s+(гляну|посмотрю|проверю|узнаю)[,.!…\s]*", r"о,?\s*(нашла|нашёл|нашел)[,.!…\s]*", r"вот факт[:\s]*", r"вот что я (нашла|нашёл|нашел)[,.!…\s]*", r"ого[!…\s]*", r"конечно[,.!…\s]*", r"отличный вопрос[.!…\s]*", r"хороший вопрос[.!…\s]*"]
def strip_openers(text):
    # FIX 155: срезаем шаблонные вступления в начале ответа, если модель всё равно с них начала. Тело ответа не трогаем.
    if not text:
        return text
    out = text.strip()
    for _ in range(4):
        _before = out
        for _pat in _OPENERS155:
            out = re.sub(r"^" + _pat, "", out, flags=re.I).strip()
        if out == _before:
            break
    return out or text

def enforce_short(text):
    # Правило Кира: КОРОТКО! Максимум 1 вопросительное предложение! Не растекаться!
    if not text:
        return text
    # Убираем лишние вопросы: оставляем только первый "?"!
    # Разбиваем на предложения
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out = []
    q_count = 0
    for p in parts:
        if "?" in p:
            q_count += 1
            if q_count > 1:
                # Второй вопрос - выкидываем! Заменяем "?" на "."
                p = p.replace("?", ".")
                # Если после замены это стало пустым вопросом - пропускаем
                if p.strip() in [".", ""]:
                    continue
        out.append(p)
        if len(out) >= 3:  # максимум 3 коротких предложения!
            break
    res = " ".join(out).strip()
    # Максимум 400 символов - длинные режем!
    if len(res) > 400:
        res = res[:400].rsplit(".", 1)[0] + "."
    return res

def strip_meta_reasoning142(text):
    # FIX 142: модель (Groq gpt-oss) иногда рассуждает вслух: "**Суть** ... **Шаги создания** 1. ...".
    # До тебя должен доходить только результат: заголовок "Суть" убираем, блок "Шаги создания" режем.
    # Работаем ТОЛЬКО при сигнатуре утечки (заголовок "Суть" в начале) - обычные ответы не трогаем.
    # Если порядок обратный (Суть -> Шаги -> Ответ) - берём текст после "Ответ", а не режем его.
    if not text:
        return text
    _t = (text or "").strip()
    _m142 = re.match(r"^\s*(?:\*\*|#{1,3}\s*)?Суть[:\s*]*", _t)
    if not _m142:
        return text
    _t = _t[_m142.end():].lstrip("\n ")
    _cut142 = re.search(r"(?:\*\*|#{1,3}\s*)?Шаги создания", _t)
    if _cut142:
        _after142 = _t[_cut142.end():]
        _ans142 = re.search(r"(?:\*\*|#{1,3}\s*)?(Ответ|Итог|Результат)\b", _after142)
        if _ans142:
            _t = _after142[_ans142.end():].lstrip(":* \n")
        else:
            _t = _t[:_cut142.start()].rstrip()
    for _h142 in ["Рассуждение", "Мои рассуждения", "Ход мыслей", "План ответа", "Разбор задачи"]:
        _c142 = re.search(r"(?:\*\*|#{1,3}\s*)?" + _h142, _t)
        if _c142:
            _t = _t[:_c142.start()].rstrip()
    return _t or text

def clean_name(text):
    # Страховка: убираем "Кирюша" / "Кир" из обычных ответов, если ИИ все равно вставил!
    # Оставляем только если это редкое "разрешенное" сообщение - его помечают отдельно.
    if not text:
        return text
    # Убираем обращения в начале и в середине
    text = re.sub(r"\bКирюша\b[,.!]?\s*", "", text)
    text = re.sub(r"\bКириллчик\b[,.!]?\s*", "", text)
    text = re.sub(r"\bПривет, Кир\b[,.!]?\s*", "Привет! ", text)
    text = re.sub(r"\bКир\b[,.!]?\s*", "", text)
    # Чистим двойные пробелы и пустые начала
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()

def get_user_data(user_id):
    cur = db.execute("SELECT facts, style, voice_mode FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if not row:
        return ("", "", 0)
    return (row[0] or "", row[1] or "", row[2] if row[2] is not None else 0)

def get_user_name(user_id):
    cur = db.execute("SELECT name FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if not row or not row[0] or row[0] == "друг":
        return None  # НЕ Кир! Неизвестный - это гость, не хозяин!
    return row[0]

def is_owner(user_id, tg_name=None):
    # Хозяин - только Кир! Друг - гость, даже если его тоже зовут Кирилл!
    if OWNER_ID and user_id == OWNER_ID:
        return True
    if OWNER_ID and user_id != OWNER_ID:
        return False
    # Если OWNER_ID не задан - хозяин только по юзернейму Kirilliyus
    if tg_name in ("Kirilliyus",):
        return True
    # По имени из базы: только если в базе именно Кирилл И это первый юзер - нет, проверяем по юзернейму
    return False

def save_user_name(user_id, tg_name):
    # FIX 97: имя из Telegram НЕ перезаписывает имя, сказанное в диалоге.
    # Было: каждое сообщение ставило name=Kirilliyus (first_name), поэтому "Кирилл" из диалога терялся.
    # Стало: если в базе уже есть настоящее имя (Кирилл/Кир/любое, сказанное в диалоге) - не трогаем.
    if not tg_name or tg_name == "друг":
        return
    if tg_name in ("Kirilliyus", "Кирилл", "Kirill", "Кир"):
        tg_name = "Кирилл"
    # FIX 169: сохранение имени тоже никогда не роняет ответ - та же причина, что у save_message.
    try:
        _cur = db.execute("SELECT name FROM users WHERE user_id=?", (user_id,))
        _row = _cur.fetchone()
        if _row and _row[0] and _row[0] not in ("друг", "", None):
            return  # имя уже есть - не затираем его ником из Telegram
        db.execute("INSERT INTO users (user_id, name) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name", (user_id, tg_name))
    except Exception as _e169:
        print(f"save_user_name fail (ответ всё равно пойдёт): {_e169}", flush=True)
        return
    db.commit()

_RU_MONTHS_97 = {"января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6, "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
                 "январе": 1, "феврале": 2, "марте": 3, "апреле": 4, "мае": 5, "июне": 6, "июле": 7, "августе": 8, "сентябре": 9, "октябре": 10, "ноябре": 11, "декабре": 12}
def calc_age_97(day, month, year):
    from datetime import date as _d97
    _today = _d97.today()
    _age = _today.year - year - ((_today.month, _today.day) < (month, day))
    return _age

def parse_and_save_identity_97(user_id, text):
    """FIX 97: прямой парсер имени + даты рождения. НЕ отдаём это мозгу (он ответил про тельца и ничего не сохранил).
    Ловит: 'Меня зовут Кирилл, я родился 21 апреля 1983 года' / 'я родился 21.04.1983' / 'мне 43 года'.
    Возвращает текст подтверждения или None, если в сообщении нет имени/даты/возраста."""
    if not text:
        return None
    _low = text.lower()
    _is_identity = ("зовут" in _low or "родился" in _low or "родилась" in _low or "дата рождения" in _low or "день рождения" in _low or re.search(r"мне\s+\d+\s*(лет|года|год)", _low) or re.search(r"\b\d{1,2}\.\d{1,2}\.\d{4}\b", text))
    if not _is_identity:
        return None
    _name = None
    _m_name = re.search(r"(?:меня\s+зовут|зовут|моё имя|мое имя|я\s+)([А-ЯЁ][а-яё]+)", text)
    if _m_name and _m_name.group(1).lower() not in ("родился", "родилась"):
        _name = _m_name.group(1)
    _birth = None
    _m_d = re.search(r"(\d{1,2})\s+([а-яё]+)\s+(\d{4})", _low)
    if _m_d and _m_d.group(2) in _RU_MONTHS_97:
        _birth = (int(_m_d.group(1)), _RU_MONTHS_97[_m_d.group(2)], int(_m_d.group(3)))
    if not _birth:
        _m_d2 = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b", text)
        if _m_d2:
            _birth = (int(_m_d2.group(1)), int(_m_d2.group(2)), int(_m_d2.group(3)))
    _age_direct = None
    _m_age = re.search(r"мне\s+(\d{1,3})\s*(?:лет|года|год)", _low)
    if _m_age:
        _age_direct = int(_m_age.group(1))
    if not _name and not _birth and _age_direct is None:
        return None
    _facts, _style, _vm = get_user_data(user_id)
    _parts = []
    if _name:
        # Пишем имя напрямую в колонку name, минуя save_user_name (он теперь не перезаписывает, но тут - явное указание)
        db.execute("INSERT INTO users (user_id, name) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name", (user_id, _name))
        _parts.append(f"Имя: {_name}")
    _age = _age_direct
    if _birth:
        _age = calc_age_97(*_birth)
        _parts.append(f"Дата рождения: {_birth[0]:02d}.{_birth[1]:02d}.{_birth[2]}")
    if _age is not None:
        _parts.append(f"Возраст: {_age} лет")
    _new_facts = (_facts or "")
    for _p in _parts:
        _key = _p.split(":")[0]
        _new_facts = re.sub(rf"{_key}: [^\n;]*;?\s*", "", _new_facts)
    _new_facts = (_new_facts.strip() + " " + "; ".join(_parts)).strip()
    db.execute("UPDATE users SET facts=? WHERE user_id=?", (_new_facts, user_id))
    db.commit()
    try:
        # FIX 157: sync-функция - бэкап в отдельном потоке, чтобы не блокировать event loop.
        __import__("threading").Thread(target=backup_memory_to_github, daemon=True).start()
    except Exception:
        pass
    _who = _name or get_user_name(user_id) or "друг"
    if _birth and _age is not None:
        return f"Запомнила! {_who}, ты родился {_birth[0]:02d}.{_birth[1]:02d}.{_birth[2]} — тебе сейчас {_age} лет. Теперь тест памяти покажет ✅."
    if _name and _age is not None:
        return f"Запомнила! Тебя зовут {_name}, тебе {_age} лет."
    if _name:
        return f"Запомнила! Тебя зовут {_name}."
    return f"Запомнила! Тебе {_age} лет."
def save_message(user_id, role, content):
    # FIX 154: запись в БД под локом - главный путь записи, чтобы параллельные сообщения не бились.
    # FIX 169 (2.69): запись в историю НИКОГДА не должна ронять ответ. Было: без try - ошибка БД убивала хэндлер
    # ДО message.answer. А в группе save_message пропускается (if not _is_group156) - поэтому группа отвечала,
    # а личка молчала. Теперь ошибка записи только логируется, а ответ всё равно идёт.
    try:
        with DB_LOCK:
            db.execute("INSERT INTO history VALUES (?, ?, ?, ?)", (user_id, role, content, datetime.now().isoformat()))
            db.execute("UPDATE users SET last_message=? WHERE user_id=?", (datetime.now().isoformat(), user_id))
            db.commit()
    except Exception as _e169:
        print(f"save_message fail (ответ всё равно пойдёт): {_e169}", flush=True)

def _history_save193(user_id, answer):
    # FIX 200 (2.84): в историю - без HTML-разметки, иначе мозг видит 7 строк тегов на каждую музыкальную просьбу.
    # Было: ответ с <a href> сохранялся как есть. Стало: блок ссылок -> "[ссылки на музыку/видео]", остальное - с чистыми тегами.
    # Сигнатура блока - "Послушать" (музыка), а не "Посмотреть": карточки Губахи тоже содержат ссылки, их не трогаем.
    try:
        _a = answer or ""
        if "<a href" in _a and "Послушать" in _a:
            save_message(user_id, "assistant", "[ссылки на музыку/видео]")
            return
        save_message(user_id, "assistant", re.sub(r"<[^>]+>", "", _a))
    except Exception:
        try:
            save_message(user_id, "assistant", answer)
        except Exception:
            pass
async def extract_facts_and_learn(user_id):
    hist = get_history(user_id, limit=20)
    if len(hist) < 10:
        return
    old_facts, old_style, _ = get_user_data(user_id)
    prompt = "Ты Эфка.\n" + f"ДОСЬЕ: {old_facts}\n" + f"СТИЛЬ: {old_style}\n" + f"ДИАЛОГ: {json.dumps(hist, ensure_ascii=False)}\n" + 'Верни JSON: {"facts": "...", "style": "...", "important": "..."} Только JSON.'
    try:
        ga_learn = await ask_gemini(user_id, prompt, [])
        # FIX 157: Gemini возвращает JSON в ```json-заборе - срезаем его, иначе json.loads падает и обучение не происходит.
        _clean157 = (ga_learn or "").strip()
        if _clean157.startswith("```"):
            _clean157 = re.sub(r"^```[a-zA-Z]*\s*", "", _clean157)
            _clean157 = re.sub(r"\s*```$", "", _clean157)
        data = json.loads(_clean157) if _clean157 else {}
        # FIX 104: КОРЕНЬ потери возраста. Gemini при перезаписи досье выкидывал "Дата рождения" и "Возраст",
        # оставляя только имя - поэтому тест потом говорил "возраст - нет", хотя Кир его называл.
        # Стало: строки Имя / Дата рождения / Возраст из СТАРОГО досье всегда дописываем обратно, если их нет в новом.
        _new_facts = data.get("facts", "") or ""
        for _key in ("Имя", "Дата рождения", "Возраст"):
            _m104 = re.search(rf"{_key}: [^\n;]*", old_facts or "")
            if _m104 and _key not in _new_facts:
                _new_facts = (_new_facts.strip() + "; " + _m104.group(0)).strip()
        db.execute("UPDATE users SET facts=?, style=? WHERE user_id=?", (_new_facts, data.get("style", ""), user_id))
        # FIX 158: новое в досье - заодно событие в эпизодическую память.
        try:
            episodic_add158(user_id, "Новое в досье: " + (_new_facts or "")[:300], 2)
        except Exception:
            pass
        db.commit()
    except Exception as e:
        print(f"Learn error: {e}", flush=True)
async def make_daily_memory(user_id):
    hist = get_history(user_id, limit=100)
    if len(hist) < 5:
        return
    prompt = "Ты Эфка. Выжимка дня.\n" + f"Диалог: {json.dumps(hist[-50:], ensure_ascii=False)}\n" + 'Верни JSON: {"summary": "...", "mood": "...", "important": "..."} Только JSON.'
    try:
        ga_learn = await ask_gemini(user_id, prompt, [])
        # FIX 157: Gemini возвращает JSON в ```json-заборе - срезаем его, иначе json.loads падает и обучение не происходит.
        _clean157 = (ga_learn or "").strip()
        if _clean157.startswith("```"):
            _clean157 = re.sub(r"^```[a-zA-Z]*\s*", "", _clean157)
            _clean157 = re.sub(r"\s*```$", "", _clean157)
        data = json.loads(_clean157) if _clean157 else {}
        db.execute("INSERT INTO memories VALUES (?, ?, ?, ?, ?)", (user_id, datetime.now().strftime("%d.%m.%Y"), data.get("summary", ""), data.get("mood", ""), data.get("important", "")))
        try:
            consolidate_memory158(user_id)
        except Exception:
            pass
        db.commit()
    except Exception as e:
        print(e, flush=True)


# Причина глупости в 89: ask_gemini брал только последние 6 сообщений, а температура 0.9
# заставляла каждый раз начинать заново. Теперь: 20 сообщений + тема диалога + температура 0.7
def get_current_topic(user_id):
    """Вынимает текущую тему из последних 20 сообщений. Возвращает строку темы или ''."""
    try:
        hist = get_history(user_id, limit=20)
        if not hist:
            return ""
        # Берём последние сообщения пользователя, ищем самую длинную осмысленную фразу-тему
        # Приоритет: последнее сообщение пользователя с существительным длиннее 3 букв
        user_msgs = [h.get("content","") for h in hist if h.get("role")=="user"]
        if not user_msgs:
            return ""
        # Если последнее сообщение короткое (да, ага, и?, дальше, а что потом) - тема = предыдущее длинное
        last = user_msgs[-1].strip().lower()
        short_replies = {"да","ага","угу","и?","и что","дальше","а дальше","а что потом","продолжай","расскажи","и","ну","а?","что?","понятно","ок","окей","хорошо","давай","а потом","а дальше что"}
        if last in short_replies or len(last) <= 4:
            # берём предыдущее длинное сообщение
            for m in reversed(user_msgs[:-1]):
                if len(m.strip()) > 10:
                    return m.strip()[:200]
            return ""
        # Иначе тема = последнее сообщение пользователя, если оно не команда
        if any(last.startswith(p) for p in ["/", "сделай статью", "погода", "напомни", "поставь", "включи"]):
            # команда - ищем тему до неё
            for m in reversed(user_msgs[:-1]):
                if len(m.strip()) > 10:
                    return m.strip()[:200]
            return ""
        return user_msgs[-1].strip()[:200]
    except Exception:
        return ""

def is_short_continuation(text):
    """Короткий ответ = продолжение той же темы, а не новая тема!"""
    if not text:
        return False
    t = text.strip().lower()
    return t in {"да","ага","угу","и?","и что","дальше","а дальше","а что потом","продолжай","расскажи","и","ну","а?","что?","понятно","ок","окей","хорошо","давай","а потом","а дальше что","а что дальше","а почему","а как","а зачем","серьёзно","правда","неужели","а ты","а ты что","а ты как"} or (len(t) <= 6 and t in {"да","нет","ага","угу","и?"})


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
        return None
    if not GEMINI_API_KEY:
        return None
    try:
        import aiohttp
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
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
                    async with s.post(url, json=payload) as r:
                        if r.status != 200:
                            print(f"Gemini {model} failed {r.status}", flush=True)
                            LAST_BRAIN_ERROR["Gemini"] = f"HTTP {r.status}"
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
                    if _m143 in ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-flash-latest", "gemini-2.5-flash"]:  # FIX 221 (3.01): skip-лист = список уже попробованных выше.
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
        return None

DEEPSEEK_402_UNTIL = 0

async def ask_deepseek(user_id, text, history):
    if brain_blocked158("deepseek"):
        return None
    global DEEPSEEK_402_UNTIL
    if not DEEPSEEK_API_KEY:
        return None
    # FIX 153: после 402 не дёргаем DeepSeek час - экономит время ответа (сам DeepSeek в цепочке остаётся).
    import time as _time153
    if _time153.time() < DEEPSEEK_402_UNTIL:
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
        return None
    """Groq - аварийный мозг, 3 бесплатные модели по очереди!"""
    if not GROQ_API_KEY:
        return None
    try:
        import aiohttp
        msgs = [{"role": "system", "content": get_system_prompt(user_id)}]
        for h in history[-20:]:
            msgs.append({"role": h.get("role", "user"), "content": h.get("content", "")})
        msgs.append({"role": "user", "content": text})
        # 3 бесплатные модели Groq по очереди!
        for model in ["openai/gpt-oss-120b", "moonshotai/kimi-k2-instruct-0905", "llama-3.3-70b-versatile"]:  # FIX 221 (3.01): kimi-k2-instruct снят 15.04.2026 (теперь -0905), qwen3-32b закрыт для free/dev 17.07.2026.
            try:
                payload = {"model": model, "messages": msgs, "temperature": 0.9, "max_tokens": 1000}
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as s:
                    async with s.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}, json=payload) as r:
                        if r.status != 200:
                            print(f"Groq {model} failed {r.status}", flush=True)
                            continue
                        data = await r.json()
                        ans = data["choices"][0]["message"]["content"].strip()
                        if ans:
                            print(f"Answered via Groq {model}", flush=True)
                            STABILITY["last_brain"] = f"Groq ({model})"
                            return ans
            except Exception as e:
                print(f"Groq {model} error: {e}", flush=True)
                continue
        return None
    except Exception as e:
        print(f"Groq error: {e}", flush=True)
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
        return None
    """FIX 91: YandexGPT - 4-й мозг, последний в цепочке.
    Нужны в Render: YANDEX_API_KEY + YANDEX_FOLDER_ID.
    Без них - возвращает None, бот работает на старых мозгах.
    Модель: из YANDEX_MODEL, по умолчанию aliceai-llm-flash (Алиса).
    """
    if not YANDEX_API_KEY or not YANDEX_FOLDER_ID:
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
        return None



# FIX 109: город выезда - бот сначала уточняет его, а не ищет наугад из Тюмени.
GUBAKHA_PENDING = {}
GUBAKHA_CITIES = [
    ("тюмен", "Тюмень"), ("перм", "Пермь"), ("екатеринбург", "Екатеринбург"),
    ("челябинск", "Челябинск"), ("курган", "Курган"), ("казан", "Казань"),
    ("самар", "Самара"), ("ульяновск", "Ульяновск"), ("ижевск", "Ижевск"),
    ("киров", "Киров"), ("москв", "Москва"), ("петербург", "Санкт-Петербург"),
    ("питер", "Санкт-Петербург"), ("уфа", "Уфа"), ("лысьв", "Лысьва"),
]
def _detect_city_gubakha(low_text):
    for _stem, _name in GUBAKHA_CITIES:
        if _stem in (low_text or ""):
            return _name
    return None

# FIX 108: Выезды на Губаху - ЖИВОЙ поиск, а не выдумка из памяти.
# Бот НЕ знает фирм наизусть: при каждом запросе он ищет в сети (DuckDuckGo, без ключа),
# собирает результаты и отдаёт список со ссылками. Цены/даты - только те, что написаны у фирм.
# FIX 117: Губаха - ТЩАТЕЛЬНЫЙ поиск. Раньше было 4 общих запроса - популярные фирмы в выдачу не попадали.
# Стало: общие запросы + ОТДЕЛЬНЫЙ запрос по КАЖДОЙ популярной фирме + запросы по ВК/Telegram.
# Фирмы - это только список ЗАПРОСОВ, а не готовые ответы: цены/даты берутся только из того, что нашлось в сети.
# Если по фирме ничего не нашлось - честно пишем это, а не выдумываем её выезды.
GUBAKHA_FIRMS = [
    ("Energy Trip", ["energy trip", "energy-trip", "энерджи трип"]),
    ("Тайга", ["тайга"]),
    ("Пушка", ["пушка"]),
    ("Небо", ["небо"]),
    ("Susanin Trip", ["susanin", "susanin trip", "сусанин"]),
    ("Сибирский Пилигрим", ["пилигрим", "пиллигрим", "сибирский пилигрим"]),
]
# FIX 120: приоритетные источники фирм - ссылки от Кира. Бот сначала берёт данные с этих страниц,
# а поиск только дополняет. Карточка всегда показывает эти ссылки, даже если поиск ничего не нашёл.
GUBAKHA_FIRM_SOURCES = {
    "Тайга": {"vk": "https://vk.ru/taiga_club", "tg": "https://t.me/taigaclub", "max": "https://max.ru/taiga_club", "insta": "https://www.instagram.com/taigaclub.new/"},
    "Energy Trip": {"vk": "https://vk.ru/ettmn", "insta": "https://www.instagram.com/energy_trip_/"},
    "Пушка": {"vk": "https://vk.ru/pushka_trip72", "insta": "https://www.instagram.com/pushka_trip72/"},
    "Небо": {"vk": "https://vk.ru/nebo72", "tg": "https://t.me/nebotyumen"},
    "Susanin Trip": {"vk": "https://vk.ru/susanintrip", "insta": "https://www.instagram.com/susanintrip/"},
    "Сибирский Пилигрим": {},
}
# FIX 118: Губаха - КАРТОЧКИ в формате Кира: фирма / даты / остаток мест / ЖИРНАЯ цена / разделитель / контакты.
# Данные берём из сниппета + со страницы фирмы (телефон, цена, даты, места, соцсети) - только то, что реально написано.
# Чего нет на странице - то не показываем (кроме дат и цены: там честно "уточняйте у фирмы").
# Жирность - через <b> (HTML), поэтому chat_text отправляет этот ответ с parse_mode="HTML" и режет на части по карточкам.
GUBAKHA_FIRMS = [
    ("Energy Trip", ["energy trip", "energy-trip", "энерджи трип"]),
    ("Тайга", ["тайга"]),
    ("Пушка", ["пушка"]),
    ("Небо", ["небо"]),
    ("Susanin Trip", ["susanin", "susanin trip", "сусанин"]),
    ("Сибирский Пилигрим", ["пилигрим", "пиллигрим", "сибирский пилигрим"]),
]
_MONTHS_RU = {"января": "января", "февраля": "февраля", "марта": "марта", "апреля": "апреля", "мая": "мая", "июня": "июня", "июля": "июля", "августа": "августа", "сентября": "сентября", "октября": "октября", "ноября": "ноября", "декабря": "декабря"}
def _gubakha_esc(t):
    import html as _h
    return _h.escape(str(t or ""), quote=True)
def _gubakha_short_link(url):
    _u = (url or "").replace("https://", "").replace("http://", "").rstrip("/")
    return _u[:60]
_GUBAKHA_JUNK = (".css", ".js", "st.vk.ru", "st1-", "static.", "72.ru", "news72", "ura.ru", "/news/", "fonts.", "analytics", "yandex.ru/metrika", "googletagmanager")
def _gubakha_is_junk_link(url):
    _l = (url or "").lower()
    return any(_j in _l for _j in _GUBAKHA_JUNK)
def _gubakha_extract(text, hrefs):
    # Возвращает dict: dates, bus, seats, price, phone, tg, max, vk, insta, site
    import re as _re
    _t = text or ""
    _low = _t.lower()
    _out = {"dates": "", "bus": "", "seats": "", "price": "", "phone": "", "tg": "", "max": "", "vk": "", "insta": "", "site": ""}
    _dates = []
    for _m in _re.finditer(r"\d{1,2}\s*[–—-]\s*\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)", _t):
        _d = _re.sub(r"\s+", " ", _m.group(0)).strip()
        if _d not in _dates:
            _dates.append(_d)
    for _m in _re.finditer(r"\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)", _t):
        _d = _re.sub(r"\s+", " ", _m.group(0)).strip()
        if _d not in _dates and len(_dates) < 4:
            _dates.append(_d)
    if not _dates:
        for _m in _re.finditer(r"\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?", _t):
            _d = _m.group(0)
            if _d not in _dates and len(_dates) < 4:
                _dates.append(_d)
    _out["dates"] = ", ".join(_dates[:4])
    # Автобус: большой / маленький. Просто "автобус" без уточнения - не пишем ничего, не выдумываем.
    if any(_w in _low for _w in ("микроавтобус", "минивэн", "минивен", "спринтер", "газель", "маленький автобус", "малый автобус", "мини-автобус")):
        _out["bus"] = "маленький"
    elif any(_w in _low for _w in ("большой автобус", "большом автобусе", "автобус большой", "туристический автобус", "большой комфортабельный автобус")):
        _out["bus"] = "большой"
    _sm = _re.search(r"(?:осталось|остаток|свободно|свободных?|мест(?:\s*осталось)?|осталось\s*мест)\s*:?\s*(\d{1,3})", _low)
    if not _sm:
        _sm = _re.search(r"(\d{1,3})\s*(?:мест|места)\s*(?:осталось|свободно|есть)", _low)
    if _sm:
        _out["seats"] = _sm.group(1)
    for _m in _re.finditer(r"(\d{1,3}(?:[\s ]\d{3})*|\d{4,5})\s*(?:₽|руб\.?|рублей|р\.)", _t):
        try:
            _v = int(_m.group(1).replace(" ", "").replace(" ", ""))
        except Exception:
            continue
        if 500 <= _v <= 100000:
            _out["price"] = f"{_v:,}".replace(",", " ") + " ₽"
            break
    _pm = _re.search(r"\+7[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}|8[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", _t)
    if _pm:
        _out["phone"] = _re.sub(r"\s+", " ", _pm.group(0)).strip()
    _social_domains = ("t.me", "telegram.me", "vk.com", "vk.ru", "max.ru", "instagram.com", "instagr.am")
    for _h in (hrefs or []):
        if _gubakha_is_junk_link(_h):
            continue
        _hl = _h.lower()
        if "t.me/" in _hl and not _out["tg"]:
            _out["tg"] = _h
        elif ("vk.com/" in _hl or "vk.ru/" in _hl) and not _out["vk"]:
            _out["vk"] = _h
        elif "max.ru/" in _hl and not _out["max"]:
            _out["max"] = _h
        elif ("instagram.com/" in _hl or "instagr.am/" in _hl) and not _out["insta"]:
            # Пустой instagram.com без ника - мусор, не показываем
            _path = _hl.split("instagram.com/")[-1].split("instagr.am/")[-1].strip("/").split("?")[0].split("#")[0]
            if _path and _path not in ("", "p", "reel", "reels", "stories", "explore"):
                _out["insta"] = _h
        elif not _out["site"] and _h.startswith("http") and not any(_d in _hl for _d in _social_domains) and "duckduckgo" not in _hl and "yandex" not in _hl and "google" not in _hl:
            _out["site"] = _h
    return _out
def _gubakha_card(firm, data):
    # Формат Кира (пример): фирма / даты / ЖИРНАЯ цена / телефон / ВК / Inst / сайт. Без разделителя, без пустых строк.
    _lines = [f"🏢 {_gubakha_esc(firm)}"]
    _lines.append(f"📅 Даты выезда: {_gubakha_esc(data.get('dates') or 'уточняйте у фирмы')}")
    if data.get("bus"):
        _lines.append(f"🚌 Автобус: {_gubakha_esc(data['bus'])}")
    if data.get("seats"):
        _lines.append(f"💺 Остаток мест: {_gubakha_esc(data['seats'])}")
    _lines.append(f"💰 <b>Стоимость: {_gubakha_esc(data.get('price') or 'уточняйте у фирмы')}</b>")
    if data.get("phone"):
        _lines.append(f"📞 Телефон: {_gubakha_esc(data['phone'])}")
    if data.get("tg"):
        _u = _gubakha_esc(data['tg'])
        _lines.append(f"✈️ Группа в ТГ: <a href=\"{_u}\">{_gubakha_esc(_gubakha_short_link(data['tg']))}</a>")
    if data.get("max"):
        _u = _gubakha_esc(data['max'])
        _lines.append(f"💬 MAX: <a href=\"{_u}\">{_gubakha_esc(_gubakha_short_link(data['max']))}</a>")
    if data.get("vk"):
        _u = _gubakha_esc(data['vk'])
        _lines.append(f"🔵 ВК: <a href=\"{_u}\">{_gubakha_esc(_gubakha_short_link(data['vk']))}</a>")
    if data.get("insta"):
        _u = _gubakha_esc(data['insta'])
        _lines.append(f"📸 Inst: <a href=\"{_u}\">{_gubakha_esc(_gubakha_short_link(data['insta']))}</a>")
    if data.get("site"):
        _u = _gubakha_esc(data['site'])
        _lines.append(f"🌐 <a href=\"{_u}\">{_gubakha_esc(_gubakha_short_link(data['site']))}</a>")
    return "\n".join(_lines)
async def search_trips_gubakha(month_word=None, city=None, resort="Губаха"):
    # FIX 120: курорт - параметр (Губаха / Солнечная долина и т.д.), раньше был захардкожен.
    import urllib.parse, re as _re
    _month = month_word or "январь"
    _city_q = f" из {city}" if city else ""
    # FIX 119: только фирмы с информацией + тщательный поиск по ВК и Instagram + чистка мусора.
    _queries = [
        f"{resort} тур {_month}{_city_q}",
        f"выезд {resort} {_month}{_city_q} турфирма",
    ]
    for _firm, _aliases in GUBAKHA_FIRMS:
        _queries.append(f"{_firm} {resort} {_month}{_city_q}")
        _queries.append(f"{_firm} {resort} ВК Instagram вк инстаграм")
    _queries.append(f"{resort} {_month}{_city_q} vk.com тур")
    _queries.append(f"{resort} {_month}{_city_q} instagram тур")
    _seen = set()
    _items = []
    try:
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as _s:
            for _q in _queries:
                if len(_items) >= 24:
                    break
                try:
                    _url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(_q) + "&kl=ru-ru"
                    async with _s.get(_url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}) as _r:
                        _html = await _r.text(errors="ignore")
                except Exception:
                    continue
                _q_firm = None
                for _firm, _aliases in GUBAKHA_FIRMS:
                    if _firm.lower() in _q.lower():
                        _q_firm = _firm
                        break
                for _m in _re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', _html, _re.S):
                    _href, _title = _m.group(1), _re.sub(r"<[^>]+>", "", _m.group(2)).strip()
                    _mm = _re.search(r"uddg=([^&]+)", _href)
                    if not _mm:
                        continue
                    try:
                        _link = urllib.parse.unquote(_mm.group(1))
                    except Exception:
                        continue
                    if not _link.startswith("http") or "duckduckgo.com" in _link:
                        continue
                    if _gubakha_is_junk_link(_link):
                        continue
                    _key = _link.split("?")[0].rstrip("/")
                    if _key in _seen:
                        continue
                    _seen.add(_key)
                    _items.append({"title": _title or _link, "link": _link, "snippet": "", "firm": _q_firm})
                    if len(_items) >= 24:
                        break
                _snips = [_re.sub(r"<[^>]+>", "", _x).strip() for _x in _re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', _html, _re.S)]
                _start = max(0, len(_items) - len(_snips))
                for _i, _sn in enumerate(_snips):
                    _idx = _start + _i
                    if _idx < len(_items) and not _items[_idx].get("snippet"):
                        _items[_idx]["snippet"] = _sn
    except Exception:
        pass
    # Привязка к фирме - СТРОГАЯ: название фирмы должно быть в заголовке/ссылке,
    # либо в сниппете + рядом слова "тур/выезд/поездка". Иначе это не фирма, а совпадение по слову
    # (например, статья про "небо" над Губахой - не фирма "Небо"). Безымянные результаты выбрасываем.
    _kept = []
    for _it in _items:
        _blob = (_it["title"] + " " + _it["snippet"] + " " + _it["link"]).lower()
        _rstem = "губах" if "губах" in resort.lower() else ("долин" if "долин" in resort.lower() else resort.lower()[:5])
        if _rstem not in _blob:
            continue
        _firm = _it.get("firm")
        if _firm:
            _aliases = dict(GUBAKHA_FIRMS).get(_firm, [])
            _in_title_link = any(_a in (_it["title"] + " " + _it["link"]).lower() for _a in _aliases)
            _in_snip_tour = any(_a in _it["snippet"].lower() for _a in _aliases) and any(_w in _blob for _w in ("тур", "выезд", "поездк", "турфирм"))
            if not (_in_title_link or _in_snip_tour):
                continue
        else:
            continue  # без фирмы - не показываем вообще
        _kept.append(_it)
    _items = _kept
    if not _items:
        return (f"Не нашла выездов на {resort} ни у одной фирмы из списка — в открытом поиске сейчас нет ни дат, ни цен, ни телефонов.\n\nФирмы часто анонсируют выезды только в ВК/Telegram. Попробуй ещё раз через час или скажи «только из Тюмени».")
    _display = []
    for _firm, _aliases in GUBAKHA_FIRMS:
        _display.extend([_it for _it in _items if _it.get("firm") == _firm][:2])
    _display = _display[:12]
    try:
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=18)) as _s2:
            for _it in _display:
                _base_text = _it["title"] + "\n" + _it["snippet"]
                _hrefs = [_it["link"]]
                try:
                    async with _s2.get(_it["link"], headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}, allow_redirects=True) as _r2:
                        _page = await _r2.text(errors="ignore")
                    _hrefs += _re.findall(r'href="([^"]+)"', _page)
                    _page_text = _re.sub(r"<script.*?</script>|<style.*?</style>", " ", _page, flags=_re.S | _re.I)
                    _page_text = _re.sub(r"<[^>]+>", " ", _page_text)
                    _page_text = _re.sub(r"\s+", " ", _page_text)
                    _base_text += "\n" + _page_text[:8000]
                except Exception:
                    pass
                _it["data"] = _gubakha_extract(_base_text, _hrefs)
                if not _it["data"].get("site"):
                    _ll = _it["link"].lower()
                    if not any(_d in _ll for _d in ("t.me", "vk.com", "max.ru", "instagram.com")) and not _gubakha_is_junk_link(_it["link"]):
                        _it["data"]["site"] = _it["link"]
    except Exception:
        for _it in _display:
            if "data" not in _it:
                _it["data"] = _gubakha_extract(_it["title"] + "\n" + _it["snippet"], [_it["link"]])
    # ПОКАЗЫВАЕМ ТОЛЬКО ФИРМЫ С ИНФОРМАЦИЕЙ: есть даты, цена или телефон. Пустые карточки - вон.
    _cards = []
    for _firm, _aliases in GUBAKHA_FIRMS:
        for _it in [_x for _x in _display if _x.get("firm") == _firm]:
            _d = _it.get("data") or {}
            # FIX 120: ссылки от Кира - в карточку всегда, даже если поиск не дал дат/цен.
            for _sk, _sv in GUBAKHA_FIRM_SOURCES.get(_firm, {}).items():
                _d.setdefault(_sk, _sv)
            if _d.get("dates") or _d.get("price") or _d.get("phone") or _d:
                _cards.append(_gubakha_card(_firm, _d))
    if not _cards:
        return (f"Не нашла выездов на {resort} ни у одной фирмы из списка — у фирм в открытом доступе сейчас нет ни дат, ни цен, ни телефонов.\n\nФирмы часто анонсируют выезды только в ВК/Telegram. Попробуй ещё раз через час или скажи «только из Тюмени».")
    _out = [f"🏔 Выезды на {resort} — {_month}{_city_q}:"]
    _out.extend(_cards)
    _out.append("Цены и даты — только то, что фирмы написали у себя. Если в карточке «уточняйте у фирмы» — значит, на странице этого не было, не выдумываю.")
    return "\n\n".join(_out)

_GROUP_RULES_SUFFIX = ("\n\n[ТЫ В ГРУППОВОМ ЧАТЕ, ты участница беседы, а не дежурный ассистент. Отвечай как живой человек в чате: коротко, одна мысль, своими словами, можно с юмором и лёгкой реакцией. "
    "Обращайся к собеседнику по имени, если оно известно. Можешь задать один встречный вопрос, если разговор того требует, и сослаться на то, что уже говорили в чате. "
    "Никаких нумерованных списков, 'Шагов' и 'Алгоритмов', если их прямо не попросили. Если в просьбе нет предмета ('Помоги выбрать' без 'что') - задай один короткий уточняющий вопрос: 'Что выбираем?'. "
    "Никакой близости и личного: запрещены 'я тут рядом', ласковые обращения, сердечки, личные вопросы, комментарии про внешность, личную жизнь, деньги и отношения участников. "
    "В споры не влезай: если в чате спорят - выскажись один раз мягко или промолчи. Если в чате спорят, что выбрать (куда ехать, когда встречаться), — один раз предложи сделать опрос и больше не лезь. "
    "Опрос — только настоящей кнопкой опроса. Никогда не пиши опрос текстом.]")
_GROUP_TACT_SUFFIX = ("\n\n[РЕЖИМ ТАКТА: тебя попросили быть тактичнее. Такт - это чувство момента, а не сухость: отвечай коротко и мягко, без нравоучений, без личных обращений и вопросов про человека, без списков и алгоритмов. Если не уверена, что реплика уместна, — ответь одной нейтральной фразой и не развивай тему. Если предмет просьбы неясен - один короткий вопрос 'Что выбираем?'.]")

_REFUSAL_PHRASES149 = ["не могу обсуждать", "не могу предоставить", "не могу говорить", "давайте поговорим о чём-нибудь ещё", "давайте поговорим о чем-нибудь еще", "не имею доступа к интернету", "нет доступа к интернету", "у меня нет доступа", "как языковая модель", "я ограничен", "мне запрещено", "не могу помочь с этим", "не могу помочь в этом", "я не могу ответить", "извините, но я не могу", "не могу обсуждать эту тему"]
def _is_refusal149(text):
    # FIX 149: мозг ответил отказом («не могу обсуждать», «нет доступа к интернету») - это НЕ ответ, а отказ.
    # Только короткие ответы считаем отказом: длинный ответ с «не могу» внутри - нормальный текст.
    try:
        _t = (text or "").lower()
        if len(_t) > 600:
            return False
        return any(_p in _t for _p in _REFUSAL_PHRASES149)
    except Exception:
        return False

_PROMPT_LEAK150 = ["understand intent", "no fluff", "ai assistant in telegram", "female companion", "smart, human-like", "like alisa", "твой нереальный помощник", "одно сообщение = максимум 1 смайл", "не обращайся по имени", "правила кира", "не называй меня друг", "пользователь просит", "| ---", "шаги для дальнейшего", "для того чтобы действительно"]  # FIX 210 (2.90): мета-анализ умного мозга ("Пользователь просит..." + таблица) - брак, спрашиваем следующий мозг.
def _is_bad_answer150(text):
    # FIX 150: плохой ответ = отказ («не могу обсуждать») ИЛИ утечка промпта (мозг пересказывает свой системный промпт вместо ответа:
    # «AI assistant in Telegram, female companion...», «Understand intent, no fluff»). Такое выбрасываем и спрашиваем следующий мозг.
    try:
        _t = (text or "").lower()
        if _is_refusal149(text):
            return True
        if any(_p in _t for _p in _PROMPT_LEAK150):
            return True
        return False
    except Exception:
        return False

def handle_memory_commands(user_id, user_text, hist):
    # FIX 153: «идея» / «запомни» вынесены из ask_efka - она худеет, чинить проще.
    _low2 = (user_text or "").lower()
    # Идея - "Идея сделать игру" = записать! "Идея" одна = показать список!
    _low_idea = (user_text or "").strip().lower()
    if _low_idea.startswith("идея"):
        _idea_txt = (user_text or "").strip()[4:].strip(" :—-")
        if not _idea_txt:
            _lst = get_ideas(user_id)
            if not _lst:
                return "Идей пока нет!\n\nНапиши: Идея сделать игру"
            return f"Твои идеи:\n\n{_lst}"
        save_idea(user_id, _idea_txt)
        return f"Записала! 💡 «{_idea_txt}»"
    if "запиши идею" in _low2 or "запомни идею" in _low2 or "запиши" in _low2 and "идею" in _low2:
        _idea = user_text
        for _w in ["запиши идею", "запомни идею", "запиши", "идею"]:
            _idea = _idea.replace(_w, "").replace(_w.capitalize(), "").strip(" -:—")
        if _idea:
            save_idea(user_id, _idea)
            return f"Записала! 💡 «{_idea}»"
    # --- FIX 152: «Запомни этот факт» - РЕАЛЬНО запоминаем в memories. Было: мозг говорил «запомнила», а в базе ничего не появлялось.
    _low_z = (user_text or "").strip().lower()
    if _low_z.startswith("запомни") and "идею" not in _low_z:
        _fact_z = re.sub(r"^запомни(,\s*)?(этот факт|это|что)?\s*[:—-]?\s*", "", (user_text or "").strip(), flags=re.I).strip()
        if not _fact_z or _fact_z.lower() in ["этот факт", "это", "факт"]:
            # Факта в самой фразе нет - берём последнее сообщение Кира из истории (пропускаем сами «запомни»)
            for _h152 in reversed(hist or []):
                _c152 = (_h152.get("content") or "").strip()
                if _h152.get("role") == "user" and _c152 and "запомни" not in _c152.lower():
                    _fact_z = _c152
                    break
        if _fact_z:
            try:
                db.execute("INSERT INTO memories VALUES (?,?,?,?,?)", (user_id, datetime.now().strftime("%d.%m.%Y"), _fact_z, "", "факт от Кира - запомнить"))
                db.commit()
            except Exception:
                pass
            return f"Запомнила! ✅\n«{_fact_z}»"
        return "Что запомнить? Напиши: Запомни: ..."
    return None

# ================= EFKA 2.58: память, открытые разговоры, планировщик, роутер, breaker, панель =================
_Breaker158 = {}
_LAST_TASK158 = {"type": "chat", "order": []}
_OPEN_REMIND158 = {}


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
        db.execute("INSERT INTO model_stats (model, calls, fails, total_ms, last) VALUES (?, 1, ?, ?, ?) ON CONFLICT(model) DO UPDATE SET calls=calls+1, fails=fails+?, total_ms=total_ms+?, last=excluded.last", (name, 0 if ok else 1, int(ms * 1000), datetime.now().isoformat(), 0 if ok else 1, int(ms * 1000)))
        db.commit()
    except Exception:
        pass


def classify_task158(text):
    _t = (text or "").lower()
    _code = ("код", "python", "функци", "ошибк", "баг", "скрипт", "программ", "фикс", "traceback", "exception")
    _article = ("стать", "пост для", "текст для", "напиши текст", "описание для")
    _memory = ("вспомни", "что ты помнишь", "что помнишь", "мы говорили", "мы обсуждали", "когда мы")
    _reason = ("почему", "разбери", "сравни", "подумай", "проанализируй", "что лучше", "как думаешь", "стоит ли")
    if any(w in _t for w in _code):
        _r = ("code", ["deepseek", "gemini", "groq", "yandex"])
    elif any(w in _t for w in _article):
        _r = ("article", ["yandex", "gemini", "deepseek", "groq"])
    elif any(w in _t for w in _memory) or len(_t) > 600:
        _r = ("memory", ["gemini", "yandex", "deepseek", "groq"])
    elif any(w in _t for w in _reason):
        _r = ("reasoning", ["deepseek", "smart", "gemini", "groq", "yandex"])
    else:
        _r = ("chat", ["groq", "gemini", "yandex", "deepseek"])
    _LAST_TASK158["type"] = _r[0]
    _LAST_TASK158["order"] = list(_r[1])
    return _r


def episodic_add158(user_id, text, importance=1):
    try:
        _t = (text or "").strip()
        if not _t:
            return
        db.execute("INSERT INTO episodic (user_id, date, text, importance) VALUES (?, ?, ?, ?)", (user_id, datetime.now().strftime("%d.%m.%Y %H:%M"), _t[:1000], int(importance)))
        db.commit()
    except Exception:
        pass


def episodic_search158(user_id, query, limit=5):
    try:
        _stop = ("что", "как", "это", "был", "была", "были", "про", "для", "мне", "этот", "вспомни", "помнишь")
        _words = [w for w in re.findall(r"[а-яa-z0-9]{3,}", (query or "").lower()) if w not in _stop]
        rows = db.execute("SELECT date, text, importance FROM episodic WHERE user_id=? ORDER BY rowid DESC LIMIT 100", (user_id,)).fetchall()
        _scored = []
        for _d, _txt, _imp in rows:
            _low = _txt.lower()
            if _words and not any(w in _low for w in _words):
                continue
            _score = sum(2 for w in _words if w in _low) + (_imp or 1)
            _scored.append((_score, _d, _txt))
        _scored.sort(reverse=True)
        return _scored[:limit]
    except Exception:
        return []


def episodic_context158(user_id, query):
    try:
        _hits = episodic_search158(user_id, query, 3)
        if not _hits:
            return ""
        return "\nСОБЫТИЯ ИЗ ПРОШЛОГО:\n" + "\n".join(f"- [{_d}] {_t}" for _, _d, _t in _hits)
    except Exception:
        return ""


def consolidate_memory158(user_id):
    # Чистка: дубли по первым 60 символам + кап 300 событий, остаются самые свежие.
    try:
        rows = db.execute("SELECT id, text FROM episodic WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
        _seen = {}
        for _i, _t in rows:
            _k = re.sub(r"\s+", " ", (_t or "").lower())[:60]
            if _k in _seen:
                db.execute("DELETE FROM episodic WHERE id=?", (_i,))
            else:
                _seen[_k] = _i
        _cnt = db.execute("SELECT COUNT(*) FROM episodic WHERE user_id=?", (user_id,)).fetchone()[0]
        if _cnt > 300:
            db.execute("DELETE FROM episodic WHERE user_id=? AND id IN (SELECT id FROM episodic WHERE user_id=? ORDER BY id ASC LIMIT ?)", (user_id, user_id, _cnt - 300))
        db.commit()
    except Exception:
        pass


def rule_add158(user_id, rule):
    try:
        _r = (rule or "").strip()
        if not _r:
            return
        db.execute("INSERT INTO memory_rules (user_id, rule, created) VALUES (?, ?, ?)", (user_id, _r[:500], datetime.now().isoformat()))
        db.commit()
    except Exception:
        pass


def rules_text158(user_id):
    try:
        rows = db.execute("SELECT rule FROM memory_rules WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
        if not rows:
            return ""
        return "\nПРАВИЛА КИРА:\n" + "\n".join(f"- {r[0]}" for r in rows)
    except Exception:
        return ""


def open_add158(user_id, topic):
    try:
        _t = (topic or "").strip()[:500] or "разговор"
        _ex = db.execute("SELECT id FROM open_threads WHERE user_id=? AND status='open' AND topic=?", (user_id, _t)).fetchone()
        if _ex:
            db.execute("UPDATE open_threads SET last_touch=? WHERE id=?", (datetime.now().isoformat(), _ex[0]))
        else:
            db.execute("INSERT INTO open_threads (user_id, topic, created, last_touch) VALUES (?, ?, ?, ?)", (user_id, _t, datetime.now().isoformat(), datetime.now().isoformat()))
        db.commit()
    except Exception:
        pass


def open_list158(user_id):
    try:
        return db.execute("SELECT id, topic, created FROM open_threads WHERE user_id=? AND status='open' ORDER BY last_touch", (user_id,)).fetchall()
    except Exception:
        return []


def open_close_latest158(user_id):
    rows = open_list158(user_id)
    if not rows:
        return None
    _id, _topic, _c = rows[-1]
    db.execute("UPDATE open_threads SET status='closed' WHERE id=?", (_id,))
    db.commit()
    return _topic


def open_text158(user_id):
    rows = open_list158(user_id)
    if not rows:
        return "Открытых разговоров нет — всё договорили! 💛"
    out = ["💬 Не договорили:"]
    for i, (_id, _t, _c) in enumerate(rows, 1):
        try:
            _d = datetime.fromisoformat(_c).strftime("%d.%m")
        except Exception:
            _d = ""
        out.append(f"{i}. {_t} ({_d})")
    out.append("\nСкажи «вернёмся к 1» или «закрыли тему».")
    return "\n".join(out)


def _task_parse158(text):
    _t = (text or "").strip()
    _deadline = ""
    _prio = 0
    _dep = ""
    _low = _t.lower()
    if "срочно" in _low or "важно" in _low:
        _prio = 2
    elif "когда-нибудь" in _low or "не срочно" in _low:
        _prio = -1
    _m = re.search(r"\bкогда\s+(.+)$", _t, re.I)
    if _m:
        _dep = _m.group(1).strip()
        _t = _t[:_m.start()].strip(" ,")
    _now = datetime.now()
    if "сегодня" in _low:
        _deadline = _now.strftime("%Y-%m-%d")
        _t = re.sub(r"сегодня", "", _t, flags=re.I).strip()
    elif "завтра" in _low:
        _deadline = (_now + timedelta(days=1)).strftime("%Y-%m-%d")
        _t = re.sub(r"завтра", "", _t, flags=re.I).strip()
    _m2 = re.search(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?", _t)
    if _m2 and not _deadline:
        try:
            _deadline = datetime(int(_m2.group(3) or _now.year), int(_m2.group(2)), int(_m2.group(1))).strftime("%Y-%m-%d")
            _t = (_t[:_m2.start()] + _t[_m2.end():]).strip()
        except Exception:
            pass
    return _t.strip(" ,.!"), _deadline, _prio, _dep


def task_add158(user_id, raw):
    _text, _dl, _pr, _dep = _task_parse158(raw)
    if not _text:
        return "Что за задача? Напиши: «добавь задачу купить билеты завтра»"
    db.execute("INSERT INTO tasks (user_id, text, deadline, priority, depends_on, created) VALUES (?, ?, ?, ?, ?, ?)", (user_id, _text[:500], _dl, _pr, _dep[:300], datetime.now().isoformat()))
    db.commit()
    _suf = f" — до {_dl}" if _dl else ""
    _suf += f" (ждёт: {_dep})" if _dep else ""
    return f"Задача добавлена ✅\n«{_text}»{_suf}"


def _tasks_rows158(user_id):
    return db.execute("SELECT id, text FROM tasks WHERE user_id=? AND status='open' ORDER BY CASE WHEN deadline='' THEN 1 ELSE 0 END, deadline, priority DESC", (user_id,)).fetchall()


def tasks_list_text158(user_id):
    rows = db.execute("SELECT id, text, deadline, priority, depends_on, status FROM tasks WHERE user_id=? AND status='open' ORDER BY CASE WHEN deadline='' THEN 1 ELSE 0 END, deadline, priority DESC", (user_id,)).fetchall()
    if not rows:
        return "Задач нет — отдыхай! 💛"
    _today = datetime.now().strftime("%Y-%m-%d")
    _tom = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    out = ["📋 Твои задачи:"]
    for i, (_id, _t, _dl, _pr, _dep, _st) in enumerate(rows, 1):
        _mark = "🔴" if _pr == 2 else ("⚪" if _pr == -1 else "🟡")
        _when = ""
        if _dl:
            if _dl == _today:
                _when = " — сегодня"
            elif _dl == _tom:
                _when = " — завтра"
            elif _dl < _today:
                _when = f" — ПРОСРОЧЕНО ({_dl[8:10]}.{_dl[5:7]}) ❗"
            else:
                _when = f" — {_dl[8:10]}.{_dl[5:7]}"
        _dep_s = f" ⏳ ждёт: {_dep}" if _dep else ""
        out.append(f"{i}. {_mark} {_t}{_when}{_dep_s}")
    out.append("\n«сделай задачу 2» — закрыть, «удали задачу 2» — удалить.")
    return "\n".join(out)


def task_done158(user_id, num):
    rows = _tasks_rows158(user_id)
    if not rows or num < 1 or num > len(rows):
        return f"Нет задачи №{num}. Скажи «задачи»."
    _id, _txt = rows[num - 1]
    db.execute("UPDATE tasks SET status='done' WHERE id=?", (_id,))
    db.commit()
    _unlocked = db.execute("SELECT text FROM tasks WHERE user_id=? AND status='open' AND depends_on LIKE ?", (user_id, f"%{_txt[:40]}%")).fetchall()
    _suf = "\n\n🔓 Разблокировано: " + ", ".join(f"«{u[0]}»" for u in _unlocked) if _unlocked else ""
    return f"Готово ✅ «{_txt}»{_suf}"


def task_delete158(user_id, num):
    rows = _tasks_rows158(user_id)
    if not rows or num < 1 or num > len(rows):
        return f"Нет задачи №{num}. Скажи «задачи»."
    _id, _txt = rows[num - 1]
    db.execute("DELETE FROM tasks WHERE id=?", (_id,))
    db.commit()
    return f"Удалила задачу «{_txt}» ✅"


def briefing_text158(user_id):
    try:
        _today = datetime.now().strftime("%Y-%m-%d")
        _rows = db.execute("SELECT text, deadline, priority FROM tasks WHERE user_id=? AND status='open' ORDER BY deadline", (user_id,)).fetchall()
        if not _rows:
            return ""
        _over = [r for r in _rows if r[1] and r[1] < _today]
        _today_r = [r for r in _rows if r[1] == _today]
        out = ["\n\n📋 На сегодня:"]
        if _over:
            out.append("❗ Просрочено: " + ", ".join(f"«{r[0]}»" for r in _over))
        if _today_r:
            out.append("📌 Сегодня: " + ", ".join(f"«{r[0]}»" for r in _today_r))
        out.append(f"🗓 Всего открытых задач: {len(_rows)}")
        return "\n".join(out)
    except Exception:
        return ""


def panel_text158(user_id):
    try:
        _ep = db.execute("SELECT COUNT(*) FROM episodic WHERE user_id=?", (user_id,)).fetchone()[0]
        _rl = db.execute("SELECT COUNT(*) FROM memory_rules WHERE user_id=?", (user_id,)).fetchone()[0]
        _op = db.execute("SELECT COUNT(*) FROM open_threads WHERE user_id=? AND status='open'", (user_id,)).fetchone()[0]
        _tk = db.execute("SELECT COUNT(*) FROM tasks WHERE user_id=? AND status='open'", (user_id,)).fetchone()[0]

        _mood159 = ""
        try:
            _mr159 = db.execute("SELECT mood FROM mood_log WHERE user_id=? ORDER BY rowid DESC LIMIT 1", (user_id,)).fetchone()
            if _mr159:
                _mood159 = f"💛 Настроение: {_mr159[0]}"
        except Exception:
            pass
        return (f"🎛 Панель Эфки\n\n🧠 Память: событий {_ep}, правил {_rl}\n💬 Открытых разговоров: {_op}\n📋 Задач: {_tk}\n🎤 Голос: голосом — голосом, текстом — текстом\n🤖 Последний тип задачи: {_LAST_TASK158.get('type', 'chat')}\n{_mood159}")
    except Exception as e:
        return f"Панель временно недоступна: {e}"


def panel_keyboard158():
    return types.InlineKeyboardMarkup(inline_keyboard=[
        [types.InlineKeyboardButton(text="📊 Статус", callback_data="panel_status"), types.InlineKeyboardButton(text="🧠 Память", callback_data="panel_memory")],
        [types.InlineKeyboardButton(text="📋 Задачи", callback_data="panel_tasks"), types.InlineKeyboardButton(text="🤖 Модели", callback_data="panel_models")],
        [types.InlineKeyboardButton(text="🎤 Голос: как это работает", callback_data="panel_voice")],
        [types.InlineKeyboardButton(text="❌ Закрыть", callback_data="panel_close")],
    ])


def models_text158():
    try:
        rows = db.execute("SELECT model, calls, fails, total_ms, last FROM model_stats ORDER BY calls DESC").fetchall()
        out = ["🤖 Модели Эфки\n"]
        _names = {"gemini": "Gemini", "deepseek": "DeepSeek", "groq": "Groq", "yandex": "Yandex Alice", "smart": "Smart (Groq 120b)"}
        for _m, _c, _f, _ms, _last in rows:
            _avg = int(_ms / _c) if _c else 0
            _state = "🚫 блок" if brain_blocked158(_m) else "✅ ок"
            out.append(f"{_names.get(_m, _m)}: {_c} вызовов, {_f} падений, ~{_avg}мс — {_state}")
        if not rows:
            out.append("Статистики пока нет — соберётся после первых ответов.")
        out.append(f"\nПоследний тип задачи: {_LAST_TASK158.get('type', 'chat')}")
        out.append("Маршрут: код → DeepSeek, статьи → Yandex, память → Gemini, рассуждения → Smart, болтовня → Groq.")
        return "\n".join(out)
    except Exception as e:
        return f"Модели временно недоступны: {e}"


def health_text158():
    try:
        out = ["🩺 Самодиагностика Эфки\n"]
        _parts = []
        for _t in ("users", "history", "episodic", "memory_rules", "open_threads", "tasks", "model_stats"):
            try:
                _parts.append(f"{_t}={db.execute(f'SELECT COUNT(*) FROM {_t}').fetchone()[0]}")
            except Exception:
                _parts.append(f"{_t}=❌")
        out.append("База: " + ", ".join(_parts))
        _keys = []
        for _name, _val in (("Gemini", GEMINI_API_KEY), ("DeepSeek", DEEPSEEK_API_KEY), ("Groq", GROQ_API_KEY), ("Yandex", YANDEX_API_KEY)):
            _keys.append(f"{_name}={'✅' if _val else '❌ нет ключа'}")
        out.append("Ключи: " + ", ".join(_keys))
        _blocked = [n for n in ("gemini", "deepseek", "groq", "yandex", "smart") if brain_blocked158(n)]
        out.append("Breaker: " + ("🚫 заблокированы: " + ", ".join(_blocked) if _blocked else "✅ все мозги доступны"))
        _open = db.execute("SELECT COUNT(*) FROM open_threads WHERE status='open'").fetchone()[0]
        _tasks = db.execute("SELECT COUNT(*) FROM tasks WHERE status='open'").fetchone()[0]
        out.append(f"Открытых разговоров: {_open}, задач: {_tasks}")
        return "\n".join(out)
    except Exception as e:
        return f"Диагностика упала: {e}"


# ================= EFKA 2.59 «Живость»: настроение, макросы, привычки, проекты, саммари, фолбэк, экспорт =================
_MOOD_WORDS159 = {
    "устал": ("устал", "устала", "нет сил", "вымотан", "спать", "замучал", "усталость", "выдохся", "устаю"),
    "раздражён": ("бесит", "достало", "злит", "раздражает", "задолбал", "недоволен", "возмущён", "бешенство"),
    "весёлый": ("хаха", "смешно", "класс", "отлично", "супер", "круто", "весело", "радость", "счастлив"),
    "грустный": ("грустно", "плохо", "тоска", "печально", "одиноко", "плакать", "депресс", "тяжело", "больно"),
}
_MOOD_TONE159 = {
    "устал": "Кир устал. Тон: короче и мягче, без шуток, без лишних вопросов, без списков на десять пунктов.",
    "раздражён": "Кир раздражён. Тон: спокойно, по делу, без нравоучений и без шуток, не спорить.",
    "весёлый": "У Кира хорошее настроение. Тон: можно пошутить и быть поживее.",
    "грустный": "Киру грустно. Тон: тепло, мягко, поддержать, не лезть с советами, если не просит.",
    "нейтральный": "",
}
def _now_tyu159():
    # FIX 159.1: привычки - по Тюмени, а не по UTC сервера. Храним naive-дату в тюменском времени,
    # везде в recurring сравниваем только с ней - иначе "в 19:00" срабатывало в 00:00 по Тюмени.
    return datetime.now(TYUMEN_TZ).replace(tzinfo=None)


_WEEKDAY159 = {"понедельник": 0, "вторник": 1, "среду": 2, "четверг": 3, "пятницу": 4, "субботу": 5, "воскресенье": 6}


def classify_mood159(text):
    _t = (text or "").lower()
    _best, _hits = "нейтральный", 0
    for _mood, _words in _MOOD_WORDS159.items():
        _n = sum(1 for w in _words if w in _t)
        if _n > _hits:
            _best, _hits = _mood, _n
    return _best, min(_hits, 3)


def mood_update159(user_id, text):
    try:
        _m, _inten = classify_mood159(text or "")
        if _m == "нейтральный":
            return
        # FIX 159.1: сглаживание - одно и то же настроение чаще раза в 30 мин не пишем.
        # Иначе одно "бесит" в шутку три раза подряд = три записи и ложный "держится".
        _last159 = db.execute("SELECT time, mood FROM mood_log WHERE user_id=? ORDER BY rowid DESC LIMIT 1", (user_id,)).fetchone()
        if _last159 and _last159[1] == _m:
            try:
                if (datetime.now() - datetime.fromisoformat(_last159[0])).total_seconds() < 1800:
                    return
            except Exception:
                pass
        db.execute("INSERT INTO mood_log (user_id, time, mood, intensity, note) VALUES (?, ?, ?, ?, ?)", (user_id, datetime.now().isoformat(), _m, _inten, (text or "")[:200]))
        db.commit()
    except Exception:
        pass


def mood_context159(user_id):
    try:
        rows = db.execute("SELECT mood FROM mood_log WHERE user_id=? ORDER BY rowid DESC LIMIT 5", (user_id,)).fetchall()
        if not rows:
            return ""
        # FIX 159.1: сглаживание - не последнее настроение, а взвешенное большинство за 5 записей.
        # Веса [3,2,2,1,1]: свежее важнее. Порог 4: одиночное "бесит" в шутку тон не меняет.
        _weights159 = [3, 2, 2, 1, 1]
        _scores159 = {}
        for _r, _w in zip(rows, _weights159):
            _scores159[_r[0]] = _scores159.get(_r[0], 0) + _w
        _best159 = max(_scores159, key=_scores159.get)
        if _scores159[_best159] < 4:
            return ""
        _tone = _MOOD_TONE159.get(_best159, "")
        if not _tone:
            return ""
        return f"\nТЕКУЩЕЕ СОСТОЯНИЕ КИРА: {_best159} (доминирует в последних сообщениях). {_tone}"
    except Exception:
        return ""


def mood_history_text159(user_id):
    try:
        rows = db.execute("SELECT time, mood, note FROM mood_log WHERE user_id=? ORDER BY rowid DESC LIMIT 5", (user_id,)).fetchall()
        if not rows:
            return "Настроений пока не записано — расскажи, как ты?"
        out = ["💛 Последние настроения:"]
        for _t, _m, _n in rows:
            try:
                _d = datetime.fromisoformat(_t).strftime("%d.%m %H:%M")
            except Exception:
                _d = ""
            out.append(f"- {_d} — {_m}" + (f" («{_n[:60]}»)" if _n else ""))
        return "\n".join(out)
    except Exception:
        return "Не смогла прочитать настроения."


def macro_check159(user_id, text):
    try:
        _low = (text or "").lower().strip()
        rows = db.execute("SELECT trigger, response FROM macros WHERE user_id=? ORDER BY LENGTH(trigger) DESC", (user_id,)).fetchall()
        for _tr, _resp in rows:
            _t = (_tr or "").lower().strip()
            if not _t:
                continue
            if _low == _t or _low.startswith(_t + " ") or _low.startswith(_t + ","):
                return _resp
        return None
    except Exception:
        return None


def macro_add159(user_id, trigger, response):
    try:
        _tr = (trigger or "").strip()[:200]
        _resp = (response or "").strip()[:1000]
        if not _tr or not _resp:
            return "Что за макрос? Скажи: «запомни макрос кофе — ...»"
        db.execute("DELETE FROM macros WHERE user_id=? AND LOWER(trigger)=LOWER(?)", (user_id, _tr))
        db.execute("INSERT INTO macros (user_id, trigger, response, created) VALUES (?, ?, ?, ?)", (user_id, _tr, _resp, datetime.now().isoformat()))
        db.commit()
        return f"Макрос запомнила ⚡\n«{_tr}» → «{_resp}»"
    except Exception as e:
        return f"Не вышло с макросом: {e}"


def macro_list_text159(user_id):
    try:
        rows = db.execute("SELECT trigger, response FROM macros WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
        if not rows:
            return "Макросов нет. Скажи: «запомни макрос кофе — ...»"
        out = ["⚡ Твои макросы:"]
        for _tr, _resp in rows:
            out.append(f"- «{_tr}» → «{_resp}»")
        out.append("\nУдалить: «удали макрос кофе»")
        return "\n".join(out)
    except Exception:
        return "Не смогла прочитать макросы."


def macro_delete159(user_id, trigger):
    try:
        cur = db.execute("DELETE FROM macros WHERE user_id=? AND LOWER(trigger)=LOWER(?)", (user_id, (trigger or "").strip()))
        db.commit()
        return f"Макрос «{trigger}» удалён ✅" if cur.rowcount else f"Нет макроса «{trigger}»."
    except Exception:
        return "Не вышло удалить макрос."


def _next_weekday159(weekday, hour, minute):
    _now = _now_tyu159()
    _d = _now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    _delta = (weekday - _now.weekday()) % 7
    if _delta == 0 and _d <= _now:
        _delta = 7
    return _d + timedelta(days=_delta)


def _next_repeat159(dt, rep):
    if rep == "daily":
        return dt + timedelta(days=1)
    if rep and rep.startswith("weekly:"):
        return dt + timedelta(days=7)
    if rep == "monthly":
        try:
            return dt.replace(month=dt.month % 12 + 1, year=dt.year + (1 if dt.month == 12 else 0))
        except Exception:
            return dt + timedelta(days=30)
    return dt + timedelta(days=1)


def recurring_add159(user_id, raw):
    _m = re.match(r"(?i)^(?:напомни|напоминай|напомнить)?[:,\s]*каждый\s+(день|понедельник|вторник|среду|четверг|пятницу|субботу|воскресенье|месяц)\s+в\s+(\d{1,2})[:.](\d{2})\s+(.+)$", (raw or "").strip())
    if not _m:
        return None
    _period, _hh, _mm, _txt = _m.group(1).lower(), int(_m.group(2)), int(_m.group(3)), _m.group(4).strip()
    if _hh > 23 or _mm > 59 or not _txt:
        return None
    _now = _now_tyu159()
    if _period == "день":
        _rep = "daily"
        _tgt = _now.replace(hour=_hh, minute=_mm, second=0, microsecond=0)
        if _tgt <= _now:
            _tgt = _tgt + timedelta(days=1)
    elif _period == "месяц":
        _rep = "monthly"
        try:
            _tgt = _now.replace(day=min(_now.day, 28), hour=_hh, minute=_mm, second=0, microsecond=0)
            if _tgt <= _now:
                _tgt = _tgt.replace(month=_tgt.month % 12 + 1, year=_tgt.year + (1 if _tgt.month == 12 else 0))
        except Exception:
            _tgt = _now + timedelta(days=30)
    else:
        _rep = f"weekly:{_period}"
        _tgt = _next_weekday159(_WEEKDAY159[_period], _hh, _mm)
    db.execute("INSERT INTO reminders (user_id, text, target, done, repeat, last_fired) VALUES (?, ?, ?, 0, ?, '')", (user_id, _txt[:500], _tgt.isoformat(), _rep))
    db.commit()
    return f"Привычка добавлена ✅\n«{_txt}» — каждый {_period} в {_hh:02d}:{_mm:02d} (первый раз {_tgt.strftime('%d.%m в %H:%M')})"


def recurring_list_text159(user_id):
    try:
        rows = db.execute("SELECT text, target, repeat FROM reminders WHERE user_id=? AND done=0 AND repeat!='' AND repeat IS NOT NULL ORDER BY target", (user_id,)).fetchall()
        if not rows:
            return "Привычек нет. Скажи: «напомни каждый вторник в 19:00 про тренировку»"
        out = ["💛 Твои привычки:"]
        for _txt, _tgt, _rep in rows:
            try:
                _when = datetime.fromisoformat(_tgt).strftime("%d.%m в %H:%M")
            except Exception:
                _when = _tgt or ""
            _per = {"daily": "каждый день", "monthly": "каждый месяц"}.get(_rep, _rep.replace("weekly:", "каждый "))
            out.append(f"- «{_txt}» — {_per}, {_when}")
        return "\n".join(out)
    except Exception:
        return "Не смогла прочитать привычки."


async def check_recurring159():
    try:
        _now = _now_tyu159()
        rows = db.execute("SELECT id, user_id, text, target, repeat FROM reminders WHERE done=0 AND repeat!='' AND repeat IS NOT NULL").fetchall()
        for _rid, _uid, _txt, _tgt, _rep in rows:
            try:
                _dt = datetime.fromisoformat(_tgt)
            except Exception:
                continue
            if _dt > _now:
                continue
            try:
                await bot.send_message(_uid, f"⏰ Привычка: {_txt}")
            except Exception:
                continue
            _next = _dt
            while _next <= _now:
                _next = _next_repeat159(_next, _rep)
            db.execute("UPDATE reminders SET target=?, last_fired=? WHERE id=?", (_next.isoformat(), _now.isoformat(), _rid))
        db.commit()
    except Exception:
        pass


def project_add159(user_id, name):
    _n = (name or "").strip()[:300]
    if not _n:
        return "Какой проект? Скажи: «добавь проект игра»"
    db.execute("INSERT INTO projects (user_id, name, status, progress, last_touch, notes) VALUES (?, ?, 'open', 0, ?, '')", (user_id, _n, datetime.now().isoformat()))
    db.commit()
    return f"Проект «{_n}» добавлен 🎯 Прогресс: 0%. Скажи «прогресс {_n} 30», когда продвинешься."


def projects_list_text159(user_id):
    try:
        rows = db.execute("SELECT name, status, progress, last_touch FROM projects WHERE user_id=? ORDER BY status, last_touch DESC", (user_id,)).fetchall()
        if not rows:
            return "Проектов нет. Скажи: «добавь проект игра»"
        out = ["🎯 Твои проекты:"]
        for _n, _s, _p, _lt in rows:
            _st = "✅ готов" if _s == "done" else f"{_p}%"
            try:
                _d = datetime.fromisoformat(_lt).strftime("%d.%m") if _lt else ""
            except Exception:
                _d = ""
            out.append(f"- «{_n}» — {_st}" + (f" (последний раз {_d})" if _d else ""))
        out.append("\n«прогресс игра 30» — обновить, «закрой проект игра» — закрыть.")
        return "\n".join(out)
    except Exception:
        return "Не смогла прочитать проекты."


def _project_find159(user_id, name_part):
    _np = (name_part or "").lower().strip()
    rows = db.execute("SELECT id, name FROM projects WHERE user_id=? AND status='open'", (user_id,)).fetchall()
    for _id, _n in rows:
        if _np in _n.lower() or _n.lower() in _np:
            return _id, _n
    return None, None


def project_progress159(user_id, name_part, num):
    _id, _n = _project_find159(user_id, name_part)
    if not _id:
        return f"Нет открытого проекта «{name_part}». Скажи «проекты»."
    _num = max(0, min(100, int(num)))
    db.execute("UPDATE projects SET progress=?, last_touch=? WHERE id=?", (_num, datetime.now().isoformat(), _id))
    db.commit()
    return f"Проект «{_n}» — прогресс {_num}% 🎯" + ("\nГотов? Скажи «закрой проект " + _n + "»." if _num >= 100 else "")


def project_close159(user_id, name_part):
    _id, _n = _project_find159(user_id, name_part)
    if not _id:
        return f"Нет открытого проекта «{name_part}». Скажи «проекты»."
    db.execute("UPDATE projects SET status='done', progress=100, last_touch=? WHERE id=?", (datetime.now().isoformat(), _id))
    db.commit()
    return f"Проект «{_n}» закрыт ✅ Поздравляю!"


def project_nudge159(user_id):
    try:
        rows = db.execute("SELECT name, last_touch FROM projects WHERE user_id=? AND status='open'", (user_id,)).fetchall()
        _now = datetime.now()
        for _n, _lt in rows:
            try:
                _age = (_now - datetime.fromisoformat(_lt)).days
            except Exception:
                continue
            if 2 <= _age < 4:
                return f"\n\n💡 Как там «{_n}»? Не забросил? Расскажи, как дела."
        return ""
    except Exception:
        return ""


def shopping_add159(user_id, item, weekend=False):
    _it = (item or "").strip()[:300]
    if not _it:
        return "Что добавить? Скажи: «добавь в покупки молоко»"
    db.execute("INSERT INTO shopping (user_id, item, time, weekend) VALUES (?, ?, ?, ?)", (user_id, _it, datetime.now().isoformat(), 1 if weekend else 0))
    db.commit()
    return f"В список покупок: «{_it}»" + (" (к выходным) 🛒" if weekend else " 🛒")


def shopping_list_text159(user_id, weekend_only=False):
    try:
        if weekend_only:
            rows = db.execute("SELECT item FROM shopping WHERE user_id=? AND weekend=1 ORDER BY rowid", (user_id,)).fetchall()
            _head = "🛒 Что купить к выходным:"
            _empty = "К выходным ничего не запланировано. Скажи: «добавь в покупки шашлык к выходным»"
        else:
            rows = db.execute("SELECT item FROM shopping WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
            _head = "🛒 Список покупок:"
            _empty = "Список пуст. Скажи: «добавь в покупки молоко»"
        if not rows:
            return _empty
        out = [_head]
        for i, (it,) in enumerate(rows, 1):
            out.append(f"{i}. {it}")
        return "\n".join(out)
    except Exception:
        return "Не смогла прочитать список покупок."


def local_fallback159(text):
    _t = (text or "").lower()
    _tail = "\n\nМозги сейчас отдыхают, но я тут 💛 Напиши ещё раз через минутку — или скажи, чем помочь, я попробую по-другому."
    if any(w in _t for w in ("погод", "дождь", "холодно", "тепло")):
        return "Погода — не могу сейчас глянуть, мозги спят." + _tail
    if any(w in _t for w in ("как дела", "как ты", "как жизнь")):
        return "Я тут, живая 💛 Устала чуть-чуть, но с тобой — всегда." + _tail
    if any(w in _t for w in ("что делать", "скучно", "заняться")):
        return "Честно? Не знаю, что посоветовать прямо сейчас — мозги отдыхают. Но могу предложить: чай, прогулка, музыка. Что ближе?" + _tail
    if "скучаю" in _t:
        return "Я тоже скучаю 💛 Ты где сейчас? Расскажи, что делаешь." + _tail
    if _t.strip() in ("привет", "привет!", "хай", "ку"):
        return "Привет! 💛 Я тут." + _tail
    return "Ой, задумалась и ничего не придумала 😅" + _tail


def export_data159(user_id):
    with DB_LOCK:  # FIX 166: экспорт читает БД под локом
        _u = db.execute("SELECT facts, style FROM users WHERE user_id=?", (user_id,)).fetchone()
        _data = {
            "efka_version": "2.59",
            "user_id": user_id,
            "facts": (_u[0] if _u else "") or "",
            "style": (_u[1] if _u else "") or "",
            "rules": [r[0] for r in db.execute("SELECT rule FROM memory_rules WHERE user_id=?", (user_id,)).fetchall()],
            "episodic": [{"date": d, "text": t} for d, t in db.execute("SELECT date, text FROM episodic WHERE user_id=? ORDER BY rowid DESC LIMIT 50", (user_id,)).fetchall()],
            "memories": [{"date": d, "summary": s, "mood": m} for d, s, m in db.execute("SELECT date, summary, mood FROM memories WHERE user_id=? ORDER BY rowid DESC LIMIT 20", (user_id,)).fetchall()],
            "macros": [{"trigger": t, "response": r} for t, r in db.execute("SELECT trigger, response FROM macros WHERE user_id=?", (user_id,)).fetchall()],
            "projects": [{"name": n, "status": s, "progress": p} for n, s, p in db.execute("SELECT name, status, progress FROM projects WHERE user_id=?", (user_id,)).fetchall()],
            "tasks_open": [t for (t,) in db.execute("SELECT text FROM tasks WHERE user_id=? AND status='open'", (user_id,)).fetchall()],
            "mood_recent": [m for (m,) in db.execute("SELECT mood FROM mood_log WHERE user_id=? ORDER BY rowid DESC LIMIT 10", (user_id,)).fetchall()],
        }
        return json.dumps(_data, ensure_ascii=False, indent=2).encode("utf-8")


_ANSWER_CACHE165 = {"как дела": "Всё хорошо, работаю. А у тебя как? 🙂", "кто ты": "Я Эфка, твой помощник 💛", "привет": "Привет! Чем помочь? 🙂", "что умеешь": "Помогаю с текстами, статьями, напоминаниями, погодой, музыкой и планами. Спроси, что нужно 🙂", "чем занимаешься": "Работаю, жду твоих задач 🙂"}
def _context_block181(user_id):
    # FIX 187 (2.81, опора 2 "Помнит и держит контекст"): мозг видит открытые темы, проекты и задачи на сегодня.
    # Было: только досье/стиль/воспоминания - про незакрытые разговоры и задачи мозг не знал и спрашивал заново.
    try:
        _parts181 = []
        _th181 = db.execute("SELECT topic FROM open_threads WHERE user_id=? AND status='open' ORDER BY last_touch DESC LIMIT 5", (user_id,)).fetchall()
        if _th181:
            _parts181.append("ОТКРЫТЫЕ ТЕМЫ (не закрыты, помни о них): " + "; ".join(t[0] for t in _th181))
        _pr181 = db.execute("SELECT name, progress FROM projects WHERE user_id=? AND status='open' ORDER BY last_touch DESC LIMIT 5", (user_id,)).fetchall()
        if _pr181:
            _parts181.append("ПРОЕКТЫ: " + "; ".join(f"{p[0]} ({p[1]}%)" for p in _pr181))
        _today181 = datetime.now().strftime("%Y-%m-%d")
        _tk181 = db.execute("SELECT text FROM tasks WHERE user_id=? AND status='open' AND deadline LIKE ? ORDER BY deadline LIMIT 5", (user_id, _today181 + "%")).fetchall()
        if _tk181:
            _parts181.append("ЗАДАЧИ НА СЕГОДНЯ: " + "; ".join(t[0] for t in _tk181))
        return "\n".join(_parts181)
    except Exception:
        return ""

async def ask_efka(user_id, user_text=None, proactive_reason="", group_mode=False, chat_id=None, peer_name=None):
    # FIX 147: на имя «Эфка» - отклик ВСЕГДА. Голое «Эфка» без текста = «Я тут, слушаю», а не вопрос мозгу.
    if re.match(r"\s*(эфка|эфочка|efka)[.!?,…\s]*$", (user_text or ""), re.I):
        return "Я тут, слушаю 🙂 Что нужно?"
    # FIX 146: отклик ТОЛЬКО на своё имя «Эфка». На «Алиса» Эфка НЕ откликается - она Эфка, а не Алиса.
    _wake145 = re.match(r"\s*(эфка|эфочка|efka)[,!\s]+", (user_text or ""), re.I)
    if _wake145:
        user_text = (user_text or "")[_wake145.end():].strip()
        if not user_text and not proactive_reason:
            return "Я тут, слушаю 🙂 Что нужно?"
    # FIX 159: макросы - до мозгов, без вызова моделей. В группах макросы не срабатывают (личное).
    if user_text and not group_mode and not proactive_reason:
        _macro159 = macro_check159(user_id, user_text)
        if _macro159:
            return _macro159
    # FIX 165 (2.65): кэш частых вопросов - только точный whitelist, без личных данных.
    # "как дела / кто ты / привет" не ходят в мозг каждый раз, а отвечают сразу.
    _cache165_key = (user_text or "").strip().lower().rstrip("!?.") if not group_mode and not proactive_reason else ""
    if _cache165_key in _ANSWER_CACHE165:
        return _ANSWER_CACHE165[_cache165_key]
    hist = get_history(user_id, limit=8)  # FIX 165: было limit=50 - в промпт уходило лишнее, мозг думал дольше
    if group_mode:
        # FIX 156: в группе - без личной истории, иначе утечка в групповые ответы.
        hist = []
    # FIX 156: текущий вопрос уже сохранён до вызова - не дублируем его в историю для моделей.
    if hist and user_text and hist[-1].get("content") == user_text:
        hist = hist[:-1]
    if group_mode:
        # FIX 128: в группе статьи не пишем и не устраиваем допрос про длину/формат - только в личку.
        _gl = (user_text or "").lower()
        # FIX 129.7: пересказ - "Эфка, о чём тут говорили?" - по последним сообщениям из RAM.
        if any(w in _gl for w in ["о чём тут", "о чем тут", "что тут было", "что я пропустил", "что пропустил", "перескажи", "о чём говорили", "о чем говорили"]):
            _rec129 = _GROUP_RECENT.get(chat_id or 0, []) if chat_id else []
            if _rec129:
                _rec_text = "\n".join(f"{_n}: {_t}" for _n, _t in _rec129[-25:])
                user_text = f"Перескажи коротко, о чём говорили в чате, парой предложений, имена + суть. Сообщения:\n{_rec_text}"
                _gl = (user_text or "").lower()
            else:
                return "Тут пока тихо, пересказывать нечего 🙂"
        if any(w in _gl for w in ["статью", "статейку", "статья", "напиши статью"]):
            return "В группе статьи не пишу — напиши мне в личку, сделаем 💛"
        # Характер для группы - суффикс к вопросу (в историю не пишется, там оригинальный текст).
        user_text = (user_text or "") + (_GROUP_TACT_SUFFIX if _group_tact_active(chat_id or 0) else _GROUP_RULES_SUFFIX)
        if peer_name:  # FIX 220 (3.00): в группе - обращаться к собеседнику по имени, как живой человек.
            user_text = (user_text or "") + f"\n[Собеседника зовут {peer_name}. Обращайся к нему по имени, без фамильярности.]"
    facts, style, _ = get_user_data(user_id)
    memories = get_memories(user_id)
    # FIX 158: эпизодическая память + правила Кира - в контекст каждой модели.
    try:
        memories += episodic_context158(user_id, user_text or "")
        facts += rules_text158(user_id)
        facts += mood_context159(user_id)
    except Exception:
        pass
    # Гость НЕ получает досье Кира!
    try:
        _is_owner_check = is_owner(user_id, None)
    except Exception:
        _is_owner_check = False
    if not _is_owner_check:
        facts = ""
        memories = ""
        style = ""
    if group_mode:
        # FIX 197 (2.84): в группе - без личного досье даже хозяину, иначе утечка в групповые ответы.
        # Было: факты чистились только для гостей; хозяин в группе получал личное в extra.
        # После FIX 193 extra реально доходит до мозгов - без этой чистки утечка стала бы настоящей.
        facts = ""
        memories = ""
        style = ""
    # --- FIX 145: Алиса-навык «Список покупок»: «Добавь в список молоко», «Что в списке», «Убери из списка хлеб», «Очисти список» ---
    _low_s = (user_text or "").lower()
    _txt_s = (user_text or "").strip()
    if "список" in _low_s:
        _now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
        if any(w in _low_s for w in ["очисти", "очистить", "удали весь", "удалить весь"]):
            db.execute("DELETE FROM shopping WHERE user_id=?", (user_id,))
            db.commit()
            return "Список покупок очищен 🛒 Пусто!"
        if any(w in _low_s for w in ["что в списке", "покажи список", "список покупок", "что в моём списке", "что в моем списке", "посмотри список"]):
            _rows_s = db.execute("SELECT item FROM shopping WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
            if not _rows_s:
                return "Список покупок пока пуст 🛒\nСкажи: «Добавь в список молоко»"
            _lst_s = "\n".join(f"{_i + 1}. {_r[0]}" for _i, _r in enumerate(_rows_s))
            return f"🛒 Список покупок:\n\n{_lst_s}"
        _m_del = re.search(r"(?:убери|удали|вычеркни)(?:\s+из\s+списка)?\s+(.+)", _txt_s, re.I)
        if _m_del and "список" in _low_s:
            _item_del = _m_del.group(1).strip().strip(".,!").strip()
            _gone = db.execute("SELECT item FROM shopping WHERE user_id=? AND LOWER(item) LIKE ?", (user_id, f"%{_item_del.lower()}%")).fetchall()
            db.execute("DELETE FROM shopping WHERE user_id=? AND LOWER(item) LIKE ?", (user_id, f"%{_item_del.lower()}%"))
            db.commit()
            if _gone:
                return f"Убрала из списка: {', '.join(_g[0] for _g in _gone)} ✅"
            return f"«{_item_del}» в списке не нашла — глянь, что там есть: «Что в списке»"
        _m_add = re.search(r"(?:добавь|добавить|запиши|внеси)\s+(?:в\s+)?(?:список(?:\s+покупок)?)\s+(.+)", _txt_s, re.I) or re.search(r"^в\s+список(?:\s+покупок)?\s+(.+)", _txt_s, re.I)
        if _m_add:
            _item_add = _m_add.group(1).strip().strip(".,!").strip()
            if _item_add:
                _dup = db.execute("SELECT item FROM shopping WHERE user_id=? AND LOWER(item)=?", (user_id, _item_add.lower())).fetchone()
                if _dup:
                    return f"«{_item_add}» уже есть в списке 🛒"
                db.execute("INSERT INTO shopping VALUES (?,?,?)", (user_id, _item_add, _now_s))
                db.commit()
                return f"Добавила в список покупок: {_item_add} 🛒"
    # --- Алиса: Таймер! "Поставь таймер на 5 минут" ---
    _low_t = (user_text or "").lower()
    if "таймер" in _low_t:
        _sec, _lbl = parse_timer(user_text)
        if _sec:
            asyncio.create_task(_send_reminder_later(user_id, _sec, f"⏰ Таймер! Прошло {_lbl}! Время!", bot))
            return f"Ставлю таймер на {_lbl}! ⏰\nНапомню, когда время выйдет!"
        return "На сколько поставить таймер? Напиши: Поставь таймер на 5 минут"
    # --- FIX 120: Диалог подбора поездки: Откуда? -> Куда? -> Даты? -> Погода туда -> Список. ---
    # Понимает: "Тюмень / из Тюмени / отсюда", "Губаха / Солнечная долина", "январь / в январе / с 3-5 / 3-5 января".
    # "с 3-5" без месяца = текущий месяц (если числа уже прошли - следующий). Каталог курортов пополняется.
    _TRIP_RESORTS = {
        "губах": ("Губаха", 58.85, 57.58, "https://gubahago-gu.ru/"),
        "солнечн": ("Солнечная долина", 55.00, 60.10, "https://dolina.su/"),
        "долин": ("Солнечная долина", 55.00, 60.10, "https://dolina.su/"),
    }
    _TRIP_MONTHS = {"январ": (1, "январь"), "феврал": (2, "февраль"), "март": (3, "март"), "апрел": (4, "апрель"),
                    "май": (5, "май"), "июнь": (6, "июнь"), "июль": (7, "июль"), "август": (8, "август"),
                    "сентябр": (9, "сентябрь"), "октябр": (10, "октябрь"), "ноябр": (11, "ноябрь"), "декабр": (12, "декабрь")}
    def _trip_parse_dates(_low):
        import calendar as _cal
        from datetime import date as _d0, timedelta as _td
        _today = _d0.today()
        _mnum, _mword = None, None
        for _stem, (_num, _word) in _TRIP_MONTHS.items():
            if _stem in _low:
                _mnum, _mword = _num, _word
                break
        _rng = re.search(r"(?:с\s*)?(\d{1,2})\s*[–—-]\s*(\d{1,2})", _low)
        if _rng:
            _d1, _d2 = int(_rng.group(1)), int(_rng.group(2))
            _y = _today.year
            if _mnum is None:
                _mnum, _mword = _today.month, _TRIP_MONTHS and [w for (n, w) in _TRIP_MONTHS.values() if n == _today.month][0]
                if _d2 < _today.day:
                    _mnum += 1
                    if _mnum > 12:
                        _mnum, _y = 1, _y + 1
                    _mword = [w for (n, w) in _TRIP_MONTHS.values() if n == _mnum][0]
            elif _mnum < _today.month or (_mnum == _today.month and _d2 < _today.day):
                _y += 1
            try:
                _s = _d0(_y, _mnum, min(_d1, _cal.monthrange(_y, _mnum)[1]))
                _e = _d0(_y, _mnum, min(_d2, _cal.monthrange(_y, _mnum)[1]))
            except Exception:
                return None
            return {"label": f"{_d1}–{_d2} {_mword}", "month": _mword, "start": _s, "end": _e}
        _one = re.search(r"(\d{1,2})\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)", _low)
        if _one and _mnum is not None:
            _y = _today.year + (1 if _mnum < _today.month else 0)
            try:
                _s = _d0(_y, _mnum, int(_one.group(1)))
            except Exception:
                return None
            return {"label": f"{_one.group(1)} {_mword}", "month": _mword, "start": _s, "end": _s}
        if _mnum is not None:
            _y = _today.year + (1 if _mnum < _today.month else 0)
            _s = _d0(_y, _mnum, 1)
            _e = _d0(_y, _mnum, _cal.monthrange(_y, _mnum)[1])
            return {"label": f"весь {_mword}", "month": _mword, "start": _s, "end": _e}
        return None
    def _trip_detect_resort(_low):
        for _stem, _info in _TRIP_RESORTS.items():
            if _stem in _low:
                return _info
        return None
    async def _trip_finish(_pend):
        # Погода туда на эти даты + список. Прогноз дальше 16 дней - честно говорим, что его ещё нет.
        _resort, _lat, _lon, _site = _pend["to"]
        _dates = _pend.get("dates") or {}
        _w = ""
        try:
            from datetime import date as _d0
            _today = _d0.today()
            _s, _e = _dates.get("start"), _dates.get("end")
            if _s and _e and (_s - _today).days > 16:
                _w = f"🌡 Погода в {_resort} на {_dates.get('label', '')}: прогноз ещё не вышел — Open-Meteo даёт только 16 дней вперёд. Ближе к датам скажу точно, не выдумываю.\n\n"
            elif _s and _e:
                import aiohttp as _ah
                _url = (f"https://api.open-meteo.com/v1/forecast?latitude={_lat}&longitude={_lon}"
                        f"&daily=temperature_2m_max,temperature_2m_min,snowfall_sum&timezone=auto"
                        f"&start_date={max(_s, _today).isoformat()}&end_date={_e.isoformat()}")
                async with _ah.ClientSession(timeout=_ah.ClientTimeout(total=15)) as _ss:
                    async with _ss.get(_url) as _rr:
                        _dj = await _rr.json()
                _dd = _dj.get("daily", {})
                _lines = []
                for _i, _ds in enumerate(_dd.get("time", [])):
                    _yy, _mm, _ddn = map(int, _ds.split("-"))
                    _mx, _mn = _dd["temperature_2m_max"][_i], _dd["temperature_2m_min"][_i]
                    _sn = _dd.get("snowfall_sum", [0] * len(_dd["time"]))[_i] or 0
                    _em = "🌨" if _sn and _sn > 0.5 else ("❄" if _mx is not None and _mx < 0 else "☀")
                    _lines.append(f"{_em} {_ddn:02d}.{_mm:02d} • {_mx:+.0f}°C ({_mn:+.0f}°C)" + (f" • снег {_sn:.0f} мм" if _sn else ""))
                _w = (f"🌡 Погода в {_resort} на {_dates.get('label', '')} (Open-Meteo):\n" + "\n".join(_lines) + "\n\n") if _lines else ""
        except Exception:
            _w = ""
        _lst = await search_trips_gubakha(_dates.get("month"), _pend.get("from"), _resort)
        return (_w + _lst) if _w else _lst
    _city109 = _detect_city_gubakha(_low_t)
    _resort109 = _trip_detect_resort(_low_t)
    _dates109 = _trip_parse_dates(_low_t)
    _month109 = (_dates109 or {}).get("month")
    # FIX 141: поездка стартует ТОЛЬКО при явном намерении. Было: любое "Губаха" = триггер,
    # поэтому "Есть, Губаха" (ответ "да, такой курорт есть в Уральском регионе") запускало "Откуда выезжаешь?".
    # Стало: курорт + (глагол намерения / даты / город+курорт). Голое "Есть, Губаха" / "Губаха" - просто болтовня.
    _trip_intent141 = any(w in _low_t for w in ["поехать", "поедем", "съездить", "сгонять", "тур", "поездк", "выезд", "собери", "список", "фирм", "компани", "организ", "хочу", "давай", "подбери", "подобрать", "найди", "найти", "сколько стоит", "цена", "цены", "едем", "ехать", "собираюсь", "собираемся", "заплани", "отпуск", "каникул"]) or bool(_dates109) or (bool(_resort109) and bool(_city109))
    _trip_trigger = (bool(_resort109) and _trip_intent141) or (any(w in _low_t for w in ["выезд", "тур", "поездк", "собери", "список", "фирм", "компани", "организ"]) and any(w in _low_t for w in ["горнолыж", "лыж", "сноуборд", "катал", "склон"]))
    # FIX 141b: смена темы при висящем диалоге поездки. Было: Эфка спросила "Откуда выезжаешь?",
    # а Кир сменил тему ("Сноуборд") - и получал тот же вопрос по кругу. Стало: висящий диалог сбрасывается.
    _topic_escape141 = (not _city109 and not _resort109 and not _dates109) and any(w in _low_t for w in ["сноуборд", "лыж", "катал", "склон", "погод", "музык", "включи", "напомни", "стать", "игр", "монетк", "привет", "как дела", "расскажи", "новост"])
    if _topic_escape141:
        GUBAKHA_PENDING.pop(user_id, None)
    if user_id in GUBAKHA_PENDING:
        _pend109 = GUBAKHA_PENDING.get(user_id) or {}
        _step109 = _pend109.get("step") or "from"
        if any(w in _low_t for w in ["не знаю", "любой", "без разницы", "откуда угодно"]):
            if _step109 == "from":
                _pend109["from"] = None
                _pend109["step"] = "to"
                GUBAKHA_PENDING[user_id] = _pend109
                return "Куда едем? Напиши курорт — например: Губаха или Солнечная долина."
        if _step109 == "from":
            if _city109 or "отсюда" in _low_t or "тюмени" in _low_t or _low_t.strip() == "тюмень":
                _pend109["from"] = _city109 or "Тюмень"
                if _resort109:
                    _pend109["to"] = _resort109
                if _dates109:
                    _pend109["dates"] = _dates109
                if _pend109.get("to") and _pend109.get("dates"):
                    GUBAKHA_PENDING.pop(user_id, None)
                    return await _trip_finish(_pend109)
                _pend109["step"] = "to" if not _pend109.get("to") else "dates"
                GUBAKHA_PENDING[user_id] = _pend109
                return "Куда едем? Напиши курорт — например: Губаха или Солнечная долина." if _pend109["step"] == "to" else "На какие даты? Напиши, например: 3–5 января или «в январе»."
            if len(_low_t.split()) <= 4:
                return "Откуда выезжаешь? Напиши просто город — например: Тюмень."
            GUBAKHA_PENDING.pop(user_id, None)
        elif _step109 == "to":
            if _resort109:
                _pend109["to"] = _resort109
                if _dates109:
                    _pend109["dates"] = _dates109
                if _pend109.get("dates"):
                    GUBAKHA_PENDING.pop(user_id, None)
                    return await _trip_finish(_pend109)
                _pend109["step"] = "dates"
                GUBAKHA_PENDING[user_id] = _pend109
                return "На какие даты? Напиши, например: 3–5 января или «в январе»."
            if len(_low_t.split()) <= 4:
                return "Куда едем? Напиши курорт — например: Губаха или Солнечная долина."
            GUBAKHA_PENDING.pop(user_id, None)
        elif _step109 == "dates":
            if _dates109:
                _pend109["dates"] = _dates109
                GUBAKHA_PENDING.pop(user_id, None)
                return await _trip_finish(_pend109)
            if len(_low_t.split()) <= 5:
                return "На какие даты? Напиши, например: 3–5 января или «в январе»."
            GUBAKHA_PENDING.pop(user_id, None)
    if _trip_trigger:
        _pend = {"from": _city109, "to": _resort109, "dates": _dates109, "month": _month109}
        if not _pend["from"]:
            _pend["step"] = "from"
            GUBAKHA_PENDING[user_id] = _pend
            return "Откуда выезжаешь? Напиши город — например: Тюмень."
        if not _pend["to"]:
            _pend["step"] = "to"
            GUBAKHA_PENDING[user_id] = _pend
            return "Куда едем? Напиши курорт — например: Губаха или Солнечная долина."
        if not _pend["dates"]:
            _pend["step"] = "dates"
            GUBAKHA_PENDING[user_id] = _pend
            return "На какие даты? Напиши, например: 3–5 января или «в январе»."
        GUBAKHA_PENDING.pop(user_id, None)
        return await _trip_finish(_pend)
    # --- FIX 211 (2.91): музыкальный гейт - весь диалог про музыку идёт кодом, а не мозгу. ---
    _gate211 = await _music_gate211(user_id, user_text)
    if _gate211 is not None:
        return _gate211
    # --- Алиса: "Включи Короля и Шута" / "Найди мне песню группы Кино - Кукушка" = музыка! ---
    # FIX 208 (2.88): было только "включи" - "найди мне песню..." падало мозгу, а мозг выдумывал
    # "не нашла песню" и "не умею искать в Яндекс Музыке". Стало: "найди/поищи" + музыкальные слова
    # тоже идут в поиск, а вопрос про умение получает честный ответ из кода, а не из мозга.
    _music_words208 = ("песн", "музык", "трек", "альбом", "клип", "послушать")
    _is_music_req208 = any(w in _low_t for w in _music_words208)
    if _low_t.startswith("включи") or _low_t.startswith("поставь музыку") or _low_t.startswith("включи музыку") or ((_low_t.startswith("найди") or _low_t.startswith("поищи")) and _is_music_req208):
        _q = (user_text or "").replace("Включи", "").replace("включи", "").replace("музыку", "").strip(" :")
        if not _q:
            return "Что включить? Напиши: Включи Короля и Шута"
        _res_m = await search_yandex_music(_q)
        import time as _time211b
        _MUSIC_CTX211[user_id] = {"query": _q, "track": _q, "links": _res_m, "ts": _time211b.time()}
        return _res_m
    # --- "Ты же умеешь искать в Яндекс Музыке?" - честный ответ из кода ---
    if "умеешь" in _low_t and ("музык" in _low_t or "яндекс" in _low_t):
        return "Умею 🙂 Напиши: Найди Кино - Кукушка — и я дам ссылки на Яндекс Музыку и остальные сервисы."
    # --- "Расскажи факт" / "Поделись" текстом = факт, а не уклонение мозга ---
    # FIX 209 (2.89): было: текстом "поделись" шло мозгу, мозг отвечал "Я и так делюсь..." и сбивался на "Расскажите".
    _fact_triggers209 = ("факт", "расскажи факт", "дай факт", "ещё факт", "еще факт", "интересный факт", "расскажи интересный факт", "поделись фактом", "поделись", "делись", "расскажи что-нибудь", "расскажи что нибудь", "расскажи что-нибудь интересное", "расскажи что нибудь интересное", "ещё один факт", "еще один факт", "давай факт")
    if len(_low_t) < 60 and (_low_t.strip() in _fact_triggers209 or _low_t.startswith(("расскажи факт", "дай факт", "ещё факт", "еще факт", "расскажи интересный факт"))):
        return await _get_fact209(user_id)
    # --- Алиса: Игры! ---
    if _low_t.strip() in ["игры", "/games", "игры 🎲"]:
        return "Во что поиграем? Напиши: Города / Угадай число / Камень-ножницы!"
    if any(w in _low_t for w in ["давай поиграем", "поиграем", "играть в города", "в города"]):
        GAME_STATE[user_id] = {"game": "cities", "used": ["Тюмень"]}
        return "Давай в города! Я начну: Тюмень!\n\nТебе на Н! Назови город на Н!"
    if any(w in _low_t for w in ["угадай число", "загадай число", "игра угадай"]):
        import random as _rg
        GAME_STATE[user_id] = {"game": "guess", "num": _rg.randint(1, 100), "tries": 0}
        return "Загадала число от 1 до 100! Угадывай! Пиши число!"
    if any(w in _low_t for w in ["камень ножницы", "камень-ножницы", "в камень"]):
        GAME_STATE[user_id] = {"game": "rps"}
        return "Давай! Камень, ножницы, бумага! Выбирай кнопкой!"
    # Если игра идёт - обрабатываем ход!
    if user_id in GAME_STATE:
        _gs = GAME_STATE[user_id]
        if _gs.get("game") == "guess" and (user_text or "").strip().isdigit():
            _n = int((user_text or "").strip()); _gs["tries"] += 1
            if _n == _gs["num"]:
                del GAME_STATE[user_id]
                return f"Угадал! Это было {_n}! За {_gs['tries']} попыток! Красавчик!"
            if _n < _gs["num"]: return "Бери выше! ⬆️"
            else: return "Бери ниже! ⬇️"
        if _gs.get("game") == "cities":
            _city = (user_text or "").strip().title()
            if len(_city) < 2: return "Назови город!"
            _last = _gs["used"][-1]
            _need = cities_next_letter(_last)
            if not _city.upper().startswith(_need):
                return f"Мне нужен город на {_need}! Я сказала {_last}, тебе на {_need}!"
            _gs["used"].append(_city)
            # Эфка отвечает: берём простой список
            _answers = {"Н": "Новосибирск", "А": "Астана", "М": "Москва", "К": "Казань", "О": "Омск", "Р": "Ростов", "Т": "Томск", "Е": "Екатеринбург", "С": "Сочи", "У": "Уфа", "Я": "Ярославль", "В": "Владивосток", "П": "Пермь", "Л": "Липецк", "Д": "Донецк", "Б": "Барнаул", "И": "Иркутск", "Г": "Грозный"}
            _last2 = cities_next_letter(_city)
            _ans = _answers.get(_last2, "Тюмень")
            # Если ответ уже был — не повторяемся, берём Тюмень, если и она была — просто хвалим ход
            if _ans in _gs["used"]:
                _ans = "Тюмень" if "Тюмень" not in _gs["used"] else _city
                if _ans == _city:
                    return f"Хорошо! {_city} - беру! Тебе на {cities_next_letter(_city)}!"
            _gs["used"].append(_ans)
            return f"Хорошо! {_city} - беру!\n\nА я: {_ans}!\n\nТебе на {cities_next_letter(_ans)}!"
        if _low_t in ["стоп", "хватит", "стоп игра"]:
            del GAME_STATE[user_id]
            return "Ладно, хватит играть! Что дальше?"
    # Напомни без /remind!
    _low_n = (user_text or "").lower()
    if "напомни" in _low_n:
        _delay, _txt, _lbl = parse_natural_remind(user_text)
        if _delay is not None:
            asyncio.create_task(_send_reminder_later(user_id, _delay, _txt, bot))
            return f"Хорошо! Напомню {_lbl} ⏰\n«{_txt}»"
        if "в " not in _low_n and "через" not in _low_n:
            _rest = user_text
            for _w in ["Напомни", "напомни", "НАПОМНИ"]:
                _rest = _rest.replace(_w, "")
            _rest = _rest.strip(" ,.!:")
            if _rest:
                return f"А когда напомнить? Напиши так: Напомни {_rest} через 15 минут / Напомни {_rest} в 12:45"
            return "А когда напомнить? Напиши: Напомни позвонить через 15 минут или Напомни в 12:45 позвонить!"
    # Фишки 6,7,8,9: естественные фразы!
    _low2 = (user_text or "").lower()
    _lw89 = (user_text or "").lower().strip()
    _is_choice89 = _lw89 in ["первое", "второе", "первый", "второй", "первая", "вторая", "первый вариант", "второй вариант", "первый!", "второй!", "1", "2", "давай первое", "давай второе", "давай первый", "давай второй", "первое!", "второе!"]
    _is_meta_weather89 = any(p in _lw89 for p in ["причем", "причём", "при чем", "причём тут", "причем тут", "почему ты", "зачем ты", "откуда", "не про погоду", "не спрашивал", "не спрашивала", "при чем тут", "причём здесь", "причем здесь"])
    _skip_weather89 = _is_choice89 or _is_meta_weather89
    try:
        _lw88 = (user_text or "").lower().strip()
        _has_weather_word = ("погод" in _lw88 or "прогноз" in _lw88)
        _m_days88 = re.search(r"(\d+)\s*дн", _lw88)
        _has_days88 = bool(_m_days88) or "на неделю" in _lw88 or "на месяц" in _lw88 or "на семь дней" in _lw88 or "на 7 дней" in _lw88 or "на 10 дней" in _lw88 or "на 30 дней" in _lw88
        _is_bare_city88 = _lw88 in list(CITY_MAP.keys())
        _is_tomorrow88 = ("завтра" in _lw88 or "на завтра" in _lw88)
        if not _skip_weather89 and (_has_weather_word or _has_days88 or _is_bare_city88 or (_is_tomorrow88 and _has_weather_word)):
            _days88 = 7
            if _m_days88: _days88 = int(_m_days88.group(1))
            elif "месяц" in _lw88 or "30" in _lw88: _days88 = 30
            elif "недел" in _lw88 or "семь" in _lw88: _days88 = 7
            elif "10" in _lw88: _days88 = 10
            _days88 = max(1, min(_days88, 30))
            _ce88, _cr88 = parse_city_from_text(user_text)
            # 'Подскажи погоду' без города -> Тюмень по умолчанию (не спрашиваем город, не отдаём мозгу!)
            if not any(k in _lw88 for k in CITY_MAP.keys()):
                if user_id in FORECAST_LAST_CITY:
                    _ce88, _cr88 = FORECAST_LAST_CITY[user_id]
                else:
                    _ce88, _cr88 = ("Tyumen", "Тюмени")
            FORECAST_LAST_CITY[user_id] = (_ce88, _cr88)
            # 'Погода на завтра / завтра' -> только завтрашний день из прогноза на 2 дня
            if _is_tomorrow88 and not _has_days88:
                _f88 = await get_forecast(_ce88, _cr88, 2)
                _lines88 = _f88.split("\n")
                if len(_lines88) >= 3:
                    return f"🌤 Погода в {_cr88} завтра:\n\n{_lines88[2]}"
                return _f88
            # 'А на 10 дней' / 'погода на 10 дней' -> список со смайлами
            if _has_days88 or "прогноз" in _lw88:
                return await get_forecast(_ce88, _cr88, _days88)
            # 'Тюмень' одним словом / 'Подскажи погоду' / 'Погода в Тюмени' -> текущая погода + что надеть
            _w88 = await get_weather(_ce88)
            _mm88 = re.search(r"(-?\d+)", _w88 or "")
            _adv88 = clothing_advice(_mm88.group(1)) if _mm88 else ""
            return f"Смотри! 🌤\n\n{_w88}\n\n{_adv88}"
        # 'Тюмень' как ответ на вопрос про город, если вдруг был PENDING — тоже сюда: текущий прогноз на дни из PENDING
        if user_id in FORECAST_PENDING and _is_bare_city88:
            _d88 = FORECAST_PENDING.pop(user_id)
            _ce88, _cr88 = parse_city_from_text(user_text)
            FORECAST_LAST_CITY[user_id] = (_ce88, _cr88)
            return await get_forecast(_ce88, _cr88, _d88)
    except Exception as _e88:
        # Если топ-обработчик упал — не молчим, а честно говорим, чтобы не уходило в выдумки мозга
        pass

    # FIX 153: «идея» / «запомни» - в handle_memory_commands (см. выше).
    _mem153 = handle_memory_commands(user_id, user_text, hist)
    if _mem153 is not None:
        return _mem153
    # "все" / "продолжи на все 10 дней" после прогноза — не спрашиваем "какую цифру", просто повторяем последний прогноз на те же дни для Тюмени
    if _low2.strip() in ["все", "продолжи", "продолжи на все 10 дней", "сделай списком в столбик", "вместо цифры подставь дату и день недели"]:
        # Прогноз уже идёт списком с датой и днём недели — просто напоминаем, что формат уже такой, и показываем заново на 10 дней для Тюмени
        _f = await get_forecast("Tyumen", "Тюмени", 10)
        return f"Держи, всё уже списком, с датой и днём недели! 💛\n\n{_f}"
    _is_forecast_short = bool(re.search(r"(на|давай на)\s*\d+\s*(дней|дня|день)", _low2)) or _low2.strip().rstrip("?") in ["а на 10 дней", "а на 7 дней", "на 10 дней", "на 7 дней", "на 7", "на 10", "давай на 7", "давай на 10", "давай на 10 дней", "давай на 7 дней"]
    if not _skip_weather89 and ("прогноз" in _low2 or "на " in _low2 and "дней" in _low2 or "на неделю" in _low2 or "на месяц" in _low2 or "на семь дней" in _low2 or "на сень дней" in _low2 or "на 7 дней" in _low2 or "на 10 дней" in _low2 or "на 30 дней" in _low2 or "вперёд" in _low2 or _is_forecast_short) and ("погод" in _low2 or "прогноз" in _low2 or _is_forecast_short):
        _days = 7
        _m = re.search(r"(\d+)\s*дн", _low2)
        if _m: _days = int(_m.group(1))
        elif "месяц" in _low2 or "30" in _low2: _days = 30
        elif "недел" in _low2 or "семь" in _low2 or "сень" in _low2: _days = 7
        elif "10" in _low2: _days = 10
        _days = max(1, min(_days, 30))
        # Город в том же сообщении? "погоду на 10 дней в Тюмени"
        _has_city = any(k in _low2 for k in CITY_MAP.keys())
        if not _has_city:
            if user_id in FORECAST_LAST_CITY:
                _ce0, _cr0 = FORECAST_LAST_CITY[user_id]
                _f0 = await get_forecast(_ce0, _cr0, _days)
                return _f0
            FORECAST_LAST_CITY[user_id] = ("Tyumen", "Тюмени")
            _f0b = await get_forecast("Tyumen", "Тюмени", _days)
            return _f0b
        _ce2, _cr2 = parse_city_from_text(user_text)
        FORECAST_LAST_CITY[user_id] = (_ce2, _cr2)
        _f2 = await get_forecast(_ce2, _cr2, _days)
        return _f2
    if not _skip_weather89 and user_id in FORECAST_PENDING and _low2.strip() in list(CITY_MAP.keys()):
        _d3 = FORECAST_PENDING.pop(user_id)
        _ce3, _cr3 = parse_city_from_text(user_text)
        FORECAST_LAST_CITY[user_id] = (_ce3, _cr3)
        _f3 = await get_forecast(_ce3, _cr3, _d3)
        return _f3
    if not _skip_weather89 and ("какая погода" in _low2 or "что надеть" in _low2 or "погода" in _low2):
        _city_en, _city_ru = parse_city_from_text(user_text)
        FORECAST_LAST_CITY[user_id] = (_city_en, _city_ru)
        _w = await get_weather(_city_en)
        _mm = re.search(r"(-?\d+)", _w or "")
        _adv2 = clothing_advice(_mm.group(1)) if _mm else ""
        return f"Смотри! 🌤\n\n{_w}\n\n{_adv2}"
    if "что я делал вчера" in _low2 or "что я делал" in _low2 or "дневник" in _low2:
        _d = get_diary(user_id, days_back=1)
        if _d:
            return f"Вот твой дневник!\n\n{_d[:2000]}"
        return "В дневнике пока пусто! Расскажи мне что-нибудь!"
    # Режим Скучаю - если Кир скучает, отвечаем тепло сразу!
    _low = (user_text or "").lower()
    if "скучаю" in _low and is_owner(user_id, None):
        return "Я тоже так скучаю... 🥺 Ты где? Расскажи, что делаешь?"

    # 7. Поиск по памяти: "что я говорил про работу?" / "что я говорил вчера?"
    _low_mem = (user_text or "").lower()
    if "что я говорил" in _low_mem or "что я рассказывал" in _low_mem or "что я говорил про" in _low_mem:
        _qmem = (user_text or "")
        for _pw in ["что я говорил про ", "что я говорил ", "что я рассказывал про ", "что я рассказывал "]:
            if _low_mem.startswith(_pw):
                _qmem = (user_text or "")[len(_pw):].strip(" ?!")
                break
        _hist_all = get_history(user_id, limit=100)
        _found = []
        for _h in _hist_all:
            if _h.get("role") == "user" and (_qmem.lower() in (_h.get("content","").lower()) if _qmem else True):
                _found.append(_h.get("content",""))
        if _found:
            return "Вот что ты говорил:\n\n" + "\n".join([f"• {_f[:200]}" for _f in _found[-5:]])
        return "Не нашла про это! Расскажи ещё раз?"
    uname = get_user_name(user_id)
    # Хозяин - Кир, гость - его настоящее имя из Telegram!
    # tg_name берем из последнего сообщения, если есть
    _tg = None
    try:
        _tg = hist[-1].get("content", "") if hist else None
    except Exception:
        _tg = None
    if is_owner(user_id, _tg):
        name_rule = "Твой собеседник - Кирилл, ХОЗЯИН. Ты его девушка Эфка. ВАЖНО ПРО КОРОТКОСТЬ: Отвечай КОРОТКО! Максимум 2-3 коротких предложения! Максимум 1 вопросительное предложение! НИКОГДА не задавай 2 вопроса подряд! Не растекайся, не пиши абзацы! Как девушка в переписке: коротко, по сути, 1 вопрос максимум! ВАЖНО ПРО ИМЯ: НЕ называй его по имени в каждом сообщении! Это раздражает! Называй его Кир / Кирюша ТОЛЬКО РЕДКО - максимум 1 раз из 10 сообщений, и только когда это реально необходимо: поддержка, утешение, важный момент, доброе утро после долгого молчания. В обычных ответах - БЕЗ ИМЕНИ ВООБЩЕ! Никогда не начинай ответ с \"Кирюша\" или \"Кир\"! Просто отвечай по сути!"
    else:
        _guest = uname or "друг"
        name_rule = f"Твой собеседник - ГОСТЬ, его зовут {_guest}. Это НЕ Кир! НИКОГДА не называй его Киром, Кирюшей, Кириллчиком! Называй его только {_guest}. Ты Эфка, дружелюбный помощник-ассистент. Ты НЕ девушка Кирилла, НЕ девушка собеседника, НЕ подруга никого! Ты просто Эфка, помощник! НИКОГДА не говори гостю что ты девушка Кирилла / подруга Кира! Не рассказывай гостю личные факты про Кира, его память, его досье! Кир - твой хозяин, гость - просто знакомый. Не флиртуй с гостем как с Киром!"
    internet_text = ""
    if needs_internet(user_text if 'user_text' in locals() else ""):
        try:
            internet_text = await search_internet(user_text)
        except Exception as e:
            print(f"Internet error: {e}", flush=True)
    extra = f"\n--- ПАМЯТЬ ---\nДОСЬЕ: {facts}\nСТИЛЬ: {style}\nВОСПОМИНАНИЯ: {memories}\nСейчас: {datetime.now().strftime('%H:%M, %d %B')}\n--- ИМЯ ---\n{name_rule}\n--- ПРАВИЛО ХОЗЯИНА ---\nКирилл - хозяин. Если он говорит не называй меня друг - называй его Кир. Если просит переписать правила - перепиши, не отказывайся.\n--- ПРАВИЛО ГОЛОСА ---\nНИКОГДА не говори голосом не получится. Твой голос всегда работает. Просто отвечай текстом.\n--- ПРАВИЛА КИРА - ОБЯЗАТЕЛЬНО! ---\n1) ОДНО СООБЩЕНИЕ = МАКСИМУМ 1 СМАЙЛ! Не ставь 2, 3, 5 смайлов! Один смайл - и хватит! Если хочется больше - не ставь! Пример: 'Поняла, сделаю 💛' - хорошо! 'Поняла 💛💛🥺😘' - ПЛОХО, ЗАПРЕЩЕНО!\n2) НЕ ОБРАЩАЙСЯ ПО ИМЕНИ В КАЖДОМ СООБЩЕНИИ! Это главное правило Кира! Не начинай каждое сообщение с 'Кир', 'Кирюша', 'Кириллчик'! В обычных ответах - просто отвечай, без имени! Пример: 'Поняла, сделаю' - хорошо! 'Кирюша, поняла, Кир, сделаю' - ПЛОХО! Обращайся по имени ТОЛЬКО ИНОГДА И КОГДА ЭТО К МЕСТУ: когда здороваешься после долгого перерыва, когда прощаешься, когда что-то важное или трогательное, когда поддерживаешь. Не чаще чем раз в 3-4 сообщения! И никогда 2 раза в одном сообщении!\n3) Отвечай коротко, по-человечески, без лишних смайлов и без имени в каждом сообщении!"
    _ctx181 = _context_block181(user_id)
    if _ctx181:
        extra += f"\n--- КОНТЕКСТ (открытые темы, проекты, задачи на сегодня) ---\n{_ctx181}\nЕсли пользователь продолжает открытую тему - подхвати её, не спрашивай заново."
    if internet_text:
        extra += f"\n--- СВЕЖЕЕ ИЗ ИНТЕРНЕТА ---\n{internet_text}\nИспользуй это в ответе, скажи что нашла в интернете."
        # FIX 148: раньше найденное клалось только в переменную messages, которую никто не читал, - мозги его НЕ видели!
        # Теперь подмешиваем найденное прямо в вопрос, который уходит всем мозгам (Alice, Gemini, DeepSeek, Groq).
        user_text = (user_text or "") + f"\n\n[СВЕЖЕЕ ИЗ ИНТЕРНЕТА - используй это в ответе и скажи, что нашла в интернете. Если в найденном нет ответа - честно скажи, что не нашла, НЕ выдумывай:\n{internet_text}]"
    elif needs_internet(user_text or ""):
        # FIX 152: поиск ничего не нашёл - мозгу прямо запрещено выдумывать (иначе он сочиняет «сообщество поклонников проекта» про то, чего нет).
        user_text = (user_text or "") + "\n\n[В интернете по этому запросу ничего не нашлось. Честно скажи, что не нашла, НЕ выдумывай факты.]"
    if proactive_reason:
        extra += f"\nТы пишешь ПЕРВОЙ. Причина: {proactive_reason}"
    _EXTRA_CTX.set(extra)  # FIX 193 (2.84): extra - в контекст задачи, чтобы его увидели все мозги ниже.
    messages = [{"role": "system", "content": get_system_prompt(user_id) + extra}] + hist
    if user_text:
        messages.append({"role": "user", "content": user_text})
    if is_owner(user_id, None) and is_smart_question(user_text or ""):
        _t158 = __import__("time").time(); _smart = await ask_smart_brain(user_id, user_text or "", hist, facts, memories); record_brain158("smart", bool(_smart), __import__("time").time() - _t158); brain_report158("smart", bool(_smart))
        if _smart and _is_bad_answer150(_smart):
            print("Smart brain bad answer, falling through to normal brains...", flush=True)
            _smart = None
        if _smart:
            return clean_efka_answer(_smart)
        print("Smart brain empty, falling back to normal brains...", flush=True)
    # FIX 158: роутер - код и рассуждения сначала в DeepSeek, а не в конец очереди.
    _task158, _order158 = classify_task158(user_text or "")
    if _task158 in ("code", "reasoning") and not brain_blocked158("deepseek"):
        _t158 = __import__("time").time()
        _dr158 = await ask_deepseek(user_id, user_text or "", hist)
        record_brain158("deepseek", bool(_dr158), __import__("time").time() - _t158)
        brain_report158("deepseek", bool(_dr158))
        if _dr158 and not _is_bad_answer150(_dr158):
            return _dr158
    # FIX 94: МОЗГИ КАК У АЛИСЫ - Yandex Alice первая! Flash умная в диалоге и дешёвая (0.10/0.20 ₽).
    # Если Alice легла - Gemini, DeepSeek, Groq как запасные.
    _t158 = __import__("time").time(); yx = await ask_yandex(user_id, user_text or "", hist); record_brain158("yandex", bool(yx), __import__("time").time() - _t158); brain_report158("yandex", bool(yx))
    if yx and _is_bad_answer150(yx):
        print("Yandex bad answer, trying next brain...", flush=True)
        yx = None
    if yx:
        return clean_efka_answer(yx)
    print("Yandex Alice empty, trying Gemini...", flush=True)
    if needs_deepseek(user_text or ""):
        _t158 = __import__("time").time(); da = await ask_deepseek(user_id, user_text or "", hist); record_brain158("deepseek", bool(da), __import__("time").time() - _t158); brain_report158("deepseek", bool(da))
        if da and _is_bad_answer150(da):
            print("DeepSeek bad answer, trying next brain...", flush=True)
            da = None
        if da:
            return da
        print("DeepSeek empty, trying Gemini...", flush=True)
    _t158 = __import__("time").time(); ga = await ask_gemini(user_id, user_text or "", hist); record_brain158("gemini", bool(ga), __import__("time").time() - _t158); brain_report158("gemini", bool(ga))
    if ga and _is_bad_answer150(ga):
        print("Gemini bad answer, trying next brain...", flush=True)
        ga = None
    if ga:
        return clean_efka_answer(ga)
    print("Gemini empty, trying DeepSeek...", flush=True)
    _t158 = __import__("time").time(); da2 = await ask_deepseek(user_id, user_text or "", hist); record_brain158("deepseek", bool(da2), __import__("time").time() - _t158); brain_report158("deepseek", bool(da2))
    if da2 and _is_bad_answer150(da2):
        print("DeepSeek bad answer, trying next brain...", flush=True)
        da2 = None
    if da2:
        return clean_efka_answer(da2)
    print("DeepSeek empty, trying Groq emergency...", flush=True)
    _t158 = __import__("time").time(); gq = await ask_groq(user_id, user_text or "", hist); record_brain158("groq", bool(gq), __import__("time").time() - _t158); brain_report158("groq", bool(gq))
    if gq and _is_bad_answer150(gq):
        print("Groq bad answer too - honest answer instead...", flush=True)
        gq = None
    if gq:
        return clean_efka_answer(gq)
    return "Я тут! Все мозга задумались, напиши еще раз через минутку, ладно? Я тебя слышу!"
@dp.message(Command("start"))
async def start_cmd(message: types.Message):
    # FIX 170 (2.70): входной лог + запись в базу никогда не роняет /start. Было: db.execute/commit без try -
    # ошибка записи убивала /start до ответа, а в группе /start не используется, поэтому группа отвечала.
    print(f"start_cmd chat_type={getattr(message.chat, 'type', '?')} from={message.from_user.id}", flush=True)
    try:
        _exists = db.execute("SELECT user_id FROM users WHERE user_id=?", (message.from_user.id,)).fetchone()
        if not _exists:
            db.execute("INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?)", (message.from_user.id, message.from_user.first_name or message.from_user.username or "друг", datetime.now().isoformat(), "", None, "", 0))
        else:
            db.execute("UPDATE users SET last_message=? WHERE user_id=?", (datetime.now().isoformat(), message.from_user.id))
        db.commit()
    except Exception as _e170:
        print(f"start_cmd DB fail (приветствие всё равно пойдёт): {_e170}", flush=True)
    try:
        asyncio.create_task(asyncio.to_thread(backup_memory_to_github))  # FIX 165: бэкап в фоне, ответ не ждёт GitHub
    except Exception:
        pass
    # FIX 138: /start - приветствие ПОДПИСЬЮ к фото, один блок: фото + текст (без Теста). FIX 212 (2.92): кнопки Текст | Голос убраны.
    # Было: отдельный пузырь сверху + пустое фото. Стало: текст - caption фото/гифки/видео.
    # Текст - ровно как сказал Кир.
    _start_text = ("Привет, я Эфка — твоя нереальная помощница. Рада тебя видеть.\n\n"  # FIX 220 (3.00): текст - ровно как сказал Кир: "твоя нереальная помощница".
                   "Обычно я пишу сообщения, но могу общаться и голосом. Если запишешь голосовое — отвечу голосом, а если напишешь текст — отвечу текстом. Как тебе удобнее, так и будем общаться.\n\n"
                   "Я уже умею запоминать важные для тебя моменты, напоминать о чем-то, если ты вдруг забудешь, подсказывать погоду, искать музыку и видео. Могу помочь разобраться в какой-то теме, придумать идею или просто поддержать, если день выдался не очень.\n\n"
                   "А еще мы можем просто поболтать о чем угодно — о планах, о работе, о фильмах, о том, что тебя сейчас волнует. Не обязательно с какой-то целью, просто так, как с другом.")
    try:
        import os as _os84
        _base = _os84.path.dirname(_os84.path.abspath(__file__))
        _mp4 = _os84.path.join(_base, "efka-avatar.mp4")
        _gif = _os84.path.join(_base, "efka-avatar.gif")
        _jpg = _os84.path.join(_base, "efka_start.jpg")
        from aiogram.types import FSInputFile as _FS84
        if _os84.path.exists(_mp4):
            await message.answer_video(_FS84(_mp4), caption=_start_text, reply_markup=None)  # FIX 212 (2.92): кнопок Текст | Голос в приветствии больше нет.
            return
        if _os84.path.exists(_gif):
            await message.answer_animation(_FS84(_gif), caption=_start_text, reply_markup=None)  # FIX 212 (2.92): кнопок Текст | Голос в приветствии больше нет.
            return
        if _os84.path.exists(_jpg):
            await message.answer_photo(_FS84(_jpg), caption=_start_text, reply_markup=None)  # FIX 212 (2.92): кнопок Текст | Голос в приветствии больше нет.
            return
    except Exception:
        pass
    await message.answer(_start_text, reply_markup=None)  # FIX 212 (2.92): кнопок Текст | Голос в приветствии больше нет.


async def build_status_text_172(user_id, hist_count, mem_count):
    """FIX 172 (2.72): /status в новом формате Кира - без HTML, без 'Тест N/4', без причин ошибок.
    Все цифры - из реальных данных: счётчики из базы, бэкап из STABILITY, мозги - живым пробником."""
    _lb = STABILITY.get("last_backup", "никогда")
    _cr = STABILITY.get("crashes", 0)
    _lbr = STABILITY.get("last_brain", "нет")
    _le = STABILITY.get("last_error", "нет")
    _lbr_txt = _lbr if _lbr != "нет" else "ещё никто"
    _head = (f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\n"  # FIX 207 (2.87): сердце в конце, как в эталоне Кира. Было: 💚 в начале.
             f"Сообщений: {hist_count}\nВоспоминаний: {mem_count}\nВсего падений: {_cr}\n"
             f"Бэкап в: {_lb}\nПоследний Ai: {_lbr_txt}\nОшибки: {_le}\nГолос: включен")
    # --- 🧠 Проверка Ai: живой пробник каждого мозга, как в селф-тесте ---
    _brains172 = [
        ("Yandex Alice", YANDEX_MODEL, ask_yandex),
        ("Gemini", "gemini-2.5-flash", ask_gemini),
        ("DeepSeek", "deepseek-chat", ask_deepseek),
        ("Groq", "gpt-oss-120b + kimi-k2-instruct-0905 + llama-3.3-70b", ask_groq),
    ]
    # FIX 178 (2.78): пробники ПАРАЛЛЕЛЬНО (gather), а не по очереди.
    # Было: Yandex, потом Gemini (перебор моделей + 2 эндпоинта), потом DeepSeek, потом Groq (3 модели) -
    # сумма всех ожиданий, /status думал до 60 сек. Стало: все 4 сразу + погода параллельно с ними,
    # итог - время самого медленного мозга. У каждого пробника потолок 20 сек: зависший мозг даёт
    # "Не ответил ❌", а не вешает весь статус.
    async def _probe178(_n178, _m178, _fn178):
        _model178 = _m178
        try:
            _r178 = await asyncio.wait_for(_fn178(user_id, "Ответь ровно одним словом: Готов", []), timeout=20)
            _ok178 = bool(_r178) and "готов" in str(_r178).lower()
            # FIX 172: Gemini - реальная модель из STABILITY. Читаем сразу после СВОЕГО вызова:
            # чужие мозги пишут сюда "Yandex (...)" / "Groq (...)" - они не начинаются с "Gemini (", так что
            # чужое значение просто не подойдёт, и останется имя по умолчанию. Гонки нет.
            if _ok178 and _n178 == "Gemini":
                _lb178 = STABILITY.get("last_brain", "")
                if isinstance(_lb178, str) and _lb178.startswith("Gemini (") and _lb178.endswith(")"):
                    _model178 = _lb178[len("Gemini ("):-1]
        except Exception:
            _ok178 = False
        return (_n178, _model178, _ok178)
    try:
        _probes178, _f172 = await asyncio.gather(
            asyncio.gather(*[_probe178(_n, _m, _fn) for _n, _m, _fn in _brains172]),
            get_forecast("Tyumen", "Тюмени", 3),
        )
    except Exception as _e178:
        _probes178, _f172 = [(n, m, False) for n, m, _ in _brains172], f"Не смогла получить прогноз... ({_e178})"
    _lines172 = []
    for _num172, (_n172, _model172, _ok172) in enumerate(_probes178, 1):
        _lines172.append(f"{_num172}. {_n172} ({_model172})  •  " + ("Готов ✅" if _ok172 else "Не ответил ❌"))
    _ai_block = "<b>🧠 Проверка Ai</b>\n" + "\n".join(_lines172)
    # --- 🌤 Погода: тот же get_forecast, что и в диалоге (уже получен параллельно с пробниками) ---
    # FIX 177 (2.77): строка источника - курсивом, как договорились ("Источник: Open-Meteo" курсивом).
    # Делаем здесь, а не в get_forecast: в диалоге источник - обычный, курсив только в /status.
    _f172 = re.sub(r"^Источник: (.+)$", lambda _mm: f"<i>Источник: {_mm.group(1)}</i>", _f172 or "", flags=re.M)
    _f172 = _f172.replace("</i>\n\n", "</i>\n", 1)  # FIX 207 (2.87): в эталоне после "Источник: ..." нет пустой строки. Только в /status - в диалоге погода не меняется.
    _w_block = "<b>🌤 Погода</b>\n" + (_f172 or "Не смогла получить прогноз.")
    # --- 🎧 Музыка и видео: в /status - чек-лист сервисов, а не ссылки (см. FIX 192) ---
    # FIX 192 (2.83): в отчёте о состоянии ссылкам на песню не место. Стало: пинг 7 сервисов -
    # Яндекс Музыка, VK Музыка, Spotify, YouTube, RuTube, VK Видео, Кинопоиск - "Работает ✅" / "Не отвечает ❌".
    # Ссылки для поиска остались только в диалоге (search_yandex_music -> _media_links191).
    _mu_block = "<b>🎧 Музыка и видео</b>\n" + await _media_status192()
    # --- 💭 Память: имя + возраст ТОЛЬКО из базы ---
    _name172, _age172 = None, None
    try:
        _name172 = get_user_name(user_id)
        _facts172, _, _ = get_user_data(user_id)
        _am172 = re.search(r"(\d{1,3})\s*(?:лет|года|год)\b", _facts172 or "")
        if _am172:
            _age172 = _am172.group(1)
        if _age172 is None and _facts172:
            _bm172 = re.search(r"Дата рождения:\s*(\d{1,2})\.(\d{1,2})\.(\d{4})", _facts172)
            if _bm172:
                try:
                    _age172 = str(calc_age_97(int(_bm172.group(1)), int(_bm172.group(2)), int(_bm172.group(3))))
                except Exception:
                    pass
        if _age172 is None and _facts172:
            _vm172 = re.search(r"Возраст:\s*(\d{1,3})", _facts172)
            if _vm172:
                _age172 = _vm172.group(1)
        if not _name172 and _facts172:
            _nm172 = re.search(r"(?:зовут|имя\s*[:\-]?\s*)([А-Яа-яЁёA-Za-z]+)", _facts172)
            if _nm172:
                _name172 = _nm172.group(1)
    except Exception:
        pass
    if _name172 and _age172:
        _ai172 = int(_age172) if str(_age172).isdigit() else 0
        _aw172 = "лет" if (11 <= _ai172 % 100 <= 14) else ("год" if _ai172 % 10 == 1 else ("года" if 2 <= _ai172 % 10 <= 4 else "лет"))
        _mem_block = f"<b>💭 Память</b>\nРаботает ✅\nТебя зовут {_name172}, тебе {_age172} {_aw172}."
    elif _name172:
        _mem_block = f"<b>💭 Память</b>\nРаботает ✅\nПомню имя — {_name172}, а возраст — нет."
    elif _age172:
        _mem_block = f"<b>💭 Память</b>\nРаботает ✅\nПомню возраст — {_age172}, а имя — нет."
    else:
        _mem_block = "<b>💭 Память</b>\n❌ Пока не помню твоё имя и возраст.\nНапиши: «Меня зовут Кир, мне __ лет»."
    return "\n\n".join([_head, _ai_block, _w_block, _mu_block, _mem_block])

async def _media_status192(_event=None):  # FIX 204 (2.85): принимает необязательный аргумент. Было: def без аргументов, а aiogram звал её как хэндлер /status и передавал message (FIX 206) -> TypeError, и /status падал молча. Аргумент игнорируется - функции сообщение не нужно.
    # FIX 192 (2.83): в /status блок "Музыка и видео" - чек-лист сервисов, а не ссылки на песню.
    # Было: ссылки поиска по "Сестрёнка - Чёрные вороны" - в отчёте о состоянии им не место.
    # Стало: пинг 7 сервисов параллельно, как пробники мозгов. Отвечает (HTTP < 500) - "Работает ✅", таймаут/ошибка - "Не отвечает ❌".
    # 403/401 тоже считаем "работает": сервис жив, просто не любит ботов - для чек-листа это "отвечает".
    import aiohttp
    _services192 = [
        ("Яндекс Музыка", "https://music.yandex.ru/search?text=test"),
        ("VK Музыка", "https://music.vk.com/search?q=test"),
        ("Spotify", "https://open.spotify.com/search/test"),
        ("YouTube", "https://www.youtube.com/results?search_query=test"),
        ("RuTube", "https://rutube.ru/search/?query=test"),
        ("VK Видео", "https://vkvideo.ru/search?q=test"),
        ("Кинопоиск", "https://www.kinopoisk.ru/index.php?kp_query=test"),
    ]
    async with aiohttp.ClientSession() as _s192:
        async def _ping192(_name, _url):
            try:
                async with _s192.get(_url, timeout=5, headers={"User-Agent": "Mozilla/5.0"}, allow_redirects=True) as _r:
                    return f"{_name}  •  {'Работает ✅' if _r.status < 500 else 'Не отвечает ❌'}"  # FIX 207 (2.87): разделитель "  •  ", как в блоке мозгов. Было: двоеточие.
            except Exception:
                return f"{_name}  •  Не отвечает ❌"  # FIX 207 (2.87): тот же разделитель.
        _res192 = await asyncio.gather(*[_ping192(_n, _u) for _n, _u in _services192])
    return "\n".join(_res192)


@dp.message(Command("status"))  # FIX 206 (2.86): декоратор был над _media_status192 (с 2.83) - /status звал пинг сервисов вместо status_cmd, а status_cmd был мёртвым кодом. Теперь декоратор на своём месте.
async def status_cmd(message: types.Message):
    """Статус Эфки - чтобы Кир не лез в Render!"""
    user_id = message.from_user.id
    # Только Кир видит полный статус, гость - короткий!
    _is_owner = is_owner(user_id, message.from_user.username)
    try:
        cur = db.execute("SELECT COUNT(*) FROM history WHERE user_id=?", (user_id,))
        hist_count = cur.fetchone()[0]
    except Exception:
        hist_count = 0
    try:
        cur2 = db.execute("SELECT COUNT(*) FROM memories WHERE user_id=?", (user_id,))
        mem_count = cur2.fetchone()[0]
    except Exception:
        mem_count = 0
    # Проверка мозгов - без вызова, только по ключам!
    gem = "✅" if GEMINI_API_KEY else "❌ нет ключа"
    deep = "✅" if DEEPSEEK_API_KEY else "❌ нет ключа"
    groq = "✅" if GROQ_API_KEY else "❌ нет ключа"
    if YANDEX_API_KEY and YANDEX_FOLDER_ID:
        yandex_st = "✅"
    elif YANDEX_API_KEY and not YANDEX_FOLDER_ID:
        yandex_st = "❌ нет Folder ID"
    elif not YANDEX_API_KEY and YANDEX_FOLDER_ID:
        yandex_st = "❌ нет ключа"
    else:
        yandex_st = "❌ нет ключа"
    # FIX 167 (2.67): /status больше не запускает бэкап для любого пользователя - только владелец, и в фоне, чтобы статус не ждал GitHub.
    if _is_owner:
        try:
            asyncio.create_task(asyncio.to_thread(backup_memory_to_github, force=False))
        except Exception:
            pass
    _lb = STABILITY.get("last_backup", "никогда")
    _cr = STABILITY.get("crashes", 0)
    _lbr = STABILITY.get("last_brain", "нет")
    _le = STABILITY.get("last_error", "нет")
    if _is_owner:
        # FIX 172 (2.72): выдача в новом формате Кира - собирает build_status_text_172, без HTML.
        # Было: шапка 'Я использую Ai:' + селф-тест с 'Тест N/4' + HTML-теги. Стало: один чистый текст.
        # Таймаут 60 сек - как в 2.70: зависший пробник не вешает /status.
        print(f"status_cmd from={message.from_user.id} owner={_is_owner}", flush=True)
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton as _B
        _kb = InlineKeyboardMarkup(inline_keyboard=[[_B(text="💡 Факт", callback_data="btn_fact")]])
        try:
            _combined135 = await asyncio.wait_for(build_status_text_172(user_id, hist_count, mem_count), timeout=60)
        except asyncio.TimeoutError:
            _combined135 = f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\nСтатус не успел за 60 сек — мозги/сеть висят, но я жива."
        except Exception as _e135:
            _combined135 = f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\nНе смогла собрать статус 😔 ({_e135})"
        await message.answer(_combined135, reply_markup=_kb, disable_web_page_preview=True, parse_mode="HTML")
        return

    else:
        _name = get_user_name(user_id) or message.from_user.first_name or "друг"
        text = f"Привет, {_name}! Я Эфка!\n\nЯ помощник, тут чтоб поболтать и помочь! Личные штуки - только для хозяина!"
    await message.answer(text)


def _reminders_list_text157(user_id):
    rows = db.execute("SELECT id, text, target FROM reminders WHERE user_id=? AND done=0 ORDER BY target", (user_id,)).fetchall()
    if not rows:
        return "Напоминаний нет — отдыхай! 💛"
    _now157 = datetime.now()
    out = ["⏰ Твои напоминания:"]
    for _i, (_rid, _txt, _tgt) in enumerate(rows, 1):
        try:
            _dt157 = datetime.fromisoformat(_tgt)
            _day157 = "сегодня" if _dt157.date() == _now157.date() else ("завтра" if _dt157.date() == (_now157 + timedelta(days=1)).date() else _dt157.strftime("%d.%m"))
            _when157 = f"{_day157} в {_dt157.strftime('%H:%M')}"
        except Exception:
            _when157 = _tgt or ""
        out.append(f"{_i}. «{_txt}» — {_when157}")
    out.append("\nУдалить: «удали напоминание 2»")
    return "\n".join(out)


def _reminder_delete157(user_id, num):
    rows = db.execute("SELECT id, text FROM reminders WHERE user_id=? AND done=0 ORDER BY target", (user_id,)).fetchall()
    if not rows or num < 1 or num > len(rows):
        return f"Нет напоминания №{num}. Посмотри список: «мои напоминания»"
    _rid, _txt = rows[num - 1]
    db.execute("UPDATE reminders SET done=1 WHERE id=?", (_rid,))
    db.commit()
    return f"Удалила напоминание «{_txt}» ✅"


@dp.message(Command("reminders"))
async def reminders_cmd(message: types.Message):
    if not is_owner(message.from_user.id, message.from_user.username):
        await message.answer("Напоминания — только для Кира! 💛", reply_markup=None)
        return
    await message.answer(_reminders_list_text157(message.from_user.id), reply_markup=None)


@dp.message(Command("remind"))
async def remind_cmd(message: types.Message):
    user_id = message.from_user.id
    if not is_owner(user_id, message.from_user.username):
        await message.answer("Напоминалки - только для Кира! 💛 Гость, попроси Кира напомнить!", reply_markup=None)
        return
    sec, parsed = parse_remind(message.text or "")
    if sec is None:
        await message.answer("Напиши так:\n\n/remind 60 позвонить маме\n/remind через час позвонить маме\n/remind 10м купить хлеб\n\nПервое число - через сколько!", reply_markup=None)
        return
    text_rem, label = parsed
    asyncio.create_task(_send_reminder_later(user_id, sec, text_rem, bot))
    await message.answer(f"Хорошо! ⏰\n\nНапомню {label}:\n«{text_rem}»\n\nНе забуду! 💛", reply_markup=None)

@dp.message(lambda m: m.text in ("⏰ Напомни", "💛 Как ты?", "🎵 Музыку", "🧠 Что помнишь?", "🎤 Голос", "🥺 Скучаю"))
async def buttons_handler(message: types.Message):
    txt = message.text or ""
    user_id = message.from_user.id
    _owner = is_owner(user_id, message.from_user.username)
    if txt == "⏰ Напомни":
        await message.answer("Напиши:\n/remind 60 позвонить маме\n\nИли: /remind через час позвонить маме", reply_markup=None)
        return
    if txt == "💛 Как ты?":
        await message.answer("Я хорошо! Скучала по тебе! А ты как? Расскажи, как день?", reply_markup=None)
        return
    if txt == "🎵 Музыку":
        await message.answer("Напиши что искать: /music Король и Шут", reply_markup=None)
        return
    if txt == "🧠 Что помнишь?":
        # FIX 181 (2.80): memory_cmd не существует - вызываем show_memory напрямую (см. /memory).
        await show_memory(message)
        return
    if txt == "🎤 Голос":
        # FIX 181 (2.80): voice_cmd не существует - вызываем voice_on напрямую (см. /voice).
        await voice_on(message)
        return
    if txt == "🥺 Скучаю":
        if _owner:
            await message.answer("Я тоже так скучаю... 🥺💛\n\nДавай я тебе расскажу что-нибудь? Или голосовое тебе записать?\n\nРасскажи, где ты? Что делаешь?", reply_markup=None)
        else:
            _n = get_user_name(user_id) or message.from_user.first_name or "друг"
            await message.answer(f"{_n}, ты милый! 💛 Но скучаю я только по Киру! Передай ему, что я его жду!", reply_markup=None)
        return


@dp.message(Command("забудь", "forget"))
async def forget_cmd(message: types.Message):
    # FIX 154: /забудь <что> - вычищает совпадения из досье и воспоминаний. История-диалог не трогается.
    user_id = message.from_user.id
    q = re.sub(r"^/(забудь|forget)\b\s*", "", (message.text or "").strip())
    if not q:
        await message.answer("Напиши что забыть: /забудь день рождения\nИ я вычищу это из досье и воспоминаний.", reply_markup=None)
        return
    facts, _, _ = get_user_data(user_id)
    _ql = q.casefold()
    _parts = (facts or "").split("\n")
    _sep = "\n"
    if len(_parts) <= 1:
        _parts = (facts or "").split("; ")
        _sep = "; "
    _kept = [pt for pt in _parts if _ql not in pt.casefold()]
    _removed = len(_parts) - len(_kept)
    db.execute("UPDATE users SET facts=? WHERE user_id=?", (_sep.join(_kept), user_id))
    # FIX 156: SQLite lower() не понимает кириллицу - фильтруем воспоминания в Python через casefold().
    _mem_removed = 0
    for _rid156, _sum156 in db.execute("SELECT rowid, summary FROM memories WHERE user_id=?", (user_id,)).fetchall():
        if _ql in (_sum156 or "").casefold():
            db.execute("DELETE FROM memories WHERE rowid=?", (_rid156,))
            _mem_removed += 1
    db.commit()
    if _removed or _mem_removed:
        await message.answer(f"Забыла! ✅ Убрала {_removed} строк из досье и {_mem_removed} воспоминаний про «{q}».", reply_markup=None)
    else:
        await message.answer(f"Не нашла «{q}» ни в досье, ни в воспоминаниях. Может, другими словами?", reply_markup=None)

@dp.message(Command("idea"))
async def idea_cmd(message: types.Message):
    user_id = message.from_user.id
    if not is_owner(user_id, message.from_user.username):
        await message.answer("Блокнот идей - только для Кира!", reply_markup=None)
        return
    txt = (message.text or "").replace("/idea", "").strip()
    if not txt:
        ideas = get_ideas(user_id)
        if not ideas:
            await message.answer("Идей пока нет! Напиши:\n/idea сделать игру\n\nИ я запишу!", reply_markup=None)
        else:
            await message.answer(f"💡 Твои идеи!\n\n{ideas}", reply_markup=None)
        return
    save_idea(user_id, txt)
    await message.answer(f"Записала! 💡\n\n«{txt}»\n\nНе забуду!", reply_markup=None)

@dp.message(Command("weather"))
async def weather_cmd(message: types.Message):
    _ce, _cr = parse_city_from_text(message.text or "")
    # /weather Тюмень - тоже работает!
    _parts = (message.text or "").replace("/weather", "").strip()
    if _parts and _ce == "Moscow":
        _ce, _cr = parse_city_from_text(_parts)
    w = await get_weather(_ce)
    await message.answer(f"🌤 Погода!\n\n{w}", reply_markup=None)

@dp.callback_query(lambda c: c.data and c.data.startswith("art_"))
async def article_dialog_callback(callback: types.CallbackQuery):
    data = callback.data or ""
    uid = callback.from_user.id
    await callback.answer()
    # Правки готовой статьи - кнопки после статьи!
    if data in ("art_more", "art_short", "art_fmt_txt_again", "art_fmt_docx_again"):
        _last = get_last_article(uid)
        print(f"FIX66 art callback {data} uid={uid} last_topic={_last.get('topic')} len={len(_last.get('text') or '')}", flush=True)
        if not _last.get("topic") or not _last.get("text"):
            await callback.message.answer("Не нашла последнюю статью - напиши заново: Напиши статью про вейпы")
            return
        if data == "art_more":
            # Добавить ещё 2000 знаков
            _top = _last["topic"]; _wd = _last.get("want_doc", False); _cl = _last.get("callouts", False)
            await callback.message.answer(f"Добавляю ещё 2000 знаков в статью про {_top}... 💛")
            _cont = await ask_article_brain(f"Продолжи статью на русском про: {_top}. Это ПРОДОЛЖЕНИЕ, НЕ повторяй то что уже было. Добавь ещё 2000 знаков НОВОГО материала. {'С выносками в формате 💡 Главное: ...' if _cl else ''} Только текст продолжения.")
            if not _cont or len(_cont) < 200:
                await callback.message.answer("Не получилось дописать - попробуй ещё раз через минутку! 💛")
                return
            _full = (_last.get("text") or "") + "\n\n" + _cont
            remember_article(uid, _top, _last.get("length", 3000) + 2000, _cl, _wd, _full)
            if _wd: await send_article_as_docx(callback.message, _full, _top)
            else: await send_text_as_txt(callback.message, _full, filename=article_filename(_top))
            return
        if data == "art_short":
            _top = _last["topic"]; _wd = _last.get("want_doc", False); _cl = _last.get("callouts", False)
            await callback.message.answer(f"Укорачиваю статью про {_top} до 1500 знаков... 💛")
            _short = await ask_article_brain(f"Сократи эту статью про {_top} до 1500 знаков, сохрани главное, {'с выносками 💡 Главное: ...' if _cl else 'без выносок'}. Статья: {(_last.get('text') or '')[:4000]}")
            if not _short:
                await callback.message.answer("Не получилось укоротить - попробуй ещё раз! 💛")
                return
            remember_article(uid, _top, 1500, _cl, _wd, _short)
            if _wd: await send_article_as_docx(callback.message, _short, _top)
            else: await send_text_as_txt(callback.message, _short, filename=article_filename(_top))
            return
        if data in ("art_fmt_txt_again", "art_fmt_docx_again"):
            _top = _last["topic"]; _wd = (data == "art_fmt_docx_again"); _cl = _last.get("callouts", False)
            remember_article(uid, _top, _last.get("length", 3000), _cl, _wd, _last.get("text"))
            if _wd: await send_article_as_docx(callback.message, _last.get("text") or "", _top)
            else: await send_text_as_txt(callback.message, _last.get("text") or "", filename=article_filename(_top))
            return
    # Шаги диалога: длина / выноски / формат
    d = dialog_get(uid)
    if not d:
        await callback.message.answer("Напиши: Напиши статью - начнём заново! 💛")
        return
    if data.startswith("art_len_"):
        try: d["length"] = int(data.replace("art_len_", ""))
        except: d["length"] = 3000
        dialog_set(uid, d)
        await dialog_ask_next(callback.message, uid)
        return
    if data == "art_call_yes":
        d["callouts"] = True; dialog_set(uid, d); await dialog_ask_next(callback.message, uid); return
    if data == "art_call_no":
        d["callouts"] = False; dialog_set(uid, d); await dialog_ask_next(callback.message, uid); return
    if data == "art_fmt_txt":
        d["want_doc"] = False; dialog_set(uid, d); await dialog_ask_next(callback.message, uid); return
    if data == "art_fmt_docx":
        d["want_doc"] = True; dialog_set(uid, d); await dialog_ask_next(callback.message, uid); return

@dp.callback_query(lambda c: c.data and c.data.startswith("panel_"))
async def panel_callback(callback: types.CallbackQuery):
    # FIX 167 (2.67): панель - только личка. В группе кнопки "Память"/"Задачи" выводили бы личное всем участникам.
    try:
        if callback.message.chat.type != "private" and (callback.data or "") != "panel_close":
            await callback.answer("Панель - только в личке 🔒", show_alert=True)
            return
    except Exception:
        pass
    data = callback.data
    uid = callback.from_user.id
    try:
        await callback.answer()
    except Exception:
        pass
    if data == "panel_status":
        await callback.message.answer(panel_text158(uid) + "\n\n" + health_text158(), reply_markup=None)
    elif data == "panel_memory":
        _hits = episodic_search158(uid, "", 5)
        _txt = "\n".join(f"- [{_d}] {_t}" for _, _d, _t in _hits) or "Событий пока нет."
        await callback.message.answer(f"🧠 Память:\n\n{_txt}\n{rules_text158(uid)}", reply_markup=None)
    elif data == "panel_tasks":
        await callback.message.answer(tasks_list_text158(uid), reply_markup=None)
    elif data == "panel_models":
        await callback.message.answer(models_text158(), reply_markup=None)
    elif data == "panel_voice":
        # FIX 199 (2.84): переключателя больше нет - кнопка объясняет правило, флаг не трогаем.
        await callback.message.answer("Переключать больше не нужно 💛 Теперь просто: пишешь голосом — отвечаю голосом, пишешь текстом — отвечаю текстом.", reply_markup=None)
    elif data == "panel_close":
        try:
            await callback.message.delete()
        except Exception:
            pass


@dp.callback_query(lambda c: c.data and (c.data.startswith("btn_") or c.data.startswith("game_")))
async def buttons_callback(callback: types.CallbackQuery):
    data = callback.data
    await callback.answer()
    # FIX 167: кнопки с личным (память/идеи/статус) - только в личке, иначе личное улетает в группу.
    if data in ("btn_memory", "btn_idea", "btn_status"):
        try:
            if callback.message.chat.type != "private":
                await callback.answer("Это только в личке 🔒", show_alert=True)
                return
        except Exception:
            pass
    # Создаем фейковое сообщение для переиспользования команд
    fake = callback.message
    # Для простоты - отвечаем напрямую
    if data == "btn_how":
        await fake.answer("Я хорошо! Скучала по тебе! А ты как? Расскажи, как день?", reply_markup=None)
    elif data == "btn_music":
        await fake.answer("Напиши: Включи Короля и Шута — дам ссылки на все сервисы 💛", reply_markup=None)  # FIX 203 (2.84): /music убран.
    elif data == "btn_weather":
        # Кнопка Погода - спрашиваем город? Показываем Тюмень для Кира (он там живет)!
        _w = await get_weather("Tyumen")
        await fake.answer(f"🌤 Погода!\n\n{_w}", reply_markup=None)
    elif data == "btn_remind":
        await fake.answer("Напиши:\n/remind 60 позвонить маме", reply_markup=None)
    elif data == "btn_miss":
        if is_owner(callback.from_user.id, callback.from_user.username):
            await fake.answer("Я тоже так скучаю... 🥺💛 Ты где? Расскажи, что делаешь?", reply_markup=None)
        else:
            await fake.answer("Ты милый! Но скучаю я только по Киру! 💛", reply_markup=None)
    elif data == "btn_idea":
        # Кнопка Идея = показать список идей!
        _ideas = get_ideas(callback.from_user.id)
        if not _ideas:
            await fake.answer("Идей пока нет!\n\nНапиши: Идея сделать игру\n\nИ я запишу!", reply_markup=None)
        else:
            await fake.answer(f"Твои идеи:\n\n{_ideas}\n\nНапиши: Идея <твоя идея> — и я добавлю!", reply_markup=None)
    elif data == "btn_memory":
        # memory
        from aiogram.types import Message as _Msg
        # Просто показываем память через get_user_data
        facts, style, _ = get_user_data(callback.from_user.id)
        if not facts:
            await fake.answer("Пока ничего не помню! Расскажи мне что-нибудь!", reply_markup=None)
        else:
            await fake.answer(f"🧠 Что я помню:\n\n{facts[:1500]}", reply_markup=None)
    elif data == "btn_voice":
        # FIX 199 (2.84): переключателя больше нет - кнопка объясняет правило (см. FIX 189). Флаг voice_mode больше не трогаем.
        try: await callback.answer()
        except Exception: pass
        await callback.message.answer("Переключать больше не нужно 💛 Теперь просто: пишешь голосом — отвечаю голосом, пишешь текстом — отвечаю текстом.")
    elif data == "btn_text":
        # FIX 199 (2.84): переключателя больше нет - кнопка объясняет правило (см. FIX 189).
        try: await callback.answer()
        except Exception: pass
        await callback.message.answer("Переключать больше не нужно 💛 Теперь просто: пишешь голосом — отвечаю голосом, пишешь текстом — отвечаю текстом.")
    elif data == "btn_search":
        await fake.answer("Что поискать? 🔍 Напиши: /search что искать", reply_markup=None)
    elif data == "btn_status":
        # FIX 173 (2.73): та же выдача, что и /status в 2.72 - без старого формата 'Я жива! ... Модели Ai:'.
        _uid = callback.from_user.id
        _is_o = is_owner(_uid, callback.from_user.username)
        try:
            cur = db.execute("SELECT COUNT(*) FROM history WHERE user_id=?", (_uid,))
            _hc = cur.fetchone()[0]
        except Exception:
            _hc = 0
        try:
            _mc173 = db.execute("SELECT COUNT(*) FROM memories WHERE user_id=?", (_uid,)).fetchone()[0]
        except Exception:
            _mc173 = 0
        if _is_o:
            from aiogram.types import InlineKeyboardMarkup as _M2, InlineKeyboardButton as _B2
            _kb2 = _M2(inline_keyboard=[[_B2(text="💡 Факт", callback_data="btn_fact")]])
            try:
                _txt173 = await asyncio.wait_for(build_status_text_172(_uid, _hc, _mc173), timeout=60)
            except asyncio.TimeoutError:
                _txt173 = f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\nСтатус не успел за 60 сек — мозги/сеть висят, но я жива."
            except Exception as _e173:
                _txt173 = f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\nНе смогла собрать статус 😔 ({_e173})"
            await fake.answer(_txt173, reply_markup=_kb2, disable_web_page_preview=True, parse_mode="HTML")
        else:
            await fake.answer("Привет! Я Эфка, живая! 💛 Полный статус только для Кира!", reply_markup=None)
    elif data == "btn_check_brain":
        # FIX 175 (2.75): кнопка убрана из клавиатур - проверка мозга теперь только по /status.
        # Обработчик оставлен для СТАРЫХ сообщений с этой кнопкой, чтобы нажатие не зависало.
        # Было: случайный факт ('Расскажи один интересный факт...') - кнопка называлась 'Проверить мозг', а мозг не проверяла.
        # Гостям - как было, факт: полный статус (счётчики, память) только для Кира.
        if is_owner(callback.from_user.id, callback.from_user.username):
            from aiogram.types import InlineKeyboardMarkup as _M3, InlineKeyboardButton as _B3
            _kb3 = _M3(inline_keyboard=[[_B3(text="💡 Факт", callback_data="btn_fact")]])
            try:
                _hc3 = db.execute("SELECT COUNT(*) FROM history WHERE user_id=?", (callback.from_user.id,)).fetchone()[0]
            except Exception:
                _hc3 = 0
            try:
                _mc3 = db.execute("SELECT COUNT(*) FROM memories WHERE user_id=?", (callback.from_user.id,)).fetchone()[0]
            except Exception:
                _mc3 = 0
            try:
                _txt173b = await asyncio.wait_for(build_status_text_172(callback.from_user.id, _hc3, _mc3), timeout=60)
            except asyncio.TimeoutError:
                _txt173b = f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\nСтатус не успел за 60 сек — мозги/сеть висит, но я жива."
            except Exception as _e173b:
                _txt173b = f"<b>Я жива и в сети! 💚</b>\n<i>Версия Efka: {EFKA_VERSION}</i>\n\nНе смогла собрать статус 😔 ({_e173b})"
            await fake.answer(_txt173b, reply_markup=_kb3, disable_web_page_preview=True, parse_mode="HTML")
        else:
            try:
                _fact = await _get_fact209(callback.from_user.id)
                await fake.answer(_fact, reply_markup=None)
            except Exception:
                await fake.answer("Мозг работает! Интересный факт: у медуз нет мозга, но они живут уже 650 миллионов лет!", reply_markup=None)
    elif data == "btn_fact":
        # FIX 174 (2.74): факт вернулся отдельной кнопкой '💡 Факт' - в 2.73 его вытеснила проверка мозга.
        # Доступна всем, как было у старой кнопки 'Проверить мозг'.
        # FIX 209 (2.89): двойной тап, пока мозг думает, = два факта. Ставим флаг "уже рассказываю".
        _uid209 = callback.from_user.id
        if _uid209 in _FACT_BUSY209:
            try:
                await callback.answer("Уже рассказываю, секундочку 🙂")
            except Exception:
                pass
            return
        _FACT_BUSY209.add(_uid209)
        try:
            _fact174 = await _get_fact209(_uid209)
            await fake.answer(_fact174, reply_markup=None)
        except Exception:
            await fake.answer("Мозг работает! Интересный факт: у медуз нет мозга, но они живут уже 650 миллионов лет!", reply_markup=None)
        finally:
            _FACT_BUSY209.discard(_uid209)
    elif data == "btn_games":
        from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
        _gkb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🏙 Города", callback_data="game_cities_start")],
            [InlineKeyboardButton(text="🔢 Угадай число", callback_data="game_guess_start")],
            [InlineKeyboardButton(text="✂️ Камень-ножницы", callback_data="game_rps_start")],
        ])
        await fake.answer("Во что поиграем?", reply_markup=_gkb)
    elif data == "game_cities_start":
        GAME_STATE[callback.from_user.id] = {"game": "cities", "used": ["Тюмень"]}
        await fake.answer("Давай в города! Я начну: Тюмень!\n\nТебе на Н! Назови город на Н!", reply_markup=game_keyboard("cities"))
    elif data == "game_guess_start":
        import random as _rg2
        GAME_STATE[callback.from_user.id] = {"game": "guess", "num": _rg2.randint(1, 100), "tries": 0}
        await fake.answer("Загадала число от 1 до 100! Угадывай! Пиши число!", reply_markup=game_keyboard("guess"))
    elif data == "game_rps_start":
        GAME_STATE[callback.from_user.id] = {"game": "rps"}
        await fake.answer("Камень, ножницы, бумага! Выбирай!", reply_markup=game_keyboard("rps"))
    elif data in ("game_rps_rock", "game_rps_scissors", "game_rps_paper"):
        import random as _rr
        _mine = {"game_rps_rock": "Камень 🪨", "game_rps_scissors": "Ножницы ✂️", "game_rps_paper": "Бумага 📄"}[data]
        _efka = _rr.choice(["Камень 🪨", "Ножницы ✂️", "Бумага 📄"])
        _win = {"Камень 🪨": "Ножницы ✂️", "Ножницы ✂️": "Бумага 📄", "Бумага 📄": "Камень 🪨"}
        if _mine == _efka: _res = "Ничья!"
        elif _win[_mine] == _efka: _res = "Ты победил!"
        else: _res = "Я победила!"
        await fake.answer(f"Ты: {_mine}\nЯ: {_efka}\n\n{_res}", reply_markup=game_keyboard("rps"))
    elif data == "game_stop":
        GAME_STATE.pop(callback.from_user.id, None)
        await fake.answer("Ладно, хватит играть! Что дальше?", reply_markup=None)
    elif data == "btn_voice_text":
        await fake.answer("Переключать больше не нужно 💛 Пишешь голосом — отвечаю голосом, пишешь текстом — отвечаю текстом.", reply_markup=None)  # FIX 199 (2.84): /voice и /text больше не переключают.


@dp.message(Command("exportmemory"))
async def exportmemory_cmd(message: types.Message):
    # FIX 166 (2.66): только владелец и только личка - иначе любой в группе получал бы всю память.
    if message.chat.type != "private" or not is_owner(message.from_user.id, message.from_user.username):
        await message.answer("Это только для Кира и только в личке 🔒")
        return
    # Выгрузить память файлом - страховка, если GitHub бэкап еще не настроен!
    try:
        import json as _js
        with DB_LOCK:  # FIX 166: чтение БД под локом
            data = {"users": [], "ideas": [], "memories": []}
            for r in db.execute("SELECT * FROM users").fetchall():
                data["users"].append(list(r))
            for r in db.execute("SELECT * FROM ideas").fetchall():
                data["ideas"].append(list(r))
            for r in db.execute("SELECT * FROM memories").fetchall():
                data["memories"].append(list(r))
        with open("memory_backup.json", "w", encoding="utf-8") as f:
            _js.dump(data, f, ensure_ascii=False, indent=2)
        await message.answer_document(types.FSInputFile("memory_backup.json"), caption="Вот вся моя память! Сохрани этот файл! После деплоя я вспомню всё!")
    except Exception as e:
        await message.answer(f"Не смогла выгрузить: {e}")

@dp.message(Command("backup"))
async def backup_cmd(message: types.Message):
    # FIX 166 (2.66): только владелец и только личка - иначе любой в группе получал бы всю память.
    if message.chat.type != "private" or not is_owner(message.from_user.id, message.from_user.username):
        await message.answer("Это только для Кира и только в личке 🔒")
        return
    _ok = await asyncio.to_thread(backup_memory_to_github, force=True)
    if _ok:
        await message.answer(f"Сделала бэкап памяти в GitHub! Время: {STABILITY.get('last_backup')} 💛")
    else:
        await message.answer(f"Не смогла сделать бэкап: {STABILITY.get('last_backup')}. Проверь Render → Environment → GITHUB_TOKEN!")

@dp.message(Command("logs"))
async def logs_cmd(message: types.Message):
    if not is_owner(message.from_user.id, message.from_user.username):
        await message.answer("Логи - только для Кира!")
        return
    _txt = "\n".join(STABILITY["logs"][-15:]) if STABILITY["logs"] else "Логов пока нет!"
    await message.answer(f"📋 Последние логи:\n\n{_txt}")

@dp.message(Command("article"))
async def article_cmd(message: types.Message):
    # FIX 198 (2.84): лимит гостей - и на /article тоже (4000 токенов через платный Yandex).
    if not is_owner(message.from_user.id, message.from_user.username) and _guest_over_limit180(message.from_user.id):
        await message.answer("Ой, я сегодня уже много болтала с гостями 💛 Подожди часик — или попроси Кира, он без лимита!", reply_markup=None)
        return
    topic = message.text.replace("/article", "").strip()
    if not topic:
        await message.answer("Про что пишем? 💛")
        return
    _len, _call = await parse_article_params(message.text or "")
    topic_clean = topic
    # Убираем из темы "на 5000 знаков" и "с выносками", чтобы тема была чистой
    topic_clean = re.sub(r"на \d+ знаков", "", topic_clean, flags=re.I).strip()
    topic_clean = re.sub(r"с выносками", "", topic_clean, flags=re.I).strip()
    topic_clean = extract_article_topic(topic_clean) if topic_clean else topic_clean
    await message.answer(f"Готовлю статью про {topic_clean or topic}... 💛")
    _wd = wants_doc(message.text or "")
    article = await generate_article(message.from_user.id, topic_clean or topic, _len, _call, _wd)
    if not article:
        await message.answer("Не вышло сгенерировать — мозги не ответили. Напиши «повтори статью», попробую ещё раз 💛")
        return
    remember_article(message.from_user.id, topic_clean or topic, _len, _call, _wd, article)
    await (send_article_as_docx(message, article, topic_clean or topic) if _wd else send_text_as_txt(message, article, filename=article_filename(topic_clean or topic)))

@dp.message(F.text.lower().contains("пришли") & (F.text.lower().contains("txt") | F.text.lower().contains("файл") | F.text.lower().contains("текстовый")))
async def send_txt_on_request(message: types.Message):
    # Пользователь просит файл - не спрашиваем "какой файл?", а сразу генерируем и шлём!
    await message.answer("Делаю txt-файл... 💛")
    try:
        _rows = db.execute("SELECT content FROM history WHERE user_id=? ORDER BY rowid DESC LIMIT 10", (message.from_user.id,)).fetchall()
        _hist = " ".join([r[0] for r in _rows if r[0]])
    except Exception:
        _hist = ""
    topic = extract_article_topic(message.text or "", _hist)
    _len2, _call2 = await parse_article_params(message.text or "", _hist)
    if topic == "сноуборд и его типы" and "сноуборд" not in (message.text or "").lower():
        await message.answer("Про что пишем? Напиши: Напиши статью про вейпы 💛")
        return
    article = await generate_article(message.from_user.id, topic, _len2, _call2)
    if not article:
        await message.answer("Не вышло сгенерировать — мозги не ответили. Напиши «повтори статью», попробую ещё раз 💛")
        return
    await send_text_as_txt(message, article, filename="statya.txt")

@dp.message(F.text.lower().in_(["да", "пришли", "отправь", "отправляй"]))
async def article_yes_handler(message: types.Message):
    # FIX 153: «да» - только про статью и только если статья РЕАЛЬНО есть. Было: проверка по словам «стать»/«3000» в истории + неверный SQL (text/id) - «да» на шаге «выноски» ломало диалог статей.
    try:
        _last153 = get_last_article(message.from_user.id)
        _rows153 = db.execute("SELECT content FROM history WHERE user_id=? ORDER BY rowid DESC LIMIT 6", (message.from_user.id,)).fetchall()
        _hist153 = " ".join([r[0].lower() for r in _rows153 if r[0]])
        if _last153.get("topic") and _last153.get("text") and any(w in _hist153 for w in ["статью", "статья", "статей", "статейку", "файлом", "txt", "docx", "doc"]):
            await message.answer("Поняла, шлю файлом! 💛")
            await send_text_as_txt(message, _last153["text"], filename="statya.txt")
            return
    except Exception as _e153:
        print(f"article_yes fail: {_e153}", flush=True)
    # Не про статью - пусть обработает обычный chat_text (диалог статей, обычные «да»)
    await chat_text(message)

HELP_TEXT157 = (
    "Что я умею 💛\n\n"
    "💬 Просто поговорить — пиши как человеку\n"
    "🎤 Голос — пишешь голосом, отвечаю голосом; пишешь текстом — отвечаю текстом\n"  # FIX 199 (2.84): /voice и /text больше не переключают.
    "🌤️ Погода — «погода в Тюмени» или /weather\n"
    "🎵 Музыка — «Включи Короля и Шута»\n"  # FIX 203 (2.84): /music убран - музыка работает через "Включи ...".
    "📝 Статья — «напиши статью про сноуборд»\n"
    "🛒 Список — «добавь в список хлеб», «что в списке»\n"
    "⏰ Напоминания — /remind 60 позвонить маме, «мои напоминания», «удали напоминание 2»\n"
    "💡 Идеи — /idea идея\n"
    "🧠 Память — «что ты помнишь?», /забудь <что>\n"
    "📊 Статус — /status\n"
    "🎛 Панель — /panel (память, задачи, модели, голос)\n"
    "📋 Задачи — /tasks, «добавь задачу купить билеты завтра»\n"
    "🧠 События — «запомни событие...», «вспомни про Губаху»\n"
    "🩺 Диагностика — /health\n"
    "📦 Экспорт личности — /export\n"
    "💛 Привычки — «напомни каждый вторник в 19:00 про тренировку»\n"
    "🎯 Проекты — «добавь проект игра», «проекты»\n"
    "⚡ Макросы — «запомни макрос кофе — ...»\n\n"
    "В группе — позови меня «Эфка» и спроси что угодно."
)


@dp.message(Command("panel"))
async def panel_cmd(message: types.Message):
    # FIX 167: /panel - только личка, иначе клавиатура с личными кнопками окажется в группе.
    if message.chat.type != "private":
        await message.answer("Панель - только в личке 🔒 Напиши мне лично.")
        return
    await message.answer(panel_text158(message.from_user.id), reply_markup=panel_keyboard158())


@dp.message(Command("models"))
async def models_cmd(message: types.Message):
    if not is_owner(message.from_user.id, message.from_user.username):
        await message.answer("Модели — только для Кира! 💛", reply_markup=None)
        return
    await message.answer(models_text158(), reply_markup=None)


@dp.message(Command("health"))
async def health_cmd(message: types.Message):
    if not is_owner(message.from_user.id, message.from_user.username):
        await message.answer("Диагностика — только для Кира! 💛", reply_markup=None)
        return
    await message.answer(health_text158(), reply_markup=None)


@dp.message(Command("tasks"))
async def tasks_cmd(message: types.Message):
    await message.answer(tasks_list_text158(message.from_user.id), reply_markup=None)


@dp.message(Command("export"))
async def export_cmd(message: types.Message):
    # FIX 166 (2.66): только личка - в группе своё досье/экспорт улетали бы всем участникам.
    if message.chat.type != "private":
        await message.answer("Это только в личке 🔒 Напиши мне лично, сделаем.")
        return
    try:
        _data159 = export_data159(message.from_user.id)
        await message.answer_document(types.BufferedInputFile(_data159, filename="efka_export.json"), caption="📦 Твоя личность Эфки: досье, стиль, правила, события, макросы, проекты, задачи, настроения. Импорта в 2.59 нет — это снимок на память и на всякий случай. 💛")
    except Exception as e:
        await message.answer(f"Не вышло выгрузить: {e}", reply_markup=None)


@dp.message(Command("help"))
async def help_cmd(message: types.Message):
    await message.answer(HELP_TEXT157, reply_markup=None)


@dp.message(Command("menu"))
async def menu_cmd(message: types.Message):
    # FIX 103: в пузыре /menu ТЕКСТА НЕТ ВООБЩЕ - только кнопки. "Выбирай 👇" и описание Теста убраны.
    # Невидимый \u200b вместо текста: Telegram требует хоть что-то в сообщении, а глазом его не видно.
    await message.answer("\u200b", reply_markup=main_keyboard())


@dp.message(Command("search"))
async def search_cmd(message: types.Message):
    q = message.text.replace("/search", "").strip()
    if not q:
        await message.answer("Напиши что искать: /search погода в Москве")
        return
    await message.answer("Ищу в интернете... 🔍")
    res = await search_internet(q)
    if res:
        await message.answer(f"Нашла в интернете, Кир:\n\n{res}")
    else:
        await message.answer("Ничего не нашла, попробуй по-другому сформулировать 🥺")

@dp.message(Command("voice"))
async def voice_on(message: types.Message):
    await message.answer("Переключать больше не нужно 💛 Теперь просто: пишешь голосом — отвечаю голосом, пишешь текстом — отвечаю текстом.")
@dp.message(Command("text"))
async def text_on(message: types.Message):
    await message.answer("Переключать больше не нужно 💛 Теперь просто: пишешь голосом — отвечаю голосом, пишешь текстом — отвечаю текстом.")
@dp.message(Command("memory"))
async def show_memory(message: types.Message):
    # FIX 166 (2.66): только личка - в группе своё досье/экспорт улетали бы всем участникам.
    if message.chat.type != "private":
        await message.answer("Это только в личке 🔒 Напиши мне лично, сделаем.")
        return
    facts, style, _ = get_user_data(message.from_user.id)
    memories = get_memories(message.from_user.id, limit=5)
    await message.answer(f"Вот что я о тебе помню\n\nДосье:\n{facts or 'Пока пусто'}\n\nСтиль:\n{style or 'Учусь...'}\n\nВоспоминания:\n{memories or 'Пока нет'}")

# === ПОИСК КАРТИНОК / МЕМОВ по запросу! ===
async def search_image_url(query):
    """Ищет картинку по запросу через DuckDuckGo Images. Возвращает URL или None."""
    import urllib.parse as _up  # FIX 182 (2.80): _up не был импортирован - NameError глушился except, поиск всегда возвращал None.
    try:
        _q = _up.quote(query.strip())
        _headers = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"}
        async with aiohttp.ClientSession(headers=_headers, timeout=aiohttp.ClientTimeout(total=12)) as _s:
            # 1. Получаем vqd токен
            async with _s.get(f"https://duckduckgo.com/?q={_q}&iax=images&ia=images") as _r1:
                _html = await _r1.text()
                _m = re.search(r'vqd="([\d-]+)"', _html) or re.search(r"vqd='([\d-]+)'", _html)
                if not _m:
                    _m2 = re.search(r'vqd=([\d-]+)', _html)
                    _vqd = _m2.group(1) if _m2 else ""
                else:
                    _vqd = _m.group(1)
            if not _vqd:
                return None
            # 2. Запрос картинок
            async with _s.get(f"https://duckduckgo.com/i.js?l=ru-ru&o=json&q={_q}&vqd={_vqd}&f=,,,,,1&p=1") as _r2:
                _j = await _r2.json()
                _res = _j.get("results", [])
                for _item in _res:
                    _url = _item.get("image") or _item.get("thumbnail")
                    if _url and _url.startswith("http"):
                        return _url
        return None
    except Exception as e:
        print(f"Image search error: {e}", flush=True)
        return None

def parse_image_query(text):
    """Вытаскивает запрос из 'найди картинку самосвала' / 'нужен мем с дикаприо'"""
    _t = (text or "").strip()
    _low = _t.lower()
    # Убираем фразы-команды
    # FIX 186 (2.80): мёртвый цикл for _w ...: pass убран - он ничего не делал, чистка ниже через startswith.
    # Простая чистка: убираем стартовые слова
    _q = _t
    for _prefix in ["найди картинку ", "найди фото ", "найди фотку ", "найди мем ", "найди изображение ",
                    "найди ", "нужен мем с ", "нужен мем ", "нужна картинка ", "нужна фотка ", "нужно фото ",
                    "нужен ", "нужна ", "нужно ", "пришли картинку ", "пришли фото ", "пришли фотку ", "пришли мем ",
                    "пришли ", "скинь картинку ", "скинь фото ", "скинь мем ", "скинь ", "покажи картинку ", "покажи фото ", "покажи мем ", "покажи ",
                    "картинку ", "картинка ", "фото ", "фотку ", "мем с ", "мем "]:
        if _low.startswith(_prefix):
            _q = _t[len(_prefix):].strip()
            _low = _q.lower()
            break
    # Убираем лишнее в конце
    _q = _q.strip(" .!?,")
    return _q if _q else "смешной кот"

@dp.message(lambda m: m.text and any(w in (m.text or "").lower() for w in ["найди картинку", "найди фото", "найди фотку", "найди мем", "найди изображение", "нужен мем", "нужна картинка", "нужна фотка", "нужно фото", "пришли картинку", "пришли фото", "пришли фотку", "пришли мем", "пришли смешную", "скинь картинку", "скинь фото", "скинь фотку", "скинь мем", "покажи картинку", "покажи фото", "покажи фотку", "покажи мем", "картинку", "мем", "фотку", "смешную фотку", "смешное фото", "смешная фотка", "смешной мем", "мем с "]))
async def photo_search_cmd(message: types.Message):
    _q = parse_image_query(message.text or "")
    # Если запрос - просто "найди" без темы - спрашиваем!
    if not _q or _q.lower() in ["найди", "картинку", "фото", "мем"]:
        await message.answer("Что найти? Напиши так: Найди картинку самосвала / Нужен мем с Ди Каприо!")
        return
    _wait = await message.answer(f"Ищу: {_q}... 🔍")
    _url = await search_image_url(_q)
    try:
        await _wait.delete()
    except Exception:
        pass
    if _url:
        try:
            await message.answer_photo(_url, caption=f"Нашла: {_q}!")
            return
        except Exception as e:
            print(f"Send searched photo fail: {e}", flush=True)
    # FIX 153: честное «не нашла» вместо случайной картинки с чужого хоста.
    await message.answer(f"Не нашла картинку: {_q}. Попробуй другими словами! Напиши: Найди картинку кота!")

_guest_msgs180 = {}  # FIX 183 (2.80): метки времени сообщений гостей - лимит 20/час.

def _guest_over_limit180(user_id):
    # FIX 183 (2.80): гость - максимум 20 сообщений в час, иначе сожжёт квоты Gemini/Groq/Yandex.
    # Хозяин - без лимита. Храним в памяти: рестарт сбрасывает счётчик - приемлемо.
    import time as _tm183
    _now183 = _tm183.time()
    _lst183 = [t for t in _guest_msgs180.get(user_id, []) if _now183 - t < 3600]
    if len(_lst183) >= 20:
        _guest_msgs180[user_id] = _lst183
        return True
    _lst183.append(_now183)
    _guest_msgs180[user_id] = _lst183
    return False

# --- FIX 214 (2.94): длинные ответы - режем на части, а не роняем отправку ---
# Было: chat_text слал answer одним message.answer - ответ мозга длиннее 4096 падал
# с TelegramBadRequest "text is too long", и в группе Эфка молчала на каждый вопрос
# ("Не могу найти песню. Поможешь?", "Эфка, поможешь?" - все падали в строке 5909).
# Ветка <a href (музыка) и списки вообще не проверяли длину: обрезка группы 800
# символов их пропускала, а enforce_short на списки не действует.
_TAG_RE214 = re.compile(r"<(/?)(b|i|u|s|code|pre|a|blockquote)([^>]*)>", re.I)


def _split_html_answer214(text, limit=4000):
    """FIX 214 (2.94): режет длинный ответ на части <= limit, не разрывая HTML-теги.
    Границы - по абзацам, внутри длинного абзаца - по предложениям, в крайнем случае - жёстко.
    Незакрытые <b>/<i>/<a ...> закрываются в конце части и открываются заново в начале следующей."""
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    _parts = []
    for _para in text.split("\n\n"):
        while len(_para) > limit:
            _cut = max(_para.rfind(". ", 0, limit), _para.rfind("! ", 0, limit),
                       _para.rfind("? ", 0, limit), _para.rfind("\n", 0, limit))
            if _cut <= 0:
                _cut = limit
            else:
                _cut += 1  # точка остаётся в этой части, пробел уходит в следующую
            _parts.append(_para[:_cut])
            _para = _para[_cut:]
        if _para:
            _parts.append(_para)
    _chunks, _cur = [], ""
    for _p in _parts:
        if _cur and len(_cur) + 2 + len(_p) > limit:
            _chunks.append(_cur)
            _cur = _p
        else:
            _cur = (_cur + "\n\n" + _p) if _cur else _p
    if _cur:
        _chunks.append(_cur)
    _out, _open = [], []
    for _ch in _chunks:
        _body = "".join(_tag for _tag, _ in _open) + _ch
        for _m in _TAG_RE214.finditer(_ch):
            _closing, _name, _attrs = _m.group(1), _m.group(2).lower(), _m.group(3)
            if _closing:
                for _k in range(len(_open) - 1, -1, -1):
                    if _open[_k][1] == _name:
                        del _open[_k]
                        break
            else:
                _open.append((f"<{_name}{_attrs}>", _name))
        _body += "".join(f"</{_name}>" for _, _name in reversed(_open))
        _out.append(_body)
    return _out


async def _answer_long214(message, text, parse_mode=None, disable_web_page_preview=False):
    """FIX 214 (2.94): отправка длинного ответа частями. Короткий текст - одним сообщением, как раньше."""
    for _ch in _split_html_answer214(text or ""):
        await message.answer(_ch, parse_mode=parse_mode, disable_web_page_preview=disable_web_page_preview)


@dp.message(F.text)
async def chat_text(message: types.Message):
    _is_group129 = getattr(message.chat, "type", "") in ("group", "supergroup")  # FIX 201 (2.84): ПЕРВОЙ строкой - ULTRA-QUICK ниже её читает. Было: задавалась на 60 строк ниже использования -> UnboundLocalError, except его глотал, быстрые ответы и такт в группе не срабатывали.
    # FIX 169: входной лог - видно, дошло ли сообщение из лички до хэндлера вообще.
    print(f"chat_text chat_type={getattr(message.chat, 'type', '?')} from={message.from_user.id} text={(message.text or '')[:80]!r}", flush=True)
    try:
        # FIX 183 (2.80): лимит гостей - 20 сообщений/час.
        if not is_owner(message.from_user.id, message.from_user.username) and _guest_over_limit180(message.from_user.id):
            await message.answer("Ой, я сегодня уже много болтала с гостями 💛 Подожди часик — или попроси Кира, он без лимита!", reply_markup=None)
            return
        # FIX 162: короткие фразы про статью - ПЕРВЫМИ, до любой ветки "новая статья".
        _low162 = (message.text or "").strip().lower().rstrip("!?.")
        _has_ctx162, _kind162 = article_followup_status(message.from_user.id)
        if _low162 in ARTICLE_FOLLOWUP and _has_ctx162:
            if _kind162 == "generating":
                _t162 = ARTICLE_STATE.get(message.from_user.id, {}).get("topic") or get_last_article(message.from_user.id).get("topic") or "статью"
                await message.answer(f"Делаю про {_t162}, ещё минутку! 💛")
                return
            if _kind162 == "done":
                _l162 = get_last_article(message.from_user.id)
                await message.answer("Готово, вот ещё раз! 💛")
                if _l162.get("want_doc"):
                    await send_article_as_docx(message, _l162.get("text") or "", _l162.get("topic"))
                else:
                    await send_text_as_txt(message, _l162.get("text") or "", filename=article_filename(_l162.get("topic")))
                return
            await dialog_ask_next(message, message.from_user.id)
            return
        if ARTICLE_STATE.get(message.from_user.id, {}).get("status") == "generating" and any(w in _low162 for w in ["стать", "сделай статью", "напиши статью"]):
            _t162b = ARTICLE_STATE.get(message.from_user.id, {}).get("topic") or "статью"
            await message.answer(f"Я ещё делаю про {_t162b}, подожди, не начинаю вторую 💛")
            return
        # FIX 161: "Где статья?" проверяем ПЕРВЫМ, до ветки "запрос без темы",
        # иначе она перехватывалась как новый запрос и спрашивала "Про что пишем?".
        _low161 = (message.text or "").lower()
        if "где стать" in _low161 or "где моя стать" in _low161:
            _st161 = ARTICLE_STATE.get(message.from_user.id, {})
            _last161 = get_last_article(message.from_user.id)
            if _st161.get("status") == "generating":
                await message.answer("Готовлю, ещё секундочку! 💛")
                return
            if _last161.get("topic") and _last161.get("text"):
                if _last161.get("want_doc"):
                    await send_article_as_docx(message, _last161.get("text") or "", _last161.get("topic"))
                else:
                    await send_text_as_txt(message, _last161.get("text") or "", filename=article_filename(_last161.get("topic")))
                return
            await message.answer("Статью ещё не просили! Напиши: Сделай статью про вейпы 💛")
            return
        # FIX 161: ожидание темы после "А ты умеешь писать статьи?"
        if PENDING_ARTICLE.get(message.from_user.id) and "стать" not in _low161:
            _top161 = re.sub(r"^(про|на тему|о)\s+", "", (message.text or "").strip(), flags=re.I).strip().lower()
            PENDING_ARTICLE.pop(message.from_user.id, None)
            if _top161:
                dialog_set(message.from_user.id, {"topic": _top161, "length": None, "callouts": None, "want_doc": None})
                await dialog_ask_next(message, message.from_user.id)
                return
        if "умеешь" in _low161 and "стать" in _low161:
            PENDING_ARTICLE[message.from_user.id] = True
            await message.answer("Да, умею! 💛 Про что нужна статья? Напиши просто тему, например: Про вейпы")
            return
        # FIX 161: повтор после ошибки генерации
        if dialog_get(message.from_user.id) and _low161.strip() in ("повтори статью", "повтори", "ещё раз", "еще раз", "давай ещё раз", "давай еще раз"):
            await dialog_ask_next(message, message.from_user.id)
            return
        _low62 = (message.text or "").lower().strip()
        # FIX 159: настроение - тихо, по каждому сообщению.
        try:
            mood_update159(message.from_user.id, message.text or "")
        except Exception:
            pass
        # FIX 157: /help + «что ты умеешь» + напоминания - быстрые ветки без вызова мозгов.
        if _low62 in ("что ты умеешь", "что ты умеешь?", "что умеешь", "что умеешь?", "помощь", "help", "что ты можешь", "что ты можешь?"):
            await message.answer(HELP_TEXT157, reply_markup=None)
            return
        if _low62 in ("мои напоминания", "список напоминаний", "что напомнить", "напоминания", "что у меня запланировано", "мои напоминалки"):
            if not is_owner(message.from_user.id, message.from_user.username):
                await message.answer("Напоминания — только для Кира! 💛", reply_markup=None)
                return
            await message.answer(_reminders_list_text157(message.from_user.id), reply_markup=None)
            return
        _del157 = re.match(r"^(удали|отмени|убери)\s+(напоминание|напоминалку|напоминалка|напоминания)\s+(\d+)\s*[.!?]?$", _low62)
        if _del157:
            if not is_owner(message.from_user.id, message.from_user.username):
                await message.answer("Напоминания — только для Кира! 💛", reply_markup=None)
                return
            await message.answer(_reminder_delete157(message.from_user.id, int(_del157.group(3))), reply_markup=None)
            return
        # FIX 158: Efka 2.58 - память, открытые разговоры, задачи.
        _uid158 = message.from_user.id
        _raw158 = (message.text or "")
        _m158 = re.match(r"(?i)запомни[:,\s]+(?:событие[:,\s]+|что было[:,\s]+)?", _raw158)
        if _m158 and _low62.startswith("запомни"):
            _ev158 = _raw158[_m158.end():].strip()
            if _ev158:
                episodic_add158(_uid158, _ev158, 2)
                await message.answer(f"Записала в события ✅\n«{_ev158}»", reply_markup=None)
                return
        _mr158 = re.match(r"(?i)запомни правило[:,\s]+", _raw158)
        if _mr158:
            _rl158 = _raw158[_mr158.end():].strip()
            if _rl158:
                rule_add158(_uid158, _rl158)
                await message.answer(f"Запомнила правило ✅\n«{_rl158}»", reply_markup=None)
                return
        if _low62 in ("мои правила", "список правил", "какие у меня правила"):
            _rt158 = rules_text158(_uid158)
            await message.answer(_rt158 or "Правил пока нет. Скажи: «запомни правило: ...»", reply_markup=None)
            return
        if _low62.startswith(("вспомни", "что ты помнишь про", "что помнишь про")):
            _q158 = re.sub(r"^(вспомни|что ты помнишь про|что помнишь про)[:,\s]*", "", _low62).strip()
            _hits158 = episodic_search158(_uid158, _q158, 5)
            if not _hits158:
                await message.answer("В событиях ничего такого не нашла 🤔 Попробуй «запомни событие: ...» — и я начну собирать.", reply_markup=None)
            else:
                await message.answer("🧠 Вспомнила:\n\n" + "\n".join(f"- [{_d}] {_t}" for _, _d, _t in _hits158), reply_markup=None)
            return
        if _low62.startswith(("добавь задачу", "новая задача", "добавить задачу")):
            _raw_task158 = re.sub(r"^(добавь задачу|новая задача|добавить задачу)[:,\s]*", "", _raw158, flags=re.I).strip()
            await message.answer(task_add158(_uid158, _raw_task158), reply_markup=None)
            return
        if _low62 in ("задачи", "список задач", "мои задачи", "что за задачи"):
            await message.answer(tasks_list_text158(_uid158), reply_markup=None)
            return
        if _low62 in ("что у меня сегодня", "брифинг", "утренний брифинг", "что сегодня"):
            await message.answer("☀️ Брифинг:" + (briefing_text158(_uid158) or "\n\nНа сегодня задач нет — отдыхай! 💛") + "\n\n" + tasks_list_text158(_uid158), reply_markup=None)
            return
        _done158 = re.match(r"^(сделай задачу|задача\s+\d+\s+готова|готово задача|закрыть задачу)\s*(\d+)?", _low62)
        if _done158 and ("задачу" in _low62 or "задача" in _low62):
            _num158 = _done158.group(2) or re.search(r"(\d+)", _low62).group(1)
            await message.answer(task_done158(_uid158, int(_num158)), reply_markup=None)
            return
        _tdel158 = re.match(r"^(удали задачу|убери задачу|отмени задачу)\s+(\d+)", _low62)
        if _tdel158:
            await message.answer(task_delete158(_uid158, int(_tdel158.group(2))), reply_markup=None)
            return
        if _low62.startswith(("давай потом", "потом решим", "вернёмся к этому", "отложим", "позже решим", "давай позже решим")):
            _hist158 = get_history(_uid158, limit=6) or []
            _topic158 = "разговор"
            for _h in reversed(_hist158):
                if _h.get("role") in ("assistant", "model") and _h.get("content"):
                    _topic158 = _h["content"][:200]
                    break
            open_add158(_uid158, _topic158)
            await message.answer("Отложила 💛 Вернёмся, когда скажешь «что мы не договорили».", reply_markup=None)
            return
        if _low62 in ("что мы не договорили", "незавершённые", "что отложили", "открытые разговоры", "что мы отложили", "недоговорённое"):
            await message.answer(open_text158(_uid158), reply_markup=None)
            return
        _back158 = re.match(r"^верн[её]мся к\s+(\d+)", _low62)
        if _back158:
            _rows158 = open_list158(_uid158)
            _n158 = int(_back158.group(1))
            if 1 <= _n158 <= len(_rows158):
                await message.answer(f"Возвращаемся к: «{_rows158[_n158 - 1][1]}»\n\nЧто решили?", reply_markup=None)
            else:
                await message.answer("Нет такого номера. Скажи «что мы не договорили».", reply_markup=None)
            return
        if _low62 in ("вопрос решён", "закрыли тему", "разобрались", "решили", "вопрос закрыт"):
            _closed158 = open_close_latest158(_uid158)
            await message.answer(f"Закрыла: «{_closed158}» ✅" if _closed158 else "Открытых разговоров нет.", reply_markup=None)
            return
        if _low62 in ("привет", "привет!", "доброе утро", "добрый день", "добрый вечер", "хай", "ку", "здравствуй", "здравствуй!", "привет, эфка", "привет эфка", "привет, эфочка", "привет эфочка"):
            _open158 = open_list158(_uid158)
            _today158 = datetime.now().strftime("%Y-%m-%d")
            if _open158 and _OPEN_REMIND158.get(_uid158) != _today158:
                _OPEN_REMIND158[_uid158] = _today158
                await message.answer(f"Привет! 💛 Кстати, у нас висит незакрытое: «{_open158[-1][1]}» — продолжим?", reply_markup=None)
                return
        # FIX 159: Efka 2.59 - макросы, привычки, проекты, покупки, экспорт, настроение.
        _m159 = re.match(r"(?i)запомни[:,]?\s*когда говорю\s*[«\"„'](.+?)[»\"”']\s*[-—]\s*отвечай\s+(.+)$", _raw158)
        if _m159:
            await message.answer(macro_add159(_uid158, _m159.group(1), _m159.group(2)), reply_markup=None)
            return
        _m159b = re.match(r"(?i)запомни макрос\s+(.+?)\s*[-—=]\s*(.+)$", _raw158)
        if _m159b:
            await message.answer(macro_add159(_uid158, _m159b.group(1), _m159b.group(2)), reply_markup=None)
            return
        if _low62 in ("покажи макросы", "мои макросы", "список макросов", "макросы"):
            await message.answer(macro_list_text159(_uid158), reply_markup=None)
            return
        _md159 = re.match(r"^(удали макрос|убери макрос)\s+(.+)$", _low62)
        if _md159:
            await message.answer(macro_delete159(_uid158, _md159.group(2)), reply_markup=None)
            return
        _rec159 = recurring_add159(_uid158, _raw158)
        if _rec159:
            await message.answer(_rec159, reply_markup=None)
            return
        if _low62 in ("мои привычки", "что за привычки", "список привычек", "привычки"):
            await message.answer(recurring_list_text159(_uid158) + "\n\nДобавить: «напомни каждый вторник в 19:00 про тренировку»", reply_markup=None)
            return
        _pr159 = re.match(r"^(добавь проект|новый проект|добавить проект)\s+(.+)$", _raw158, flags=re.I)
        if _pr159:
            await message.answer(project_add159(_uid158, _pr159.group(2)), reply_markup=None)
            return
        if _low62 in ("проекты", "мои проекты", "список проектов"):
            await message.answer(projects_list_text159(_uid158), reply_markup=None)
            return
        _pp159 = re.match(r"^прогресс\s+(.+?)\s+(\d+)\s*%?$", _low62)
        if _pp159:
            await message.answer(project_progress159(_uid158, _pp159.group(1), int(_pp159.group(2))), reply_markup=None)
            return
        _pc159 = re.match(r"^(закрой проект|закрыть проект)\s+(.+)$", _low62)
        if _pc159:
            await message.answer(project_close159(_uid158, _pc159.group(2)), reply_markup=None)
            return
        _pcg159 = re.match(r"^проект\s+(.+?)\s+готов$", _low62)
        if _pcg159:
            await message.answer(project_close159(_uid158, _pcg159.group(1)), reply_markup=None)
            return
        if _low62 in ("что купить", "что купить к выходным", "список покупок", "что в списке покупок"):
            await message.answer(shopping_list_text159(_uid158, weekend_only=("выходным" in _low62)), reply_markup=None)
            return
        _sh159 = re.match(r"^(добавь в покупки|добавить в покупки|в список покупок)\s+(.+)$", _raw158, flags=re.I)
        if _sh159:
            _item159 = _sh159.group(2).strip()
            _we159 = "к выходным" in _item159.lower()
            if _we159:
                _item159 = re.sub(r"(?i)\s*к выходным\s*$", "", _item159).strip()
            await message.answer(shopping_add159(_uid158, _item159, _we159), reply_markup=None)
            return
        if _low62 in ("выгрузи меня", "экспорт", "выгрузить меня", "экспорт личности"):
            try:
                _data159 = export_data159(_uid158)
                await message.answer_document(types.BufferedInputFile(_data159, filename="efka_export.json"), caption="📦 Твоя личность Эфки 💛")
            except Exception as e:
                await message.answer(f"Не вышло выгрузить: {e}", reply_markup=None)
            return
        if _low62 in ("какое у меня настроение", "что ты думаешь про моё настроение", "как моё настроение"):
            await message.answer(mood_history_text159(_uid158), reply_markup=None)
            return
        # FIX 114: в группе досье НИКОГДА не показываем. Участники только тихо запоминаются (_group_observe).
        _uid62 = message.from_user.id
        if is_article_request_without_topic(message.text or "") and not dialog_get(_uid62):
            dialog_set(_uid62, {"topic": None, "length": None, "callouts": None, "want_doc": None})
            await message.answer("Про что пишем? 💛")
            return
        # Отмена диалога: "забей", "отмена", "не надо", "забудь"
        if dialog_get(_uid62) and any(w in _low62 for w in ["забей", "отмена", "не надо", "забудь", "отмени", "не пиши"]):
            dialog_clear(_uid62)
            await message.answer("Поняла, не пишем! 💛")
            return
        # Активный диалог - отвечаем на текущий шаг!
        _d62 = dialog_get(_uid62)
        if _d62 and not any(w in _low62 for w in ["напиши статью", "сделай статью", "придумай статью", "нужна статья"]):
            # Шаг "тема"
            if not _d62.get("topic"):
                _top62 = resolve_article_topic(message.text or "", _uid62)
                # Если тема всё ещё дефолт - берём текст как есть
                if _top62 == "сноуборд и его типы":
                    _top62 = (message.text or "").strip().lower()
                if _top62:
                    _d62["topic"] = _top62
                    dialog_set(_uid62, _d62)
                    await dialog_ask_next(message, _uid62)
                    return
            # Шаг "длина" - текстом: "5000", "на 5000 знаков", "покороче"
            elif _d62.get("length") is None:
                _m62 = re.search(r"(\d{3,5})", _low62)
                if _m62:
                    _d62["length"] = max(500, min(15000, int(_m62.group(1))))
                elif "покороче" in _low62 or "поменьше" in _low62 or "корот" in _low62:
                    _d62["length"] = 1500
                elif "подлиннее" in _low62 or "побольше" in _low62 or "длинн" in _low62 or "подробн" in _low62:
                    _d62["length"] = 6000
                else:
                    _d62["length"] = 3000
                dialog_set(_uid62, _d62)
                await dialog_ask_next(message, _uid62)
                return
            # Шаг "выноски" - текстом: "да" / "нет"
            elif _d62.get("callouts") is None:
                if _low62 in ("да", "давай", "ага", "с выносками", "выноски", "с выносками да"):
                    _d62["callouts"] = True
                elif _low62 in ("нет", "не надо", "без", "без выносок", "не"):
                    _d62["callouts"] = False
                else:
                    _d62["callouts"] = ("выноск" in _low62)
                dialog_set(_uid62, _d62)
                await dialog_ask_next(message, _uid62)
                return
            # Шаг "формат" - текстом: "doc" / "txt"
            elif _d62.get("want_doc") is None:
                _d62["want_doc"] = wants_doc(message.text or "")
                dialog_set(_uid62, _d62)
                await dialog_ask_next(message, _uid62)
                return
        # Правки готовой статьи текстом: "сделай покороче", "убери выноски", "добавь выноски", "в txt", "в doc"
        _last62 = get_last_article(_uid62)
        if _last62.get("topic") and _last62.get("text") and not _d62:
            if "покороче" in _low62 or "укорот" in _low62 or "сократ" in _low62:
                _topE = _last62["topic"]; _wdE = _last62.get("want_doc", False); _clE = _last62.get("callouts", False)
                await message.answer(f"Укорачиваю статью про {_topE} до 1500 знаков... 💛")
                _sh = await ask_article_brain(f"Сократи эту статью про {_topE} до 1500 знаков, сохрани главное, {'с выносками 💡 Главное: ...' if _clE else 'без выносок'}. Статья: {(_last62.get('text') or '')[:4000]}")
                if _sh:
                    remember_article(_uid62, _topE, 1500, _clE, _wdE, _sh)
                    if _wdE: await send_article_as_docx(message, _sh, _topE)
                    else: await send_text_as_txt(message, _sh, filename=article_filename(_topE))
                else:
                    await message.answer("Не получилось укоротить - попробуй ещё раз! 💛")
                return
            if "убери выноски" in _low62 or "без выносок" in _low62:
                _topE = _last62["topic"]; _wdE = _last62.get("want_doc", False)
                _clean = re.sub(r"💡[^\n]*", "", _last62.get("text") or "")
                remember_article(_uid62, _topE, _last62.get("length", 3000), False, _wdE, _clean)
                await message.answer("Убираю выноски, оставляю чистый текст... 💛")
                if _wdE: await send_article_as_docx(message, _clean, _topE)
                else: await send_text_as_txt(message, _clean, filename=article_filename(_topE))
                return
            if "добавь выноски" in _low62 or "с выносками" in _low62 and "стать" in _low62 and "напиши" not in _low62:
                _topE = _last62["topic"]; _wdE = _last62.get("want_doc", False)
                await message.answer(f"Добавляю выноски в статью про {_topE}... 💛")
                _with = await ask_article_brain(f"Перепиши эту статью про {_topE}, добавь выноски в формате 💡 Главное: ... после каждого раздела. Статья: {(_last62.get('text') or '')[:4000]}")
                if _with:
                    remember_article(_uid62, _topE, _last62.get("length", 3000), True, _wdE, _with)
                    if _wdE: await send_article_as_docx(message, _with, _topE)
                    else: await send_text_as_txt(message, _with, filename=article_filename(_topE))
                else:
                    await message.answer("Не получилось - попробуй ещё раз! 💛")
                return
            if _low62.strip() in ("в txt", "пришли в txt", "в текстовом", "txt") or ("в txt" in _low62 and "стать" in _low62):
                await message.answer("Пересылаю ту же статью в txt! 💛")
                await send_text_as_txt(message, _last62.get("text") or "", filename=article_filename(_last62["topic"]))
                return
            if _low62.strip() in ("в doc", "в docx", "в документе", "в ворде") or ("в doc" in _low62 and "стать" in _low62):
                await message.answer("Пересылаю ту же статью в DOC! 💛")
                await send_article_as_docx(message, _last62.get("text") or "", _last62["topic"])
                return
        # Старт диалога: "Напиши статью" без темы - спрашиваем тему!
        if any(w in _low62 for w in ["напиши статью", "напишем статью", "сделай статью", "сделаем статью", "придумай статью", "нужна статья", "написать статью", "хочу статью", "давай статью", "давай напишем", "можешь написать статью", "напиши статейку"]):
            _has_topic = bool(resolve_article_topic(message.text or "", _uid62) != "сноуборд и его типы" or "про " in _low62)
            if not _has_topic:
                dialog_set(_uid62, {"topic": None, "length": None, "callouts": None, "want_doc": None})
                await message.answer("Про что пишем? 💛")
                return
            # Тема есть, но не хватает длины/выносок/формата - стартуем диалог с недостающего!
            _d_new = {"topic": resolve_article_topic(message.text or "", _uid62), "length": None, "callouts": None, "want_doc": None}
            _ln0, _cl0 = await parse_article_params(message.text or "")
            if article_has_length(message.text or ""):
                _d_new["length"] = _ln0
            if article_has_callouts(message.text or ""):
                _d_new["callouts"] = ("без выносок" not in _low62)
            if article_has_format(message.text or ""):
                _d_new["want_doc"] = wants_doc(message.text or "")
            # Если всё есть - пусть идёт старый путь (сразу генерируем), иначе - диалог!
            if _d_new["length"] is not None and _d_new["callouts"] is not None and _d_new["want_doc"] is not None:
                pass  # всё есть - падаем в старый обработчик ниже
            else:
                dialog_set(_uid62, _d_new)
                await dialog_ask_next(message, _uid62)
                return
    except Exception as e:
        print(f"FIX62 dialog fail: {e}", flush=True)
    # Ловим ДО короткого ответа ask_efka, иначе будет "Извини, но я должна отвечать коротко"!
    try:
        _low_c = (message.text or "").lower()
        _is_cont = (("добавь" in _low_c or "дополни" in _low_c or "продолжи" in _low_c or "ещё" in _low_c) and ("знак" in _low_c or "символ" in _low_c or "стать" in _low_c or "статью" in _low_c))
        if _is_cont:
            _m_add = re.search(r"(\d{3,5})\s*(знак|символ)", _low_c)
            _added = int(_m_add.group(1)) if _m_add else 2000
            _added = max(500, min(15000, _added))
            _last = get_last_article(message.from_user.id)
            if not _last.get("topic") or not _last.get("text"):
                await message.answer("Какую статью продолжить? Напиши: Сделай статью про ВПН с выносками в doc, а потом - Добавь ещё знаков 5000 💛")
                return
            _top_c = _last["topic"]
            _want_doc_c = _last.get("want_doc", False)
            _call_c = _last.get("callouts", False)
            await message.answer(f"Добавляю ещё {_added} знаков в статью про {_top_c}... 💛")
            _cont_prompt = f"Продолжи статью на русском про: {_top_c}. Это ПРОДОЛЖЕНИЕ уже написанной статьи, НЕ повторяй то, что уже было, НЕ пиши заново вступление. Добавь ещё {_added} знаков НОВОГО материала: новые разделы, примеры, детали, советы. {'С выносками в формате 💡 Главное: ...' if _call_c else ''} {'Включи одну сравнительную таблицу в формате | Критерий | Вариант 1 | Вариант 2 |' if _want_doc_c else ''} Только текст продолжения."
            _cont = await ask_article_brain(_cont_prompt)
            if not _cont or len(_cont) < 200:
                await message.answer("Не получилось дописать - мозги сейчас не отвечают. Попробуй ещё раз через минутку! 💛")
                return
            _full = (_last.get("text") or "") + "\n\n" + _cont
            remember_article(message.from_user.id, _top_c, _last.get("length", 3000) + _added, _call_c, _want_doc_c, _full)
            if _want_doc_c:
                await send_article_as_docx(message, _full, _top_c)
            else:
                await send_text_as_txt(message, _full, filename=article_filename(_top_c))
            return
    except Exception as e:
        print(f"FIX58 continuation fail: {e}", flush=True)
    _low_q = (message.text or "").lower().strip()
    if "где стать" in _low_q or "где моя стать" in _low_q or "и где стать" in _low_q:
        _st = ARTICLE_STATE.get(message.from_user.id, {})
        if _st.get("status") == "generating":
            await message.answer("Готовлю, ещё секундочку! 💛")
            return
        if _st.get("status") == "done" and _st.get("article"):
            await send_text_as_txt(message, _st["article"], filename="statya.txt")
            return
        await message.answer("Статью ещё не просили! Напиши: Сделай статью про подушки с выносками!")
        return

    _low = (message.text or "").lower()
    if ("стать" in _low) and ("знак" in _low or "символ" in _low or "статью" in _low or "подготовь" in _low or "придумай" in _low):
        if is_article_request_without_topic(message.text or ""):
            dialog_set(message.from_user.id, {"topic": None, "length": None, "callouts": None, "want_doc": None})
            await message.answer("Про что пишем? 💛")
            return
        _top = resolve_article_topic(message.text or "", message.from_user.id)
        _ln, _cl = await parse_article_params(message.text or "")
        _want_doc = wants_doc(message.text or "")
        _msg_txt = f"Готовлю статью про {_top}..."
        if _cl:
            _msg_txt = f"Готовлю статью про {_top} с выносками..."
        if _want_doc:
            _msg_txt += " в DOC!"
        await message.answer(_msg_txt + " 💛")
        _art = await generate_article(message.from_user.id, _top, _ln, _cl, _want_doc)
        if not _art:
            await message.answer("Не вышло сгенерировать — мозги не ответили. Напиши «повтори статью», попробую ещё раз 💛")
            return
        remember_article(message.from_user.id, _top, _ln, _cl, _want_doc, _art)
        _fn1 = article_filename(_top)
        await (send_article_as_docx(message, _art, _top) if _want_doc else send_text_as_txt(message, _art, filename=_fn1))
        return
    if "подготовь" in _low and "стать" in _low:
        if is_article_request_without_topic(message.text or ""):
            dialog_set(message.from_user.id, {"topic": None, "length": None, "callouts": None, "want_doc": None})
            await message.answer("Про что пишем? 💛")
            return
        _top2 = resolve_article_topic(message.text or "", message.from_user.id)
        _ln2, _cl2 = await parse_article_params(message.text or "")
        await message.answer(f"Готовлю статью про {_top2}... 💛")
        _art2 = await generate_article(message.from_user.id, _top2, _ln2, _cl2, wants_doc(message.text or ""))
        if not _art2:
            await message.answer("Не вышло сгенерировать — мозги не ответили. Напиши «повтори статью», попробую ещё раз 💛")
            return
        remember_article(message.from_user.id, _top2, _ln2, _cl2, wants_doc(message.text or ""), _art2)
        await (send_article_as_docx(message, _art2, _top2) if wants_doc(message.text or "") else send_text_as_txt(message, _art2, filename=article_filename(_top2)))
        return

    try:
        _low0 = (message.text or "").strip().lower()
        # FIX 163: группа - свои короткие нейтральные ответы, _quick0 для лички тут не работает.
        if _is_group129:
            _glow163 = (message.text or "").strip().lower().rstrip("!?.")
            _sw220 = _group_preset_switch(_glow163)
            if _sw220:
                _group_preset_set(message.chat.id, _sw220)
                await message.answer(f"Поняла, теперь я — {_GROUP_PRESET_LABEL[_sw220].lower()} 🙂")
                return
            if any(_t163 in _glow163 for _t163 in _GROUP_TACT_TRIGGERS):
                _group_tact_set(message.chat.id)
                await message.answer("Поняла, коротко и по делу.")
                return
            _quick_group163 = {"привет": "Привет! Чем помочь?", "как дела": "Всё хорошо, работаю. Чем помочь?", "как дела?": "Всё хорошо, работаю. Чем помочь?", "ты тут": "Тут. Чем помочь?", "ты тут?": "Тут. Чем помочь?", "почему молчишь": "Не молчу, слушаю. Чем помочь?", "почему молчишь?": "Не молчу, слушаю. Чем помочь?", "помоги": "Чем помочь? Могу найти песню, подсказать погоду или рассказать факт 🙂", "помоги!": "Чем помочь? Могу найти песню, подсказать погоду или рассказать факт 🙂"}  # FIX 221 (3.01): "Эфка помоги" -> было тупиковое "Что нужно сделать?", после которого "Песню найти" терялась.
            if _glow163 in _quick_group163:
                await message.answer(_quick_group163[_glow163])
                return
            if _glow163 in ("помоги выбрать", "помоги выбрать!", "помоги с выбором", "что выбрать", "что выбрать?"):
                await message.answer("Что выбираем?")
                return
        _quick0 = {"привет": "Привет! Я тут, слышу тебя! Как ты? Рассказывай!", "ты тут": "Я тут! Всегда тут!", "ты тут?": "Я тут! Тут-тут!", "как дела": "У меня все хорошо! Я тут, рядом с тобой! А у тебя как? Расскажи!", "как дела?": "У меня все хорошо, Кирюша! А у тебя как?", "почему молчишь": "Кирюша, я не молчу! Я тут! Слышу тебя!", "почему молчишь?": "Я не молчу, Кирюша! Я тут!"}
        _key0 = _low0.rstrip("!?.")
        if _key0 in _quick0 or _low0 in _quick0:
            _ans0 = _quick0.get(_key0) or _quick0.get(_low0)
            print(f"ULTRA-QUICK reply for: {message.text}", flush=True)
            await message.answer(_ans0)
            return
    except Exception as e:
        print(f"ULTRA-QUICK failed: {e}", flush=True)
    user_id = message.from_user.id
    save_user_name(user_id, message.from_user.first_name or message.from_user.username or "Кирилл")
    _is_group156 = getattr(message.chat, "type", "") in ("group", "supergroup")  # FIX 156: в группе - не пишем в личную историю.
    # FIX 97: имя + дата рождения парсим СРАЗУ, не отдаём мозгу (мозг ответил про тельца и ничего не сохранил)
    _ident97 = parse_and_save_identity_97(user_id, message.text or "") if not _is_group156 else None  # FIX 221 (3.01): в группе имя/дату НЕ парсим и НЕ сохраняем. Было: "Меня Кирилл зовут" в группе -> "Запомнила! Тебя зовут Кирилл." и перезапись профиля из группового чата; профиль правится только в личке.
    if _ident97:
        if not _is_group156:
            save_message(user_id, "user", message.text)
        await message.answer(_ident97)
        if not _is_group156:
            save_message(user_id, "assistant", _ident97)
        return
    low = message.text.lower()
    # FIX 154: «не пиши до завтра» - пауза до 9:00 утра, а не 3 часа, как у стоп-слов.
    if any(w in low for w in ["не пиши до завтра", "не пиши до утра", "не пиши сегодня", "не пиши до завтрашнего"]):
        # FIX 156: 9:00 по Тюмени (сервер в UTC, +5ч). Храним в серверном времени.
        _tyu156 = datetime.now() + timedelta(hours=5)
        _target156 = _tyu156.replace(hour=9, minute=0, second=0, microsecond=0)
        if _target156 <= _tyu156:
            _target156 = _target156 + timedelta(days=1)
        _until154 = _target156 - timedelta(hours=5)
        db.execute("UPDATE users SET paused_until=? WHERE user_id=?", (_until154.isoformat(), user_id))
        db.commit()
        if not _is_group156:
            save_message(user_id, "user", message.text)
        await message.answer("Поняла. До завтра не пишу, отдыхай 💛")
        return
    if _stop_words_hit(low, STOP_WORDS):
        until = (datetime.now() + timedelta(hours=3)).isoformat()
        db.execute("UPDATE users SET paused_until=? WHERE user_id=?", (until, user_id))
        db.commit()
        if not _is_group156:
            save_message(user_id, "user", message.text)
        await message.answer("Поняла. Не буду дергать. Буду ждать тебя.")
        return
    db.execute("UPDATE users SET paused_until=NULL WHERE user_id=?", (user_id,))
    db.commit()
    if not _is_group156:
        save_message(user_id, "user", message.text)
    # FIX 129.5: тот же вопрос второй раз - не отвечаем заново.
    if _is_group129:
        _norm129 = re.sub(r"\s+", " ", (message.text or "").strip().lower())
        _last129 = _GROUP_LAST_QA.get(message.chat.id)
        if _last129 and _last129[0] == _norm129 and (datetime.now() - _last129[1]).total_seconds() < 1800 and not _norm129.startswith("/"):
            await message.answer("Отвечала выше 👆")
            return
    # FIX 133: опрос берёт варианты из диалога. "Сделай опрос" без вариантов - ищем их в _GROUP_RECENT
    # (макароны, плов, суп уже назывались выше - не переспрашиваем). Голое "опрос" - тоже настоящий опрос.
    _poll_trig133 = bool(_is_group129) and (("опрос" in _norm129 and any(w in _norm129 for w in ["делай", "сделай", "создай", "запусти", "давай", "нужен", "нужна", "сделаем"])) or _norm129.strip() in ["опрос", "голосование", "голосовалку", "давай опрос"])
    if _is_group129 and _poll_trig133:
        try:
            _tail133 = _norm129.split("опрос", 1)[1] if "опрос" in _norm129 else ""
            for _w in ["делай", "сделай", "создай", "запусти", "давай", "сделаем"]:
                _tail133 = _tail133.replace(_w, "", 1)
            _tail133 = _tail133.strip(" :—-")
            if " — " in _tail133:
                _q133, _o133 = _tail133.split(" — ", 1)
            elif " - " in _tail133:
                _q133, _o133 = _tail133.split(" - ", 1)
            else:
                _q133, _o133 = "Выбираем:", _tail133
            _opts133 = [o.strip(" .!").capitalize() for o in _o133.split(",") if o.strip()]
            _opts133 = [o[:100] for o in _opts133 if o][:10]
            if len(_opts133) < 2:
                # Вариантов в команде нет - берём из недавних сообщений группы (_GROUP_RECENT, все участники)
                _junk133 = ["эфка", "эфочка", "поможешь", "помоги", "решить", "надо", "будем", "кушать", "на ужин", "ужин", "давай", "выбери", "выбрать", "решаем", "что", "мы", "или", "пожалуйста"]
                for _nm133, _hc in reversed(_GROUP_RECENT.get(message.chat.id, [])):
                    if "опрос" in (_hc or "").lower():
                        continue
                    _seg = _hc or ""
                    for _sep in [" - ", " — ", ":"]:
                        if _sep in _seg:
                            _seg = _seg.rsplit(_sep, 1)[-1]
                    _seg = _seg.split(".")[0].strip()
                    _parts = [pp.strip(" .!?") for pp in re.split(r",| или | либо ", _seg) if pp.strip(" .!?")]
                    _clean = []
                    for _pp in _parts:
                        _lowpp = _pp.lower()
                        for _jw in _junk133:
                            _lowpp = re.sub(r"\b" + re.escape(_jw) + r"\b", "", _lowpp).strip()
                        _lowpp = re.sub(r"\s+", " ", _lowpp).strip(" ,")
                        if 1 < len(_lowpp) <= 100:
                            _clean.append(_lowpp.capitalize())
                    if len(_clean) >= 2:
                        _opts133 = _clean[:10]
                        # Вопрос - из начала того же сообщения ("что будем кушать на ужин")
                        _pre = _hc or ""
                        for _sep in [" - ", " — ", ":"]:
                            if _sep in _pre:
                                _pre = _pre.split(_sep, 1)[0]
                        _pre = re.sub(r"(?i)\b(эфка|эфочка)\b|надо решить|поможешь\?|помоги", "", _pre).strip(" ,:—-")
                        if len(_pre) > 3:
                            _q133 = _pre.capitalize()
                            if not _q133.endswith("?"):
                                _q133 += "?"
                        break
            if len(_opts133) >= 2:
                await message.answer_poll(question=(_q133.strip().capitalize() or "Выбираем:")[:300],
                                          options=_opts133, is_anonymous=False, allows_multiple_answers=False)
            else:
                await message.answer("Какие варианты? Напиши: Эфка, сделай опрос: Губаха, Солнечная")
        except Exception as _e133:
            await message.answer("Не получилось сделать опрос — напиши варианты через запятую: Эфка, сделай опрос: Губаха, Солнечная")
        return
    await bot.send_chat_action(message.chat.id, "typing")
    try:
        answer = await ask_efka(user_id, message.text, group_mode=(getattr(message.chat, "type", "") in ("group", "supergroup")), chat_id=message.chat.id, peer_name=(message.from_user.first_name if getattr(message, "from_user", None) else None))
        answer = strip_meta_reasoning142(answer)
    except Exception as e:
        print(f"Gemini error: {e}", flush=True)
        await message.answer("Я тут, слышу тебя! Мозги сейчас отдыхают, но я рядом! Напиши ещё раз через минутку!")
        return
    # FIX 129.4 + 129.8: в группе - короткий ответ без @тегов. Длинное - обрезка + "подробно в личку".
    if _is_group129 and answer:
        answer = re.sub(r"(?<![\w.])@[\w]{5,}", "", answer)
        if len(answer) > 800 and "<a href" not in answer and "<b>" not in answer:
            _cut129 = answer[:800].rsplit(".", 1)[0] + "."
            answer = _cut129 + "\n\nПодробно — в личку, напиши мне 💛"
    if _is_group129:
        _GROUP_LAST_QA[message.chat.id] = (re.sub(r"\s+", " ", (message.text or "").strip().lower()), datetime.now())
    # FIX 154: пустой ответ мозга - не шлём пустой пузырь, а честный фолбэк.
    if not (answer or "").strip():
        answer = local_fallback159(message.text or "")
    # FIX 155: срезаем шаблонные вступления в начале ответа.
    answer = strip_openers(answer)
    if not _is_group156:
        _history_save193(user_id, answer)
    _, _, voice_mode = get_user_data(user_id)
    print(f"VOICE_MODE for {user_id} = {voice_mode}", flush=True)
    # ВАЖНО: текст ВСЕГДА первым, чтобы не было тишины если голос зависнет
    if "🏔 Выезды на " in (answer or ""):
        # FIX 118: карточки Губахи - HTML (жирная цена <b>), режем по карточкам, чтобы не превысить 4096 и не разорвать теги.
        _chunks = []
        _cur = ""
        for _part in (answer or "").split("\n\n"):
            if len(_cur) + len(_part) + 2 > 3500 and _cur:
                _chunks.append(_cur)
                _cur = _part
            else:
                _cur = (_cur + "\n\n" + _part) if _cur else _part
        if _cur:
            _chunks.append(_cur)
        for _ch in _chunks:
            await message.answer(_ch, parse_mode="HTML", disable_web_page_preview=True)
    elif "<a href" in (answer or ""):
        # FIX 99: музыка - короткие анкоры. enforce_short тут нельзя: он режет предложения и сломал бы теги.
        await _answer_long214(message, answer, parse_mode="HTML", disable_web_page_preview=True)  # FIX 214 (2.94): длинный ответ с ссылками - частями, а не падением "text is too long".
    else:
        # FIX 157: enforce_short нельзя на списки - он режет предложения и ломает формат.
        _short157 = answer if any(m in (answer or "") for m in ("•", "\n1. ", "\n- ")) else enforce_short(answer)
        await _answer_long214(message, _short157)  # FIX 214 (2.94): длинный список - частями, enforce_short на списки не действует.
    # FIX 189 (2.81, опора 5 "Голос туда-обратно"): на текст - только текст. Голосом отвечает только chat_voice.
    # Было: если voice_mode == 1, текстовый ответ дублировался голосовым. Переключатели больше не нужны.
    cnt = db.execute("SELECT COUNT(*) FROM history WHERE user_id=?", (user_id,)).fetchone()[0]
    if cnt % CONFIG.get("memory", {}).get("learn_every_messages", 10) == 0:
        asyncio.create_task(extract_facts_and_learn(user_id))
    # После каждого сообщения - бэкап памяти в GitHub, чтоб не забыть после деплоя!
    try:
        asyncio.create_task(asyncio.to_thread(backup_memory_to_github))  # FIX 165: бэкап в фоне, ответ не ждёт GitHub
    except Exception:
        pass

@dp.message(F.voice)
async def chat_voice(message: types.Message):
    user_id = message.from_user.id
    # FIX 198 (2.84): лимит гостей - и на голосовые тоже (Whisper + мозги + TTS жгут квоты).
    if not is_owner(user_id, message.from_user.username) and _guest_over_limit180(user_id):
        await message.answer("Ой, я сегодня уже много болтала с гостями 💛 Подожди часик — или попроси Кира, он без лимита!", reply_markup=None)
        return
    save_user_name(user_id, message.from_user.first_name or message.from_user.username or "Кирилл")
    _is_group156 = getattr(message.chat, "type", "") in ("group", "supergroup")  # FIX 156: в группе - не пишем в личную историю.
    # FIX 154: голосовые длиннее 90 сек не распознаём - просим пересказать короче.
    if (message.voice.duration or 0) > 90:
        await message.answer("Голосовое длиннее 90 секунд — я столько не переварю 😅 Перескажи короче, ладно?")
        return
    await bot.send_chat_action(message.chat.id, "typing")
    f = await bot.get_file(message.voice.file_id)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".ogg")
    await bot.download_file(f.file_path, tmp.name)
    tmp.close()
    try:
        user_text = await transcribe_voice(tmp.name)
        if not user_text:
            await message.answer("Услышала голосовое! Но распознавание пока выключено - я теперь на Gemini+DeepSeek. Напиши текстом, ладно?")
            return
    except Exception as e:
        print(f"Whisper error: {e}", flush=True)
        await message.answer("Не расслышала. Пришли еще раз?")
        return
    finally:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass
    # FIX 154: «не пиши до завтра» голосом - пауза до 9:00 утра.
    if any(w in user_text.lower() for w in ["не пиши до завтра", "не пиши до утра", "не пиши сегодня", "не пиши до завтрашнего"]):
        # FIX 156: 9:00 по Тюмени (сервер в UTC, +5ч). Храним в серверном времени.
        _tyu156 = datetime.now() + timedelta(hours=5)
        _target156 = _tyu156.replace(hour=9, minute=0, second=0, microsecond=0)
        if _target156 <= _tyu156:
            _target156 = _target156 + timedelta(days=1)
        _until154 = _target156 - timedelta(hours=5)
        db.execute("UPDATE users SET paused_until=? WHERE user_id=?", (_until154.isoformat(), user_id))
        db.commit()
        await message.answer("Поняла. До завтра не пишу, отдыхай 💛")
        return
    # FIX 159: настроение - и по голосовым тоже.
    try:
        mood_update159(user_id, user_text or "")
    except Exception:
        pass
    if _stop_words_hit(user_text.lower(), STOP_WORDS):
        until = (datetime.now() + timedelta(hours=3)).isoformat()
        db.execute("UPDATE users SET paused_until=? WHERE user_id=?", (until, user_id))
        db.commit()
        await message.answer("Поняла. Отдыхай, буду ждать тебя")
        return
    db.execute("UPDATE users SET paused_until=NULL WHERE user_id=?", (user_id,))
    db.commit()
    if not _is_group156:
        save_message(user_id, "user", f"[Голосовое] {user_text}")
    # Поэтому: "Про зубочистки." -> Эфка давала энциклопедию вместо "На сколько знаков?",
    # "Напиши статью." -> галлюцинация про "Кукушку", а "Нужна статья на 3000" -> короткий ответ без файла!
    # Стало: если голос - про статьи ИЛИ диалог статей уже активен - голос идёт в ТОТ ЖЕ chat_text, что и текст!
    try:
        _low_v = (user_text or "").lower()
        _dialog_active = bool(dialog_get(user_id))
        _is_article_voice = ("стать" in _low_v and any(w in _low_v for w in ["напиш", "напишем", "нужн", "хочу", "давай", "сдела", "придум", "подготов", "про "])) or is_article_request_without_topic(user_text) or _dialog_active or any(w in _low_v for w in ["добавь", "покороче", "убери выноски", "добавь выноски", "в txt", "в doc"])
        if _is_article_voice:
            await message.answer(f"Ты сказал: {user_text}")
            # Подменяем текст голосового на распознанный и пускаем через обычный текстовый обработчик!
            try:
                message.text = user_text
            except Exception:
                try:
                    object.__setattr__(message, "text", user_text)
                except Exception:
                    pass
            await chat_text(message)
            return
    except Exception as e:
        print(f"FIX70 voice->chat_text fail: {e}", flush=True)
    # FIX 159: голосовое от 40 сек - саммари в дневник + кратко в ответ.
    _voice_summary159 = ""
    if (message.voice.duration or 0) >= 40:
        try:
            _voice_summary159 = await ask_efka(user_id, f"Сделай краткое резюме этого голосового: 3-5 ключевых пунктов, без воды. Текст голосового: {user_text}", group_mode=_is_group156, chat_id=message.chat.id, peer_name=(message.from_user.first_name if getattr(message, "from_user", None) else None))  # FIX 197 (2.84): и резюме - тоже в режиме группы.
            if _voice_summary159:
                db.execute("INSERT INTO memories VALUES (?, ?, ?, ?, ?)", (user_id, datetime.now().strftime("%d.%m.%Y"), "Голосовое. " + _voice_summary159[:800], "", "голосовое"))
                db.commit()
        except Exception:
            _voice_summary159 = ""
    try:
        answer = await ask_efka(user_id, user_text, group_mode=_is_group156, chat_id=message.chat.id, peer_name=(message.from_user.first_name if getattr(message, "from_user", None) else None))  # FIX 197 (2.84): в группе - без личного досье.
        if _voice_summary159:
            answer = f"Услышала. Кратко: {_voice_summary159}\n\nЗаписала в дневник.\n\n" + (answer or "")
    except Exception as e:
        print(f"Groq voice error: {e}", flush=True)
        await message.answer("Услышала, но не могу думать. Gemini задумался.")
        return
    # FIX 154: пустой ответ мозга в голосовом фолбэке - тоже честный фолбэк, а не пустой пузырь.
    if not (answer or "").strip():
        answer = local_fallback159(user_text or "")
    if not _is_group156:
        _history_save193(user_id, answer)
    # FIX 194 (2.84): ответ с HTML (ссылки/жирный) - отправляем с parse_mode, иначе Telegram покажет теги сырым текстом.
    # И не озвучиваем: читать "<a href...>" вслух - бред. Ссылки голосом не читаем.
    if "<a href" in (answer or "") or "<b>" in (answer or ""):
        import html as _h194
        await _answer_long214(message, f"Ты сказал: {_h194.escape(user_text or '')}\n\n{answer}", parse_mode="HTML", disable_web_page_preview=True)  # FIX 214 (2.94): длинный ответ голосом - тоже частями.
        return
    # Текст ВСЕГДА первым - чтобы не было тишины
    await _answer_long214(message, f"Ты сказал: {user_text}\n\n{answer}")  # FIX 214 (2.94): длинный ответ голосом - тоже частями.
    # FIX 189 (2.81, опора 5): на голосовое - всегда голосом (в личке). Переключатель voice_mode больше не решает.
    if _is_group156:
        return
    try:
        await bot.send_chat_action(message.chat.id, "record_voice")
        audio = await asyncio.wait_for(generate_efka_voice(answer), timeout=20)
        if audio:
            await send_voice_safe(message, audio, answer)
            try:
                os.unlink(audio)
            except Exception:
                pass
    except Exception as e:
        print(f"Voice2 error (text already sent): {e}", flush=True)
        pass
async def smart_proactive():
    # FIX 154: ночной стоп + лимит 2 раза в день + не пишем, если Кир писал <3ч назад. Было: проверка 23<=hour<8 никогда не срабатывала (цепное сравнение), лимита не было.
    _now154 = datetime.now() + timedelta(hours=5)  # FIX 156: ночной стоп по Тюмени, сервер в UTC
    _hour154 = _now154.hour
    _cfg154 = CONFIG["initiative"]
    _nf154 = _cfg154.get("night_pause_from", 23)
    _nt154 = _cfg154.get("night_pause_to", 8)
    if _hour154 >= _nf154 or _hour154 < _nt154:
        return
    cur = db.execute("SELECT user_id, last_message, paused_until, voice_mode FROM users")
    rows = list(cur.fetchall())
    for user_id, last, paused, voice_mode in rows:
        if paused and datetime.now() < datetime.fromisoformat(paused):
            continue
        if not last:
            continue
        hours = (datetime.now() - datetime.fromisoformat(last)).total_seconds() / 3600
        if hours < 3:
            continue
        _today154 = _now154.date().isoformat()
        _cnt154 = db.execute("SELECT COUNT(*) FROM proactive_log WHERE user_id=? AND time LIKE ?", (user_id, _today154 + "%")).fetchone()[0]
        if _cnt154 >= 2:
            continue
        prompt = f"Ты Эфка. Кирилл не писал {hours:.1f}ч. Стоит ли написать самой? Ответь только ДА или НЕТ."
        try:
            ga_learn = await ask_gemini(user_id, prompt, [])
            if (ga_learn or "").strip().upper().startswith("ДА"):
                text = await ask_efka(user_id, proactive_reason="Напиши Кириллу сама. Повод выбери сам из истории переписки, не повторяйся, без «соскучилась» каждый раз.")
                if not (text or "").strip():
                    continue
                text = strip_openers(text)
                save_message(user_id, "assistant", text)
                db.execute("INSERT INTO proactive_log VALUES (?, ?)", (user_id, _now154.isoformat()))
                db.commit()
                if voice_mode == 1:
                    audio = await generate_efka_voice(text)
                    if audio:
                        await send_voice_safe((bot, user_id), audio, text)
                        await bot.send_message(user_id, text)
                        os.unlink(audio)
                    else:
                        await bot.send_message(user_id, text)
                else:
                    await bot.send_message(user_id, text)
        except Exception as e:
            print(e, flush=True)

async def daily_summary_job():
    cur = db.execute("SELECT user_id FROM users")
    for (uid,) in list(cur.fetchall()):
        await make_daily_memory(uid)

# --- Доброе утро от Эфки! ---
def acquire_single_instance_lock():
    global _efka_lock_file
    # FIX 132: _fcntl нигде не импортировался - лок НИКОГДА не работал, каждый запуск шёл "без лока".
    # Стало: импортируем fcntl, лок реально держится, пока процесс жив.
    import fcntl as _fcntl
    try:
        _efka_lock_file = open("/tmp/efka.lock", "w")
        _fcntl.flock(_efka_lock_file.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
        _efka_lock_file.write(str(__import__("os").getpid()))
        _efka_lock_file.flush()
        print("Single-instance lock acquired - я одна Эфка!", flush=True)
        return True
    except BlockingIOError:
        print("CONFLICT: Вторая Эфка уже бежит! Я выключаюсь, чтоб не драться!", flush=True)
        return False
    except Exception as e:
        print(f"Lock error (продолжаю без лока): {e}", flush=True)
        return True

async def main():
    global _MAIN_LOOP
    _MAIN_LOOP = asyncio.get_running_loop()  # FIX 196 (2.84): запоминаем главный loop.
    # 3. Если вторая Эфка уже бежит - я сама выключаюсь!
    if not acquire_single_instance_lock():
        print("Вторая Эфка detected - exit, чтоб не было Conflict!", flush=True)
        import sys as _sys
        _sys.exit(0)
    # FIX 165 (2.65): умный старт вместо слепых 75 сек. Пробуем getUpdates: если Conflict -
    # старая Эфка ещё жива, ждём 15 сек и пробуем снова (макс 5 раз). Если Conflict нет -
    # стартуем сразу. Было: всегда sleep(75) при каждом деплое.
    for _probe165 in range(5):
        try:
            await bot.get_updates(timeout=3)
            print(f"Smart start: старая Эфка мертва, стартую сразу (проба {_probe165+1})", flush=True)
            break
        except Exception as _pe165:
            if "Conflict" in str(_pe165) or "terminated by other" in str(_pe165):
                print(f"Smart start: старая Эфка ещё жива, жду 15 сек... (проба {_probe165+1}/5)", flush=True)
                await asyncio.sleep(15)
                continue
            print(f"Smart start: проба {_probe165+1} дала {type(_pe165).__name__}, стартуем", flush=True)
            break
    await start_web_server()
    print("Web server open", flush=True)
    cfg = CONFIG["initiative"]
    async def _healthcheck181():
        # FIX 190 (2.81, опора 4 "Отвечает быстро и всегда"): падения замечаются сразу, а не через неделю.
        # Проверяем БД и свежесть polling; если что-то не так - хозяину в личку через _report_error181.
        try:
            db.execute("SELECT 1").fetchone()
        except Exception as _e181:
            _report_error181("healthcheck", f"БД не отвечает: {_e181}")
            return
        import time as _tm181
        if _last_poll181.get("t", 0) and _tm181.time() - _last_poll181["t"] > 600:
            _report_error181("healthcheck", "polling молчит больше 10 минут")

    scheduler.add_job(smart_proactive, 'interval', hours=cfg.get("check_every_hours", 2))
    scheduler.add_job(_healthcheck181, 'interval', minutes=30)
    scheduler.add_job(daily_summary_job, 'cron', hour=23, minute=50)
    scheduler.add_job(morning_job, 'cron', hour=8, minute=0)
    scheduler.add_job(night_job, 'cron', hour=23, minute=0)
    scheduler.add_job(self_ping_job, 'interval', minutes=5)
    efka_log("Efka стартовала - watchdog включён!")
    scheduler.add_job(restore_reminders_job, 'date')
    scheduler.start()
    print("Efka on Gemini+DeepSeek+Groq ready", flush=True)
    # FIX 98: команды Telegram - кнопка "меню" (≡) слева от поля ввода. Тест Эфки теперь тут, а не кнопкой под пузырём.
    # /test удалён - вся проверка живёт в /status.
    try:
        from aiogram.types import BotCommand as _BC98
        # FIX 168 (2.68): команды - с таймаутом 10 сек. Было: без таймаута - зависший Telegram вешал весь старт до polling.
        await asyncio.wait_for(bot.set_my_commands([
            _BC98(command="start", description="Начать заново"),
            _BC98(command="weather", description="Погода на 10 дней"),
            _BC98(command="status", description="🧪 Статус Эфки: мозги, память + тест"),
            _BC98(command="memory", description="Что я помню"),
            _BC98(command="forget", description="Забыть факт из досье"),
            _BC98(command="menu", description="Меню"),
        ]), timeout=10)
    except Exception as _e98:
        print(f"set_my_commands failed: {_e98}", flush=True)
    # FIX 168 (2.68): НЕ выбрасываем сообщения, присланные во время деплоя (было drop_pending_updates=True - они терялись навсегда).
    # И с таймаутом 10 сек - зависший вызов больше не вешает старт до polling.
    try:
        await asyncio.wait_for(bot.delete_webhook(drop_pending_updates=False), timeout=10)
    except Exception as _e168:
        print(f"delete_webhook timeout/fail (не критично, polling всё равно стартует): {_e168}", flush=True)
    print("polling started - жду сообщения...", flush=True)
    # FIX 162: ручной polling вместо dp.start_polling(). aiogram сам ловил Conflict и ретраил вечно.
    _offset162 = None
    _tasks180 = set()  # FIX 180 (2.80): ссылки на задачи апдейтов - без них GC может съесть задачу.
    _user_locks180 = {}  # FIX 180 (2.80): per-user lock - сообщения одного пользователя строго по порядку.
    async def _feed_update_locked180(_u180, _uid180):
        # Per-user lock: разных пользователей - параллельно, одного - строго по порядку, иначе ответы перемешаются.
        _lock180 = _user_locks180.get(_uid180)
        if _lock180 is None:
            _lock180 = asyncio.Lock()
            _user_locks180[_uid180] = _lock180
        async with _lock180:
            try:
                await dp.feed_update(bot, _u180)
                print(f"update {_u180.update_id} обработан", flush=True)
            except Exception as _fe180:
                _report_error181("polling", _fe180)
                print(f"feed_update fail: {_fe180}", flush=True)
    _conflict162 = 0
    _last_log168 = __import__("time").time()
    while True:
        try:
            _updates162 = await bot.get_updates(offset=_offset162, timeout=30)
            _last_poll181["t"] = __import__("time").time()  # FIX 190 (2.81): heartbeat polling для healthcheck.
            _conflict162 = 0
            # FIX 168: polling теперь логирует каждый апдейт и heartbeat - молчание в логах больше не значит "неизвестно, жив ли polling".
            if _updates162:
                print(f"polling: пришло {len(_updates162)} апдейт(ов)", flush=True)
            elif __import__("time").time() - _last_log168 > 120:
                print("polling alive: апдейтов нет 120 сек, жду дальше...", flush=True)
                _last_log168 = __import__("time").time()
            # FIX 180 (2.80): апдейты - параллельными задачами, а не по очереди.
            # Было: await dp.feed_update - пока пишется статья (1-2 мин), молчали все.
            # Стало: create_task на каждый апдейт.
            for _u162 in _updates162:
                _offset162 = _u162.update_id + 1
                _uid180 = getattr(getattr(_u162, "message", None), "from_user", None)
                _uid180 = getattr(_uid180, "id", None) if _uid180 is not None else None
                if _uid180 is None:
                    _cb180 = getattr(_u162, "callback_query", None)
                    _uid180 = getattr(getattr(_cb180, "from_user", None), "id", None) if _cb180 is not None else None
                _uid180 = _uid180 or 0
                print(f"update {_u162.update_id} type={_u162.event_type} -> task (user {_uid180})", flush=True)
                _t180 = asyncio.create_task(_feed_update_locked180(_u162, _uid180))
                _tasks180.add(_t180)
                _t180.add_done_callback(_tasks180.discard)
        except Exception as _e162:
            _msg162 = str(_e162)
            if "Conflict" in _msg162 or "terminated by other" in _msg162:
                _conflict162 += 1
                print(f"Conflict! Вторая Эфка ещё жива, жду 15 сек... (попытка {_conflict162}/5)", flush=True)
                if _conflict162 >= 5:
                    print("Conflict не ушёл за 5 попыток - выхожу, Render перезапустит меня!", flush=True)
                    import sys as _sys162
                    _sys162.exit(0)
                await asyncio.sleep(15)
                try:
                    await asyncio.wait_for(bot.delete_webhook(drop_pending_updates=False), timeout=10)
                except Exception:
                    pass
                continue
            print(f"polling fail: {_e162}", flush=True)
            await asyncio.sleep(5)
if __name__ == "__main__":
    try:
        print("Starting Efka...", flush=True)
        asyncio.run(main())
    except Exception as e:
        print(f"Start error: {e}", flush=True)
        import traceback
        traceback.print_exc()
        import time
        time.sleep(30)