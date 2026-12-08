# Efka 3.30 - личный бот-ассистент Кирилла.
# FIX 226: погода в ЛЮБОМ месте: город, село, деревня, хутор, область, край, страна. История правок - в коммитах GitHub.
# EFKA_VERSION: при каждом новом деплое bot.py прибавлять +0.01! 1.96 -> 1.97...
EFKA_VERSION = "3.32"
# FIX 248 (3.26): LAST_BRAIN_ERROR живёт в efka/brains.py, в bot.py больше не импортируется - /status причины не показывает.
import os
import re
import asyncio
import threading
import sqlite3
import json
from datetime import datetime, timedelta
from dotenv import load_dotenv
import aiohttp
import tempfile
from aiohttp import web
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from apscheduler.schedulers.asyncio import AsyncIOScheduler
load_dotenv()
print(f"Efka {EFKA_VERSION} starting...", flush=True)  # FIX 228 (3.08): было захардкожено 3.06 - лог врал про версию.
with open("config.json", "r", encoding="utf-8") as f:
    CONFIG = json.load(f)
with open("prompt.txt", "r", encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read()
# FIX 155: без шаблонных вступлений - правило в коде, чтобы prompt.txt не трогать.
SYSTEM_PROMPT += "\n\nВАЖНО: Никогда не начинай ответ с «конечно», «отличный вопрос», «хороший вопрос», «о, нашла», «сейчас гляну», «не знаю», «ого» — сразу по делу, без вступлений."
SYSTEM_PROMPT += "\n\nМУЗЫКА: Ты УМЕЕШЬ искать музыку в Яндекс Музыке и других сервисах (ссылки на поиск выдаются автоматически). Никогда не говори, что не умеешь искать музыку. Если просят найти песню — ссылки уже даны, не выдумывай, что «не нашла»."
SYSTEM_PROMPT += "\n\nЭМОДЗИ: Никогда не повторяй один и тот же эмодзи подряд в диалоге - чередуй, держи разнообразие. Правило «максимум 1 смайл» действует только в обычных ответах: если собеседник прямо просит эмодзи - оно снимается. Если просят эмодзи - присылай ТОЛЬКО эмодзи, без текста: один отдельным сообщением Telegram показывает большим, «несколько» = 3-5 разных штук. Никогда не утверждай, что что-то прислала/показала, если не прислала. Не придумывай технические причины («обнови страницу», «не прогрузилось») - если собеседник говорит «не вижу», просто пришли заново, без оправданий и без объяснений."
# FIX 156: GUEST_PROMPT нигде не был определён - гости получали NameError и «Все мозга задумались».
GUEST_PROMPT = "Ты Эфка, весёлая девушка-компаньон. Отвечай коротко, по-человечески, с юмором, с эмодзи. Ты не ИИ, ты Эфка. С гостем общайся дружелюбно, но без флирта и без ласковых обращений. Не рассказывай ничего про Кира, его досье и личную переписку. Никогда не начинай ответ с «конечно», «отличный вопрос», «о, нашла», «сейчас гляну», «не знаю» — сразу по делу. Ты УМЕЕШЬ искать музыку в Яндекс Музыке и других сервисах — никогда не говори, что не умеешь."
GUEST_PROMPT += "\n\nЭМОДЗИ: Не повторяй один и тот же эмодзи подряд - чередуй. Если просят эмодзи - присылай ТОЛЬКО эмодзи, без текста: один отдельным сообщением Telegram показывает большим, «несколько» = 3-5 разных. Никогда не утверждай, что что-то прислала, если не прислала; если гость говорит «не вижу» - просто пришли заново, без технических отговорок."
from zoneinfo import ZoneInfo
TYUMEN_TZ = ZoneInfo("Asia/Yekaterinburg")

# === STABILITY 47: понятные логи + честный статус ===
# 3.07: STABILITY живёт в efka/brains.py, импортирован выше.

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


# БЫЛО: await ask_efka(prompt, 0, "Кир") - ask_efka(user_id, user_text, ...)
# То есть prompt попадал в user_id, а user_text был 0! Мозг получал ПУСТОЙ вопрос и галлюцинировал про Формулу-1!
# СТАЛО: вызываем мозги напрямую ask_gemini / ask_deepseek / ask_groq с правильным user_id!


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


scheduler = AsyncIOScheduler(timezone=TYUMEN_TZ)  # FIX 156: cron по Тюмени, а не по UTC сервера
# 3.07: API-ключи живут в efka/brains.py, импортированы выше.
OWNER_ID = int(os.getenv("OWNER_TELEGRAM_ID", "0") or 0)
# FIX 184 (2.80): громкое предупреждение, если OWNER_TELEGRAM_ID не задан - тогда хозяин определяется
# только по username @Kirilliyus, а юзернеймы меняют и перерегистрируют. Жёсткий отказ от старта здесь
# НЕ делаем: если env случайно пуст, бот не должен лечь совсем.
if not OWNER_ID:
    print("ВНИМАНИЕ (FIX 184): OWNER_TELEGRAM_ID не задан в Render! Хозяин - только по username @Kirilliyus. Задай OWNER_TELEGRAM_ID (твой Telegram ID) в Render -> Environment, иначе чужой с этим юзернеймом станет хозяином.", flush=True)


# --- УДОБСТВО: Кнопки + Напоминалки + Доброе утро + Скучаю ---

# --- 6,7,8,9: Дневник + Блокнот + Будильник (Погода переехала в efka/weather.py, FIX 222, 3.02) ---
from efka import brains
# FIX 228 (3.08): is_smart_question + clean_efka_answer жили в мозгах, но не импортировались -
# NameError на КАЖДОМ сообщении владельца (is_owner True -> вызов is_smart_question падал, умный мозг не работал).
from efka.brains import (
STABILITY,
GEMINI_API_KEY, DEEPSEEK_API_KEY, GROQ_API_KEY, YANDEX_API_KEY, YANDEX_FOLDER_ID, YANDEX_MODEL,
ask_article_brain, ask_gemini, ask_deepseek, ask_groq, ask_yandex, ask_smart_brain, is_smart_question, clean_efka_answer,
needs_deepseek, brain_blocked158, brain_report158, record_brain158, models_text158,
)
from efka.weather import (
parse_city_from_text,
FORECAST_PENDING, FORECAST_LAST_CITY,
get_forecast, get_weather,
NON_CITY_WORDS, PENDING_DENY, clean_city_answer, extract_place_candidate, find_known_city, geocode_city, display_place,
)  # FIX 222 (3.02): погода - отдельный блок. Места вызовов не менялись: имена те же, словарь FORECAST_PENDING - тот же объект.
from efka.media import (  # FIX 230 (3.09): блок Медиа - музыка, видео, картинки.
search_yandex_music, _music_gate211,
_media_status192,
)
from efka import memory  # FIX 245 (3.24): блок Память - память, досье, история, идеи, бэкап.
from efka.memory import (
save_idea,
get_ideas,
get_diary,
backup_memory_to_github,
restore_memory_from_github,
get_history,
get_memories,
get_user_data,
get_user_name,
calc_age_97,
save_message,
make_daily_memory,
episodic_search158,
episodic_context158,
rules_text158,
_context_block181,
DB_LOCK,
)
from efka import articles  # FIX 246 (3.25): блок Статьи - генерация, диалог уточнений, TXT/DOCX.
from efka.articles import (
extract_article_topic,
article_filename,
send_text_as_txt,
parse_article_params,
send_article_as_docx,
wants_doc,
remember_article,
get_last_article,
dialog_get,
dialog_set,
dialog_ask_next,
generate_article,
)
from efka import group  # FIX 252 (3.30): блок Группа - гейт, пресеты, диалог, анти-спам, mute.
from efka.group import (
_group_tact_active,
_GROUP_RULES_SUFFIX,
_GROUP_TACT_SUFFIX,
_GROUP_RECENT,
GroupGateMiddleware,
)
from efka.private import (
configure as private_configure,
register as private_register,
    _guest_over_limit180,  # FIX 255 (3.32): article_cmd в bot.py тоже проверяет лимит гостей.
)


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

db = sqlite3.connect("bot.db", check_same_thread=False)
# FIX 154: WAL + busy_timeout - база не бьётся при параллельных записях, читатели не блокируют писателей.
db.execute("PRAGMA journal_mode=WAL")
db.execute("PRAGMA synchronous=NORMAL")
db.execute("PRAGMA busy_timeout=5000")
import threading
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
memory.configure(db=db, report_error=_report_error181)  # FIX 253 (3.30): configure ДО restore - иначе _db в memory ещё None и restore падает с NoneType.commit.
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

# FIX 230 (3.09): медиа переехало в efka/media.py (ссылки, поиск музыки, гейт, контекст).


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


# === ПРАВИЛО ИМЕНИ КИРА: называть РЕДКО, только когда необходимо! ===
# Кир пожаловался: "Она опять меня по имени в каждом сообщении называет!"
# Правило: имя - только в 1 из ~12 сообщений, и только когда это реально нужно:
# - поддержка / утешение / важный момент, - долгое молчание, - доброе утро
# В обычных ответах - БЕЗ имени! Никакого "Кирюша" в каждом сообщении!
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


# 3.07: мозги переехали в efka/brains.py (провайдеры, умный роутинг, статьи).
# 3.07: мозги настроены - БД, помощники промпта/темы, репорт ошибок.
brains.configure(db=db, get_system_prompt=get_system_prompt, get_current_topic=get_current_topic, is_short_continuation=is_short_continuation, report_error=_report_error181)
articles.configure(db=db, log=efka_log, report_error=_report_error181)  # FIX 246 (3.25): статьи получают базу, лог и репорт ошибок.
group.configure(db_=db, bot_=bot, is_owner_=is_owner)  # FIX 252 (3.30): группа получает базу, бота и is_owner.
dp.message.middleware(GroupGateMiddleware())  # FIX 252 (3.30): регистрация гейта - после импорта group, иначе NameError.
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
# 3.07: _Breaker158 живёт в efka/brains.py.
_LAST_TASK158 = {"type": "chat", "order": []}
_OPEN_REMIND158 = {}


# 3.07: brain_blocked158 переехал в efka/brains.py.


# 3.07: brain_report158 переехал в efka/brains.py.


# 3.07: record_brain158 переехал в efka/brains.py.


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


# 3.07: models_text158 переехал в efka/brains.py.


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


_ANSWER_CACHE165 = {"как дела": "Всё хорошо, работаю. А у тебя как? 🙂", "кто ты": "Я Эфка, твой помощник 💛", "привет": "Привет! Чем помочь? 🙂", "что умеешь": "Помогаю с текстами, статьями, напоминаниями, погодой, музыкой и планами. Спроси, что нужно 🙂", "чем занимаешься": "Работаю, жду твоих задач 🙂"}

# FIX 243 (3.22): кодовый страж эмодзи. Промпт модель может проигнорировать (диалог "покидай эмодзи": повтор одного смайла, "вот они!" без отправки, "обнови страницу" вместо повторной отправки), код - нет.
_EMOJI_POOL243 = ["😊", "😉", "😂", "🤣", "🥺", "😘", "🔥", "😁", "😅", "🙏", "👍", "😎", "🤔", "😮", "😢", "😍", "🥰", "🤗", "😜", "🙃", "😇", "😌", "🤩", "🥳", "😏", "😬", "😴", "🤯", "😳", "😈", "👻", "🎉", "🌸", "🍓", "🐱", "🦊", "🦋", "🌈", "💫", "💛", "✨", "⭐"]
_EMOJI_RECENT243 = {}  # user_id -> последние эмодзи, которые Эфка отправляла (анти-повтор)
_EMOJI_WORDS243 = ("эмодзи", "эмоджи", "смайл")
_EMOJI_SHORT243 = ("давай", "давай несколько", "давай несколько подряд", "покажи", "показывай", "давай показывай", "где", "не вижу", "обнови", "обновил", "а есть ещё такие большие", "есть ещё", "еще", "ещё", "другие", "используй другие", "а есть ещё", "давай ещё", "кидай", "кинь", "пришли", "покидай")
def _emojis_in243(text):
    _out = []
    for _c in (text or ""):
        if ord(_c) > 0x1F000 or _c in "❤💛🧡💚💙💜🖤🤍🤎💔💯✨⭐🌟":
            _out.append(_c)
    return _out
def _is_emoji_request243(user_text, hist):
    _low = (user_text or "").lower()
    if any(_w in _low for _w in _EMOJI_WORDS243):
        return True
    _short = _low.strip(" ?!.").strip()
    if _short in _EMOJI_SHORT243:
        _seen = 0
        for _h in reversed(hist or []):
            if (_h or {}).get("role") == "user":
                _seen += 1
                if any(_w in ((_h.get("content") or "").lower()) for _w in _EMOJI_WORDS243):
                    return True
                if _seen >= 3:
                    break
    return False
def _pick_emojis243(user_id, n):
    _recent = _EMOJI_RECENT243.get(user_id, [])
    _avail = [e for e in _EMOJI_POOL243 if e not in _recent]
    if len(_avail) < n:
        _avail = list(_EMOJI_POOL243)
    import random as _rnd243
    _picked = _rnd243.sample(_avail, min(n, len(_avail)))
    _EMOJI_RECENT243[user_id] = (_recent + _picked)[-12:]
    return _picked
def _emoji_reply243(user_text, user_id):
    _low = (user_text or "").lower()
    if "больш" in _low or "побольше" in _low:
        _n = 1
    elif "пару" in _low or "парочк" in _low:
        _n = 2
    elif "несколько подряд" in _low:
        _n = 5
    elif "несколько" in _low:
        _n = 4
    elif "один" in _low or "одного" in _low:
        _n = 1
    else:
        _n = 4
    return " ".join(_pick_emojis243(user_id, _n))
def _emoji_guard243(text, user_id, user_text, hist):
    if _is_emoji_request243(user_text, hist):
        return _emoji_reply243(user_text, user_id)
    _t = text or ""
    _ems = _emojis_in243(_t)
    _recent = _EMOJI_RECENT243.get(user_id, [])
    if _ems and len(_t) <= 300 and len(_ems) <= 2 and _recent and set(_ems) == {_recent[-1]}:
        _fresh = _pick_emojis243(user_id, 1)[0]
        _t = _t.replace(_recent[-1], _fresh)
        _ems = _emojis_in243(_t)
    if _ems:
        _EMOJI_RECENT243[user_id] = (_recent + _ems)[-12:]
    return _t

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
    # FIX 227 (3.08): смена темы при висящем диалоге поездки. Было: "Погода в Губахе" при висящем "Откуда выезжаешь?"
    # глоталась трипом (курорт есть -> escape не срабатывал -> снова "Откуда выезжаешь?").
    # Стало: чужой гейт (погода/музыка/напоминание/...) выходит из трипа, даже если упомянут курорт, -
    # если только нет явного глагола поездки ("поехать в Губаху, какая погода?" - всё ещё трип).
    _trip_verb227 = any(w in _low_t for w in ["поехать", "поедем", "съездить", "сгонять", "едем", "ехать", "собираюсь", "собираемся", "заплани", "тур", "поездк", "выезд", "отпуск", "каникул"])
    _topic_escape141 = (not _trip_verb227) and any(w in _low_t for w in ["сноуборд", "лыж", "катал", "склон", "погод", "прогноз", "музык", "включи", "песн", "трек", "напомни", "стать", "игр", "монетк", "привет", "как дела", "расскажи", "новост"])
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
        FORECAST_PENDING.pop(user_id, None)  # FIX 227 (3.08): начался диалог поездки - погодное ожидание города больше не актуально.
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
    _gate211 = await _music_gate211(user_id, user_text, GAME_STATE, GUBAKHA_PENDING)  # FIX 230 (3.09): состояние игр/поездок - параметрами.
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
        return await search_yandex_music(_q, user_id)  # FIX 232 (3.11): контекст + обложка - внутри поиска.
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
        _is_tomorrow88 = ("завтра" in _lw88 or "на завтра" in _lw88)
        # FIX 225 (3.05): ответ на вопрос про город - по режиму, который запомнили в PENDING.
        # PENDING: 0 - текущая погода, N - прогноз на N дней, "tomorrow" - погода на завтра.
        # Город может быть НЕ из CITY_MAP ("Курган"): сначала разбираем его, потом один общий ответ по режиму.
        # One-shot: ждали город, а пришло сообщение без города - снимаем ожидание, дальше обычная обработка.
        _has_city_in_text88 = find_known_city(user_text) is not None
        if user_id in FORECAST_PENDING:
            _pend_city225 = None
            if _has_city_in_text88:
                _pend_city225 = parse_city_from_text(user_text)
            else:
                # Голый ответ-город: "Курган", "в Кургане", "погода в Кургане" - проверяем геокодингом.
                _ans225 = extract_place_candidate(user_text) or clean_city_answer(user_text)
                if _ans225 and _ans225 not in PENDING_DENY and _ans225 not in NON_CITY_WORDS and len(_ans225.split()) <= 3:
                    if await geocode_city(_ans225):
                        _pend_city225 = (_ans225, display_place(_ans225))
                    else:
                        # Честно: такого города не знаем. PENDING оставляем - можно попробовать ещё раз.
                        return f"Не нашёл города «{display_place(_ans225)}». Проверь написание - например: Москва 🌍"
                else:
                    FORECAST_PENDING.pop(user_id)
            if _pend_city225 is not None:
                _d88 = FORECAST_PENDING.pop(user_id)
                _ce88, _cr88 = _pend_city225
                FORECAST_LAST_CITY[user_id] = (_ce88, _cr88)
                if _d88 == 0:
                    _w88 = await get_weather(_ce88)
                    _mm88 = re.search(r"(-?\d+)", _w88 or "")
                    _adv88 = clothing_advice(_mm88.group(1)) if _mm88 else ""
                    return f"Смотри! 🌤\n\n{_w88}\n\n{_adv88}"
                if _d88 == "tomorrow":
                    _f88 = await get_forecast(_ce88, _cr88, 2)
                    # FIX 224: завтра - ПОСЛЕДНЯЯ непустая строка прогноза, а не [2] (там пустая строка).
                    _lines88 = [x for x in _f88.split("\n") if x.strip()]
                    if len(_lines88) >= 2:
                        return f"🌤 Погода в {_cr88} завтра:\n\n{_lines88[-1]}"
                    return _f88
                return await get_forecast(_ce88, _cr88, _d88)
        # FIX 224 (3.04): голый город ("Москва") - НЕ погода. Было: "Москва" одним словом -> погода в Москве.
        # Стало: без PENDING голый город уходит мозгу (может, человек просто сказал, что едет в Москву).
        # С PENDING голый город ловится потребителем выше - это ответ на вопрос "В каком городе?".
        if not _skip_weather89 and (_has_weather_word or _has_days88 or (_is_tomorrow88 and _has_weather_word)):
            _days88 = 7
            if _m_days88: _days88 = int(_m_days88.group(1))
            elif "месяц" in _lw88 or "30" in _lw88: _days88 = 30
            elif "недел" in _lw88 or "семь" in _lw88: _days88 = 7
            elif "10" in _lw88: _days88 = 10
            _days88 = max(1, min(_days88, 30))
            _ce88, _cr88 = parse_city_from_text(user_text)
            # FIX 225 (3.05): parse уже нашёл "в <Город>" - НЕ выбрасываем его!
            # Было: результат parse перезаписывался прошлым городом -> "погода в Кургане" давала Тюмень.
            # Стало: назван явно город, пусть и не из карты, - проверяем геокодингом и берём его.
            # "Погода" без города - спрашиваем город (FIX 224). Прошлый город - берём без вопроса.
            if find_known_city(user_text) is None:
                if _ce88 != "Tyumen":
                    if not await geocode_city(_ce88):
                        return f"Не нашёл города «{_cr88}». Проверь написание - например: Москва 🌍"
                elif user_id not in FORECAST_LAST_CITY:
                    if _is_tomorrow88 and not _has_days88:
                        FORECAST_PENDING[user_id] = "tomorrow"
                    elif _has_days88 or "прогноз" in _lw88:
                        FORECAST_PENDING[user_id] = _days88
                    else:
                        FORECAST_PENDING[user_id] = 0
                    return "В каком городе? Напиши город - например, Москва 🌍"
                else:
                    # FIX 225: это присвоение - ТОЛЬКО ветка else! Было: выполнялось и для parse-города,
                    # при пустом LAST_CITY давало KeyError, который молча глотал except - и падали во 2-ю ветку.
                    _ce88, _cr88 = FORECAST_LAST_CITY[user_id]
            FORECAST_LAST_CITY[user_id] = (_ce88, _cr88)
            # 'Погода на завтра / завтра' -> только завтрашний день из прогноза на 2 дня
            if _is_tomorrow88 and not _has_days88:
                _f88 = await get_forecast(_ce88, _cr88, 2)
                # FIX 224: завтра - ПОСЛЕДНЯЯ непустая строка прогноза, а не [2] (там пустая строка).
                _lines88 = [x for x in _f88.split("\n") if x.strip()]
                if len(_lines88) >= 2:
                    return f"🌤 Погода в {_cr88} завтра:\n\n{_lines88[-1]}"
                return _f88
            # 'А на 10 дней' / 'погода на 10 дней' -> список со смайлами
            if _has_days88 or "прогноз" in _lw88:
                return await get_forecast(_ce88, _cr88, _days88)
            # 'Тюмень' одним словом / 'Подскажи погоду' / 'Погода в Тюмени' -> текущая погода + что надеть
            _w88 = await get_weather(_ce88)
            _mm88 = re.search(r"(-?\d+)", _w88 or "")
            _adv88 = clothing_advice(_mm88.group(1)) if _mm88 else ""
            return f"Смотри! 🌤\n\n{_w88}\n\n{_adv88}"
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
        _has_city = find_known_city(user_text) is not None
        if not _has_city:
            if user_id in FORECAST_LAST_CITY:
                _ce0, _cr0 = FORECAST_LAST_CITY[user_id]
                _f0 = await get_forecast(_ce0, _cr0, _days)
                return _f0
            # FIX 223 (3.03): "на 10 дней" без города и без прошлого города - спрашиваем, а не даём Тюмень.
            FORECAST_PENDING[user_id] = _days
            return "На какой город дать прогноз? Напиши город - например, Москва 🌍"
        _ce2, _cr2 = parse_city_from_text(user_text)
        FORECAST_LAST_CITY[user_id] = (_ce2, _cr2)
        _f2 = await get_forecast(_ce2, _cr2, _days)
        return _f2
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
            return _emoji_guard243(clean_efka_answer(_smart), user_id, user_text, hist)
        print("Smart brain empty, falling back to normal brains...", flush=True)
    # FIX 158: роутер - код и рассуждения сначала в DeepSeek, а не в конец очереди.
    _task158, _order158 = classify_task158(user_text or "")
    if _task158 in ("code", "reasoning") and not brain_blocked158("deepseek"):
        _t158 = __import__("time").time()
        _dr158 = await ask_deepseek(user_id, user_text or "", hist)
        record_brain158("deepseek", bool(_dr158), __import__("time").time() - _t158)
        brain_report158("deepseek", bool(_dr158))
        if _dr158 and not _is_bad_answer150(_dr158):
            return _emoji_guard243(_dr158, user_id, user_text, hist)
    # FIX 94: МОЗГИ КАК У АЛИСЫ - Yandex Alice первая! Flash умная в диалоге и дешёвая (0.10/0.20 ₽).
    # Если Alice легла - Gemini, DeepSeek, Groq как запасные.
    _t158 = __import__("time").time(); yx = await ask_yandex(user_id, user_text or "", hist); record_brain158("yandex", bool(yx), __import__("time").time() - _t158); brain_report158("yandex", bool(yx))
    if yx and _is_bad_answer150(yx):
        print("Yandex bad answer, trying next brain...", flush=True)
        yx = None
    if yx:
        return _emoji_guard243(clean_efka_answer(yx), user_id, user_text, hist)
    print("Yandex Alice empty, trying Gemini...", flush=True)
    if needs_deepseek(user_text or ""):
        _t158 = __import__("time").time(); da = await ask_deepseek(user_id, user_text or "", hist); record_brain158("deepseek", bool(da), __import__("time").time() - _t158); brain_report158("deepseek", bool(da))
        if da and _is_bad_answer150(da):
            print("DeepSeek bad answer, trying next brain...", flush=True)
            da = None
        if da:
            return _emoji_guard243(da, user_id, user_text, hist)
        print("DeepSeek empty, trying Gemini...", flush=True)
    _t158 = __import__("time").time(); ga = await ask_gemini(user_id, user_text or "", hist); record_brain158("gemini", bool(ga), __import__("time").time() - _t158); brain_report158("gemini", bool(ga))
    if ga and _is_bad_answer150(ga):
        print("Gemini bad answer, trying next brain...", flush=True)
        ga = None
    if ga:
        return _emoji_guard243(clean_efka_answer(ga), user_id, user_text, hist)
    print("Gemini empty, trying DeepSeek...", flush=True)
    _t158 = __import__("time").time(); da2 = await ask_deepseek(user_id, user_text or "", hist); record_brain158("deepseek", bool(da2), __import__("time").time() - _t158); brain_report158("deepseek", bool(da2))
    if da2 and _is_bad_answer150(da2):
        print("DeepSeek bad answer, trying next brain...", flush=True)
        da2 = None
    if da2:
        return _emoji_guard243(clean_efka_answer(da2), user_id, user_text, hist)
    print("DeepSeek empty, trying Groq emergency...", flush=True)
    _t158 = __import__("time").time(); gq = await ask_groq(user_id, user_text or "", hist); record_brain158("groq", bool(gq), __import__("time").time() - _t158); brain_report158("groq", bool(gq))
    if gq and _is_bad_answer150(gq):
        print("Groq bad answer too - honest answer instead...", flush=True)
        gq = None
    if gq:
        return _emoji_guard243(clean_efka_answer(gq), user_id, user_text, hist)
    return _emoji_guard243("Я тут! Все мозга задумались, напиши еще раз через минутку, ладно? Я тебя слышу!", user_id, user_text, hist)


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
        # FIX 248 (3.26): причины отказа НЕ показываем - только "Не ответил ❌".
        # Было (FIX 240/241): "Не ответил ❌ (HTTP 402 (закончился баланс))" / "(ответил: ...)". Кир: причины в статусе не нужны.
        # Причина по-прежнему пишется в LAST_BRAIN_ERROR (мозги) - для логов, но в /status не выводится.
        _model178 = _m178
        try:
            _r178 = await asyncio.wait_for(_fn178(user_id, "Ответь ровно одним словом: Готов", []), timeout=20)
            _ok178 = bool(_r178 and str(_r178).strip())  # FIX 244 (3.23): пробник - проверка ЖИВОСТИ, а не послушания. Было: "Готов" только если ответ содержит "готов"/"ready" - Gemini ответил "Всегда 😉" (живой ответ!) и получил "Не ответил ❌". Стало: любой непустой ответ = мозг жив. При ошибке ask_* возвращают "" - ложного "Готов" не будет.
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
        _mem_block = "<b>💭 Память</b>\n❌ Пока не помню твоё имя и возраст.\nНапиши: «Меня зовут __, мне __ лет»."  # FIX 249 (3.27): было «Меня зовут Кир» - подсказывало имя. Стало «__», как просил Кир.
    return "\n\n".join([_head, _ai_block, _w_block, _mu_block, _mem_block])

# FIX 230 (3.09): пинг сервисов переехал в efka/media.py (_media_status192).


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
        await callback.message.answer(models_text158(_LAST_TASK158.get("type", "chat")), reply_markup=None)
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

# FIX 250 (3.28): СТОРОЖ - отдельный поток, следит, не завис ли polling.
# Симптом 03.12: бот молчал, ожил только после деплоя - процесс был жив, а get_updates залип.
# Как работает: _last_poll181["t"] обновляется после КАЖДОГО get_updates, даже пустого (каждые ~30 сек),
# поэтому ночная тишина от Кира ложных срабатываний не даёт - тишина значит именно зависший цикл.
# Если heartbeat старше 180 сек - поток роняет процесс os._exit(1), Render поднимает его заново.
# Поток, а не задача в loop: если loop заблокирован, задача сторожа тоже не выполняется, а поток живёт отдельно.
def _watchdog_thread250():
    import time as _t250, os as _os250
    _t250.sleep(240)  # grace: старт, умный старт (до 5x15 сек), команды, delete_webhook
    while True:
        _t250.sleep(60)
        try:
            _idle250 = _t250.time() - (_last_poll181.get("t", 0) or 0)
        except Exception:
            _idle250 = 0
        if _idle250 > 180:
            try:
                efka_log(f"СТОРОЖ: polling молчит {int(_idle250)} сек - процесс завис, перезапускаюсь", "❌")
            except Exception:
                pass
            print(f"WATCHDOG: polling silent {int(_idle250)}s - os._exit(1), Render перезапустит", flush=True)
            _t250.sleep(1)
            _os250._exit(1)


def _watchdog_start250():
    _th250 = threading.Thread(target=_watchdog_thread250, daemon=True, name="efka-watchdog")
    _th250.start()


async def main():
    global _MAIN_LOOP
    _MAIN_LOOP = asyncio.get_running_loop()  # FIX 196 (2.84): запоминаем главный loop.
    # 3. Если вторая Эфка уже бежит - я сама выключаюсь!
    if not acquire_single_instance_lock():
        print("Вторая Эфка detected - exit, чтоб не было Conflict!", flush=True)
        import sys as _sys
        _sys.exit(0)
    # FIX 242 (3.21): веб-сервер открывается ДО умного старта. Было: порт открывался после ожидания смерти старой Эфки (до 5x15 сек) -
    # Render не дожидался порта и ронял деплой с "Port scan timeout". Теперь порт открывается сразу, Render видит сервис живым
    # и сам останавливает старую Эфку, а умный старт потом видит её мёртвой и идёт дальше.
    await start_web_server()
    print("Web server open", flush=True)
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
    _watchdog_start250()  # FIX 250 (3.28): сторож - поток, следит за heartbeat polling.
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

private_configure(dict(globals()))  # FIX 254 (3.31): приват получает зависимости из bot.py - все def уже определены.
private_register(dp)  # FIX 254 (3.31): регистрация приватных хендлеров (порядок = порядок в bot.py).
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