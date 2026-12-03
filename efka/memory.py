# efka/memory.py - FIX 245 (3.24): блок Память, вырезан из bot.py.
# Память, досье, история, идеи, бэкап/restore в GitHub, episodic/rules/open-темы, экспорт.
# Подключение - как brains/media: from efka.memory import (...) + memory.configure(db=db, report_error=...).
# Внутри модуля база - _db (впрыск через configure). _report_error181 - обёртка: делегирует в bot.py, иначе print + STABILITY.
import os
import json
import re
import threading
from datetime import datetime, timedelta

from efka.brains import STABILITY, ask_gemini
from efka.media import music_history_line

_db = None
_REPORT_ERROR = None


def configure(db=None, report_error=None):
    # FIX 245 (3.24): впрыск базы и репорта ошибок из bot.py - как brains.configure.
    global _db, _REPORT_ERROR
    if db is not None:
        _db = db
    if report_error is not None:
        _REPORT_ERROR = report_error


def _report_error181(tag, exc):
    # Обёртка для кода, переехавшего из bot.py: там _report_error181 шлёт хозяину через globals().get("bot").
    # В модуле bot нет, поэтому делегируем в bot.py через configure; без него - print + STABILITY.
    if _REPORT_ERROR is not None:
        _REPORT_ERROR(tag, exc)
        return
    print(f"ERROR {tag}: {exc}", flush=True)
    try:
        STABILITY["last_error"] = f"{tag}: {exc}"[:200]
    except Exception:
        pass



def save_idea(user_id, idea_text):
    _db.execute("INSERT INTO ideas VALUES (?, ?, ?)", (user_id, idea_text, datetime.now().isoformat()))
    _db.commit()


def get_ideas(user_id, limit=10):
    cur = _db.execute("SELECT idea, time FROM ideas WHERE user_id=? ORDER BY rowid DESC LIMIT ?", (user_id, limit))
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
    cur = _db.execute("SELECT role, content, time FROM history WHERE user_id=? AND time LIKE ? ORDER BY rowid ASC LIMIT 30", (user_id, target + "%"))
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
            cnt = _db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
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
            _db.execute("INSERT OR REPLACE INTO users VALUES (?,?,?,?,?,?,?)", tuple(r))
        for r in data.get("ideas", []):
            _db.execute("INSERT INTO ideas VALUES (?,?,?)", tuple(r))
        for r in data.get("memories", []):
            _db.execute("INSERT INTO memories VALUES (?,?,?,?,?)", tuple(r))
        # FIX 157: бэкап пишет history ORDER BY rowid DESC (последние 200) - при восстановлении переворачиваем обратно, иначе диалог задом наперёд.
        for r in reversed(data.get("history", [])):
            _db.execute("INSERT INTO history VALUES (?,?,?,?)", tuple(r))
        # FIX 158: восстанавливаем новые таблицы 2.58 - только если в бэкапе они есть, иначе не трогаем.
        if data.get("episodic"):
            _db.execute("DELETE FROM episodic")
            for r in data.get("episodic", []):
                _db.execute("INSERT INTO episodic VALUES (?,?,?,?,?)", tuple(r))
        if data.get("memory_rules"):
            _db.execute("DELETE FROM memory_rules")
            for r in data.get("memory_rules", []):
                _db.execute("INSERT INTO memory_rules VALUES (?,?,?,?)", tuple(r))
        if data.get("open_threads"):
            _db.execute("DELETE FROM open_threads")
            for r in data.get("open_threads", []):
                _db.execute("INSERT INTO open_threads VALUES (?,?,?,?,?,?)", tuple(r))
        if data.get("tasks"):
            _db.execute("DELETE FROM tasks")
            for r in data.get("tasks", []):
                _db.execute("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?)", tuple(r))
        if data.get("model_stats"):
            _db.execute("DELETE FROM model_stats")
            for r in data.get("model_stats", []):
                _db.execute("INSERT INTO model_stats VALUES (?,?,?,?,?)", tuple(r))
        if data.get("mood_log"):
            _db.execute("DELETE FROM mood_log")
            for r in data.get("mood_log", []):
                _db.execute("INSERT INTO mood_log VALUES (?,?,?,?,?,?)", tuple(r))
        if data.get("projects"):
            _db.execute("DELETE FROM projects")
            for r in data.get("projects", []):
                _db.execute("INSERT INTO projects VALUES (?,?,?,?,?,?,?)", tuple(r))
        if data.get("macros"):
            _db.execute("DELETE FROM macros")
            for r in data.get("macros", []):
                _db.execute("INSERT INTO macros VALUES (?,?,?,?,?)", tuple(r))
        for r in data.get("shopping", []):
            _db.execute("INSERT INTO shopping VALUES (?,?,?)", tuple(r))
        _db.commit()
        print(f"Memory RESTORED from GitHub: {len(data.get('users',[]))} users, {len(data.get('ideas',[]))} ideas!", flush=True)
    except Exception as e:
        if "404" in str(e):
            print("Memory: no backup yet - first run, will create on first /backup", flush=True)
        else:
            print(f"Memory restore fail: {e}", flush=True)


