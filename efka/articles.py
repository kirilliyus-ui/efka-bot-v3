# efka/articles.py - FIX 246 (3.25): блок Статьи, вырезан из bot.py.
# Генерация статей, диалог уточнений, TXT/DOCX, запоминание последней статьи, followup-статус.
# Подключение - как brains/media/memory: from efka.articles import (...) + articles.configure(db=db, log=..., report_error=...).
# Внутри модуля база - _db (впрыск через configure). efka_log и _report_error181 - обёртки: делегируют в bot.py, иначе print.
import re

from aiogram.types import BufferedInputFile

from efka.brains import ask_article_brain

_db = None
_LOG = None
_REPORT_ERROR = None


def configure(db=None, log=None, report_error=None):
    # FIX 246 (3.25): впрыск базы, лога и репорта ошибок из bot.py - как brains.configure / memory.configure.
    global _db, _LOG, _REPORT_ERROR
    if db is not None:
        _db = db
    if log is not None:
        _LOG = log
    if report_error is not None:
        _REPORT_ERROR = report_error


def efka_log(msg, level="✅"):
    # Обёртка для кода, переехавшего из bot.py: там efka_log пишет в STABILITY["logs"]. В модуле STABILITY нет - делегируем в bot.py.
    if _LOG is not None:
        _LOG(msg, level)
        return
    print(f"{level} {msg}", flush=True)


def _report_error181(tag, exc):
    # Обёртка для кода, переехавшего из bot.py: там _report_error181 шлёт хозяину через globals().get("bot").
    if _REPORT_ERROR is not None:
        _REPORT_ERROR(tag, exc)
        return
    print(f"ERROR {tag}: {exc}", flush=True)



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


ARTICLE_STATE = {}  # user_id -> {"status": "generating"|"done", "article": "...", "topic": "..."}


# 3.07: ask_article_brain переехала в efka/brains.py.
def build_docx(article_text, topic):
    """Собирает настоящий .docx: заголовок, подзаголовки, выноски, таблицы."""
    # FIX 228 (3.08): _xml/_io/_zip нигде не импортировались - build_docx падал с NameError при генерации .docx.
    import io as _io
    import zipfile as _zip
    from xml.sax.saxutils import escape as _xml
    # FIX 247 (3.25): было _xml.escape(s) - а _xml это УЖЕ функция escape (from ... import escape as _xml), у неё нет атрибута .escape.
    # build_docx падал с AttributeError на КАЖДОМ вызове, и send_article_as_docx молча откатывался в TXT. Стало: _xml(s).
    def esc(s): return _xml(s)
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
        _db.execute("INSERT INTO last_articles (user_id, topic, length, callouts, want_doc, text) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET topic=excluded.topic, length=excluded.length, callouts=excluded.callouts, want_doc=excluded.want_doc, text=excluded.text", (int(user_id), topic, int(length), 1 if callouts else 0, 1 if want_doc else 0, text or ""))
        _db.commit()
    except Exception as e:
        print(f"FIX66 remember_article DB fail: {e}", flush=True)


def get_last_article(user_id):
    # Сначала RAM (быстро), если пусто - читаем из БД (переживает рестарт)!
    _cached = LAST_ARTICLE.get(user_id) or {}
    if _cached.get("topic") and _cached.get("text"):
        return _cached
    try:
        _row = _db.execute("SELECT topic, length, callouts, want_doc, text FROM last_articles WHERE user_id=?", (int(user_id),)).fetchone()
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
