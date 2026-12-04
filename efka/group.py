# efka/group.py - FIX 252 (3.30): блок Группа, вырезан из bot.py.
# Гейт (кто может говорить), пресеты (скромная/участница/душа), диалог, анти-спам, mute, тихий учёт.
# Подключение - как остальные модули: from efka.group import (...) + group.configure(db=db, bot=bot, is_owner=is_owner).
# Зависимости: база (db), бот (bot.id в _group_is_addressed), is_owner (гейт, mute только не-владельцу).
# В bot.py остаётся только проводка: dp.message.middleware(GroupGateMiddleware()).

import re
from datetime import datetime, timedelta

from aiogram import BaseMiddleware

db = None      # впрыск из bot.py: configure(db=...)
bot = None     # впрыск из bot.py: configure(bot=...)
_IS_OWNER = None  # впрыск из bot.py: configure(is_owner=...)


def configure(db_=None, bot_=None, is_owner_=None):
    # FIX 252 (3.30): впрыск базы, бота и is_owner из bot.py - как memory.configure / articles.configure.
    global db, bot, _IS_OWNER
    if db_ is not None:
        db = db_
    if bot_ is not None:
        bot = bot_
    if is_owner_ is not None:
        _IS_OWNER = is_owner_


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
        # Обращение по имени
        if any(w in _low for w in ["эфка", "эфочка", "эфк", "efka"]):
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
                    _owner129 = _IS_OWNER(_uid, None)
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


_GROUP_RULES_SUFFIX = ("\n\n[ТЫ В ГРУППОВОМ ЧАТЕ, ты участница беседы, а не дежурный ассистент. Отвечай как живой человек в чате: коротко, одна мысль, своими словами, можно с юмором и лёгкой реакцией. "
    "Обращайся к собеседнику по имени, если оно известно. Можешь задать один встречный вопрос, если разговор того требует, и сослаться на то, что уже говорили в чате. "
    "Никаких нумерованных списков, 'Шагов' и 'Алгоритмов', если их прямо не попросили. Если в просьбе нет предмета ('Помоги выбрать' без 'что') - задай один короткий уточняющий вопрос: 'Что выбираем?'. "
    "Никакой близости и личного: запрещены 'я тут рядом', ласковые обращения, сердечки, личные вопросы, комментарии про внешность, личную жизнь, деньги и отношения участников. "
    "В споры не влезай: если в чате спорят - выскажись один раз мягко или промолчи. Если в чате спорят, что выбрать (куда ехать, когда встречаться), — один раз предложи сделать опрос и больше не лезь. "
    "Опрос — только настоящей кнопкой опроса. Никогда не пиши опрос текстом.]")
_GROUP_TACT_SUFFIX = ("\n\n[РЕЖИМ ТАКТА: тебя попросили быть тактичнее. Такт - это чувство момента, а не сухость: отвечай коротко и мягко, без нравоучений, без личных обращений и вопросов про человека, без списков и алгоритмов. Если не уверена, что реплика уместна, — ответь одной нейтральной фразой и не развивай тему. Если предмет просьбы неясен - один короткий вопрос 'Что выбираем?'.]")