DB_LOCK = threading.Lock()


def get_history(user_id, limit=30):
    cur = _db.execute("SELECT role, content FROM history WHERE user_id=? ORDER BY rowid DESC LIMIT ?", (user_id, limit))
    rows = list(cur.fetchall())
    return [{"role": r, "content": c} for r, c in reversed(rows)]


def get_memories(user_id, limit=8):
    cur = _db.execute("SELECT date, summary, mood, important FROM memories WHERE user_id=? ORDER BY rowid DESC LIMIT ?", (user_id, limit))
    out = ""
    for d, s, m, i in reversed(list(cur.fetchall())):
        out += f"\n[{d}] {s} | {m} | {i}"
    return out


def get_user_data(user_id):
    cur = _db.execute("SELECT facts, style, voice_mode FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if not row:
        return ("", "", 0)
    return (row[0] or "", row[1] or "", row[2] if row[2] is not None else 0)


def get_user_name(user_id):
    cur = _db.execute("SELECT name FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if not row or not row[0] or row[0] == "друг":
        return None  # НЕ Кир! Неизвестный - это гость, не хозяин!
    return row[0]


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
        _cur = _db.execute("SELECT name FROM users WHERE user_id=?", (user_id,))
        _row = _cur.fetchone()
        if _row and _row[0] and _row[0] not in ("друг", "", None):
            return  # имя уже есть - не затираем его ником из Telegram
        _db.execute("INSERT INTO users (user_id, name) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name", (user_id, tg_name))
    except Exception as _e169:
        print(f"save_user_name fail (ответ всё равно пойдёт): {_e169}", flush=True)
        return
    _db.commit()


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
        _db.execute("INSERT INTO users (user_id, name) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name", (user_id, _name))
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
    _db.execute("UPDATE users SET facts=? WHERE user_id=?", (_new_facts, user_id))
    _db.commit()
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
            _db.execute("INSERT INTO history VALUES (?, ?, ?, ?)", (user_id, role, content, datetime.now().isoformat()))
            _db.execute("UPDATE users SET last_message=? WHERE user_id=?", (datetime.now().isoformat(), user_id))
            _db.commit()
    except Exception as _e169:
        print(f"save_message fail (ответ всё равно пойдёт): {_e169}", flush=True)


def _history_save193(user_id, answer):
    # FIX 200 (2.84): в историю - без HTML-разметки, иначе мозг видит 7 строк тегов на каждую музыкальную просьбу.
    # Было: ответ с <a href> сохранялся как есть. Стало: блок ссылок -> "[ссылки на музыку/видео]", остальное - с чистыми тегами.
    # Сигнатура блока - "Слушать" (музыка), а не "Смотреть": карточки Губахи тоже содержат ссылки, их не трогаем.
    try:
        _a = answer or ""
        if "<a href" in _a and "Слушать" in _a:
            # FIX 234 (3.13): в историю - натуральная фраза с названием трека, а не плейсхолдер
            # "[ссылки на музыку/видео]": мозг видел скобки как свой ответ и попугайничал их в чат.
            save_message(user_id, "assistant", music_history_line(user_id))
            return
        # FIX 233 (3.12): свежий поиск музыки теперь отвечает коротким "Нашла! Наслаждайся." -
        # фото с подписью в историю не пишем, а смысл сохраняем.
        if _a.strip() == "Нашла! Наслаждайся.":
            save_message(user_id, "assistant", music_history_line(user_id))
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
        _db.execute("UPDATE users SET facts=?, style=? WHERE user_id=?", (_new_facts, data.get("style", ""), user_id))
        # FIX 158: новое в досье - заодно событие в эпизодическую память.
        try:
            episodic_add158(user_id, "Новое в досье: " + (_new_facts or "")[:300], 2)
        except Exception:
            pass
        _db.commit()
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
        _db.execute("INSERT INTO memories VALUES (?, ?, ?, ?, ?)", (user_id, datetime.now().strftime("%d.%m.%Y"), data.get("summary", ""), data.get("mood", ""), data.get("important", "")))
        try:
            consolidate_memory158(user_id)
        except Exception:
            pass
        _db.commit()
    except Exception as e:
        print(e, flush=True)


def episodic_add158(user_id, text, importance=1):
    try:
        _t = (text or "").strip()
        if not _t:
            return
        _db.execute("INSERT INTO episodic (user_id, date, text, importance) VALUES (?, ?, ?, ?)", (user_id, datetime.now().strftime("%d.%m.%Y %H:%M"), _t[:1000], int(importance)))
        _db.commit()
    except Exception:
        pass


def episodic_search158(user_id, query, limit=5):
    try:
        _stop = ("что", "как", "это", "был", "была", "были", "про", "для", "мне", "этот", "вспомни", "помнишь")
        _words = [w for w in re.findall(r"[а-яa-z0-9]{3,}", (query or "").lower()) if w not in _stop]
        rows = _db.execute("SELECT date, text, importance FROM episodic WHERE user_id=? ORDER BY rowid DESC LIMIT 100", (user_id,)).fetchall()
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
        rows = _db.execute("SELECT id, text FROM episodic WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
        _seen = {}
        for _i, _t in rows:
            _k = re.sub(r"\s+", " ", (_t or "").lower())[:60]
            if _k in _seen:
                _db.execute("DELETE FROM episodic WHERE id=?", (_i,))
            else:
                _seen[_k] = _i
        _cnt = _db.execute("SELECT COUNT(*) FROM episodic WHERE user_id=?", (user_id,)).fetchone()[0]
        if _cnt > 300:
            _db.execute("DELETE FROM episodic WHERE user_id=? AND id IN (SELECT id FROM episodic WHERE user_id=? ORDER BY id ASC LIMIT ?)", (user_id, user_id, _cnt - 300))
        _db.commit()
    except Exception:
        pass


def rule_add158(user_id, rule):
    try:
        _r = (rule or "").strip()
        if not _r:
            return
        _db.execute("INSERT INTO memory_rules (user_id, rule, created) VALUES (?, ?, ?)", (user_id, _r[:500], datetime.now().isoformat()))
        _db.commit()
    except Exception:
        pass


def rules_text158(user_id):
    try:
        rows = _db.execute("SELECT rule FROM memory_rules WHERE user_id=? ORDER BY rowid", (user_id,)).fetchall()
        if not rows:
            return ""
        return "\nПРАВИЛА КИРА:\n" + "\n".join(f"- {r[0]}" for r in rows)
    except Exception:
        return ""


def open_add158(user_id, topic):
    try:
        _t = (topic or "").strip()[:500] or "разговор"
        _ex = _db.execute("SELECT id FROM open_threads WHERE user_id=? AND status='open' AND topic=?", (user_id, _t)).fetchone()
        if _ex:
            _db.execute("UPDATE open_threads SET last_touch=? WHERE id=?", (datetime.now().isoformat(), _ex[0]))
        else:
            _db.execute("INSERT INTO open_threads (user_id, topic, created, last_touch) VALUES (?, ?, ?, ?)", (user_id, _t, datetime.now().isoformat(), datetime.now().isoformat()))
        _db.commit()
    except Exception:
        pass


def open_list158(user_id):
    try:
        return _db.execute("SELECT id, topic, created FROM open_threads WHERE user_id=? AND status='open' ORDER BY last_touch", (user_id,)).fetchall()
    except Exception:
        return []


def open_close_latest158(user_id):
    rows = open_list158(user_id)
    if not rows:
        return None
    _id, _topic, _c = rows[-1]
    _db.execute("UPDATE open_threads SET status='closed' WHERE id=?", (_id,))
    _db.commit()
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


def export_data159(user_id):
    with DB_LOCK:  # FIX 166: экспорт читает БД под локом
        _u = _db.execute("SELECT facts, style FROM users WHERE user_id=?", (user_id,)).fetchone()
        _data = {
            "efka_version": "2.59",
            "user_id": user_id,
            "facts": (_u[0] if _u else "") or "",
            "style": (_u[1] if _u else "") or "",
            "rules": [r[0] for r in _db.execute("SELECT rule FROM memory_rules WHERE user_id=?", (user_id,)).fetchall()],
            "episodic": [{"date": d, "text": t} for d, t in _db.execute("SELECT date, text FROM episodic WHERE user_id=? ORDER BY rowid DESC LIMIT 50", (user_id,)).fetchall()],
            "memories": [{"date": d, "summary": s, "mood": m} for d, s, m in _db.execute("SELECT date, summary, mood FROM memories WHERE user_id=? ORDER BY rowid DESC LIMIT 20", (user_id,)).fetchall()],
            "macros": [{"trigger": t, "response": r} for t, r in _db.execute("SELECT trigger, response FROM macros WHERE user_id=?", (user_id,)).fetchall()],
            "projects": [{"name": n, "status": s, "progress": p} for n, s, p in _db.execute("SELECT name, status, progress FROM projects WHERE user_id=?", (user_id,)).fetchall()],
            "tasks_open": [t for (t,) in _db.execute("SELECT text FROM tasks WHERE user_id=? AND status='open'", (user_id,)).fetchall()],
            "mood_recent": [m for (m,) in _db.execute("SELECT mood FROM mood_log WHERE user_id=? ORDER BY rowid DESC LIMIT 10", (user_id,)).fetchall()],
        }
        return json.dumps(_data, ensure_ascii=False, indent=2).encode("utf-8")


def _context_block181(user_id):
    # FIX 187 (2.81, опора 2 "Помнит и держит контекст"): мозг видит открытые темы, проекты и задачи на сегодня.
    # Было: только досье/стиль/воспоминания - про незакрытые разговоры и задачи мозг не знал и спрашивал заново.
    try:
        _parts181 = []
        _th181 = _db.execute("SELECT topic FROM open_threads WHERE user_id=? AND status='open' ORDER BY last_touch DESC LIMIT 5", (user_id,)).fetchall()
        if _th181:
            _parts181.append("ОТКРЫТЫЕ ТЕМЫ (не закрыты, помни о них): " + "; ".join(t[0] for t in _th181))
        _pr181 = _db.execute("SELECT name, progress FROM projects WHERE user_id=? AND status='open' ORDER BY last_touch DESC LIMIT 5", (user_id,)).fetchall()
        if _pr181:
            _parts181.append("ПРОЕКТЫ: " + "; ".join(f"{p[0]} ({p[1]}%)" for p in _pr181))
        _today181 = datetime.now().strftime("%Y-%m-%d")
        _tk181 = _db.execute("SELECT text FROM tasks WHERE user_id=? AND status='open' AND deadline LIKE ? ORDER BY deadline LIMIT 5", (user_id, _today181 + "%")).fetchall()
        if _tk181:
            _parts181.append("ЗАДАЧИ НА СЕГОДНЯ: " + "; ".join(t[0] for t in _tk181))
        return "\n".join(_parts181)
    except Exception:
        return ""
