# efka/weather.py - БЛОК "Погода" (FIX 222, 3.02).
# FIX 227 (3.08): Губаха - в CITY_MAP + координаты в _COORDS: "Погода в Губахе" больше не зависит от геокодинга предложного падежа ("губахе" -> "губах", а не "губаха).
# Вынесено из bot.py без изменения логики: города, перевод, прогнозы Open-Meteo / MET Norway / wttr.in.
# Зависимости: только re + aiohttp. НЕ импортирует bot.py (никаких кругов).
import re
import aiohttp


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
    "кургане": ("Kurgan", "Кургане"), "курган": ("Kurgan", "Кургане"),
    "кургану": ("Kurgan", "Кургане"), "курганом": ("Kurgan", "Кургане"),
    "губахе": ("Gubakha", "Губахе"), "губаха": ("Gubakha", "Губахе"), "губаху": ("Gubakha", "Губахе"), "губахой": ("Gubakha", "Губахе"),
}

# FIX 225 (3.05): слова после "в", которые НЕ города. Иначе "погода в выходные" / "погода в январе"
# парсер принимал бы за город ("Выходные", "Январе") и бот отвечал бы "Не нашёл города".
NON_CITY_WORDS = {
    # время
    "выходные", "будни", "сегодня", "завтра", "послезавтра", "утром", "днём", "вечером", "ночью",
    "неделе", "неделю", "месяце", "месяц", "году", "год",
    "январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе",
    "сентябре", "октябре", "ноябре", "декабре",
    "январь", "февраль", "март", "апрель", "июнь", "июль", "август",
    "сентябрь", "октябрь", "ноябрь", "декабрь",
    "понедельник", "вторник", "среду", "четверг", "пятницу", "субботу", "воскресенье",
    "понедельника", "вторника", "среды", "четверга", "пятницы", "субботы", "воскресенья",
    # не город, а место/контекст
    "городе", "селе", "деревне", "доме", "офисе", "отпуске", "дороге", "пути",
    "школе", "университете", "работе", "магазине", "парке", "лесу", "поле",
    "море", "океане", "горах", "пустыне", "чате", "телеге", "сети", "интернете",
}

# FIX 225 (3.05): ответы на вопрос "В каком городе?", которые НЕ город - снимаем ожидание, уходим мозгу.
PENDING_DENY = {
    "не знаю", "не помню", "забудь", "отмена", "никакой", "ладно", "потом",
    "неважно", "не важно", "не скажу", "не надо", "хз", "фиг знает",
    "не спрашивай", "передумал", "передумала", "не хочу", "забей", "забейте",
}

def clean_city_answer(text):
    """FIX 225: ответ на вопрос про город как есть: 'Курган', 'в Кургане' -> 'кургане'."""
    t = (text or "").strip().strip(".,!?").strip()
    t = re.sub(r"^(в|во)\s+", "", t.lower()).strip()
    return t or None

# FIX 226 (3.06): общие слова-места: "в деревне Петровка" -> имя "Петровка", а не "деревне".
GENERIC_PLACE_WORDS = {
    "деревне", "деревня", "деревеньке", "селе", "село", "поселке", "посёлке", "поселок", "посёлок",
    "хуторе", "хутор", "городе", "город", "области", "область", "крае", "край",
    "стране", "страна", "республике", "республика", "районе", "район", "округе", "округ",
    "станице", "станица", "ауле", "аул", "слободе", "слобода", "погосте", "погост",
    "местечке", "местечко", "поселении", "поселение",
}
GENERIC_TO_NOMINATIVE = {
    "деревне": "деревня", "селе": "село", "поселке": "посёлок", "посёлке": "посёлок",
    "хуторе": "хутор", "городе": "город", "области": "область", "крае": "край",
    "стране": "страна", "республике": "республика", "районе": "район", "округе": "округ",
    "станице": "станица", "ауле": "аул", "слободе": "слобода", "погосте": "погост",
    "местечке": "местечко", "поселении": "поселение",
}

def title_place(name):
    """FIX 226: 'нижнем новгороде' -> 'Нижнем Новгороде', 'ростове-на-дону' -> 'Ростове-на-Дону', 'свердловской области' -> 'Свердловской области'."""
    words = (name or "").split()
    out = []
    for wi, w in enumerate(words):
        if w.lower() in GENERIC_PLACE_WORDS and len(words) > 1:
            out.append(w.lower())
            continue
        segs = []
        for si, seg in enumerate(w.split("-")):
            if seg.lower() in ("на", "в", "из", "от", "до", "за", "о", "у", "с", "к", "по", "над", "под", "при") and not (wi == 0 and si == 0):
                segs.append(seg.lower())
            else:
                segs.append(seg[:1].upper() + seg[1:])
        out.append("-".join(segs))
    return " ".join(out)

def display_place(name):
    """FIX 226: имя для ответа: без общих слов ('деревня Петровка' -> 'Петровка'), каждое слово с заглавной."""
    toks = (name or "").lower().split()
    while toks and toks[0] in GENERIC_PLACE_WORDS:
        toks.pop(0)
    return title_place(" ".join(toks))

def find_known_city(text):
    """FIX 226: город из CITY_MAP - по ЦЕЛЫМ словам, а не подстрокой! Было: 'омск' находился в 'Томске' -> Томск давал Омск."""
    for tok in re.findall(r"[а-яёa-z]+", (text or "").lower()):
        if tok in CITY_MAP:
            return CITY_MAP[tok]
    return None

def extract_place_candidate(text):
    """FIX 226: место после 'в/во': 'в деревне Петровка' -> 'петровка', 'в Свердловской области' -> 'свердловской области',
    'в Нижнем Новгороде' -> 'нижнем новгороде', 'в Ростове-на-Дону' -> 'ростове-на-дону'. None - нет кандидата или не место."""
    low = (text or "").lower()
    for m in re.finditer(r"\bв(?:о)?\s+((?:[а-яёa-z\-]+\s+){0,4}[а-яёa-z\-]+)", low):
        toks = [t.strip("-").strip("?!.,") for t in m.group(1).split()]
        while toks and toks[0] in GENERIC_PLACE_WORDS:
            toks.pop(0)
        if not toks:
            continue
        if toks[0] in NON_CITY_WORDS or toks[0] in CITY_MAP:
            continue
        name = " ".join(toks[:3])
        if len(name) >= 3:
            return name
    return None

# Совместимость: старое имя.
extract_unknown_city = extract_place_candidate

# FIX 226: страны в предложном/именительном падеже -> английское имя для геокодинга ("в России" -> Russia).
COUNTRY_MAP = {
    "россии": "Russia", "россия": "Russia", "казахстане": "Kazakhstan", "казахстан": "Kazakhstan",
    "беларуси": "Belarus", "беларусь": "Belarus", "белоруссии": "Belarus", "белоруссия": "Belarus",
    "украине": "Ukraine", "украина": "Ukraine", "грузии": "Georgia", "грузия": "Georgia",
    "армении": "Armenia", "армения": "Armenia", "азербайджане": "Azerbaijan", "азербайджан": "Azerbaijan",
    "узбекистане": "Uzbekistan", "узбекистан": "Uzbekistan", "киргизии": "Kyrgyzstan", "киргизия": "Kyrgyzstan",
    "кыргызстане": "Kyrgyzstan", "кыргызстан": "Kyrgyzstan", "таджикистане": "Tajikistan", "таджикистан": "Tajikistan",
    "туркменистане": "Turkmenistan", "туркменистан": "Turkmenistan", "туркмении": "Turkmenistan", "туркмения": "Turkmenistan",
    "молдове": "Moldova", "молдова": "Moldova", "молдавии": "Moldova", "молдавия": "Moldova",
    "латвии": "Latvia", "латвия": "Latvia", "литве": "Lithuania", "литва": "Lithuania",
    "эстонии": "Estonia", "эстония": "Estonia", "польше": "Poland", "польша": "Poland",
    "германии": "Germany", "германия": "Germany", "франции": "France", "франция": "France",
    "италии": "Italy", "италия": "Italy", "испании": "Spain", "испания": "Spain",
    "турции": "Turkey", "турция": "Turkey", "египте": "Egypt", "египет": "Egypt",
    "таиланде": "Thailand", "таиланд": "Thailand", "китае": "China", "китай": "China",
    "японии": "Japan", "япония": "Japan", "корее": "South Korea", "корея": "South Korea",
    "индии": "India", "индия": "India", "сша": "United States", "америке": "United States", "америка": "United States",
    "канаде": "Canada", "канада": "Canada", "бразилии": "Brazil", "бразилия": "Brazil",
    "австралии": "Australia", "австралия": "Australia", "израиле": "Israel", "израиль": "Israel",
    "оаэ": "United Arab Emirates", "эмиратах": "United Arab Emirates",
    "великобритании": "United Kingdom", "великобритания": "United Kingdom", "англии": "United Kingdom", "англия": "United Kingdom",
    "греции": "Greece", "греция": "Greece", "чехии": "Czechia", "чехия": "Czechia",
    "финляндии": "Finland", "финляндия": "Finland", "швеции": "Sweden", "швеция": "Sweden",
    "норвегии": "Norway", "норвегия": "Norway", "дании": "Denmark", "дания": "Denmark",
    "нидерландах": "Netherlands", "нидерланды": "Netherlands", "голландии": "Netherlands", "голландия": "Netherlands",
    "бельгии": "Belgium", "бельгия": "Belgium", "австрии": "Austria", "австрия": "Austria",
    "швейцарии": "Switzerland", "швейцария": "Switzerland", "португалии": "Portugal", "португалия": "Portugal",
    "ирландии": "Ireland", "ирландия": "Ireland", "исландии": "Iceland", "исландия": "Iceland",
    "монголии": "Mongolia", "монголия": "Mongolia", "вьетнаме": "Vietnam", "вьетнам": "Vietnam",
    "иране": "Iran", "иран": "Iran", "ираке": "Iraq", "ирак": "Iraq", "сирии": "Syria", "сирия": "Syria",
    "мексике": "Mexico", "мексика": "Mexico", "аргентине": "Argentina", "аргентина": "Argentina",
    "чили": "Chile", "перу": "Peru", "новой зеландии": "New Zealand", "новая зеландия": "New Zealand",
    "саудовской аравии": "Saudi Arabia", "саудовская аравия": "Saudi Arabia",
    "катаре": "Qatar", "катар": "Qatar", "кувейте": "Kuwait", "кувейт": "Kuwait",
    "омане": "Oman", "оман": "Oman", "йемене": "Yemen", "йемен": "Yemen",
    "эфиопии": "Ethiopia", "эфиопия": "Ethiopia", "кении": "Kenya", "кения": "Kenya", "юар": "South Africa",
}

def _normalize_place_word(w):
    """FIX 226: предложный падеж -> именительный: 'новгороде'->'новгород', 'свердловской'->'свердловская', 'краснодарском'->'краснодарский'."""
    if w in GENERIC_TO_NOMINATIVE:
        return GENERIC_TO_NOMINATIVE[w]
    out = []
    for p in w.split("-"):
        if p in GENERIC_TO_NOMINATIVE:
            out.append(GENERIC_TO_NOMINATIVE[p])
        elif len(p) > 3 and p.endswith("ой"):
            out.append(p[:-2] + "ая")
        elif len(p) > 3 and p.endswith("ском"):
            out.append(p[:-2] + "ий")
        elif len(p) > 3 and p.endswith("цком"):
            out.append(p[:-3] + "кий")
        elif len(p) > 3 and p.endswith("ем"):
            out.append(p[:-2] + "ий")
        elif len(p) > 3 and p.endswith("ом"):
            out.append(p[:-2])
        elif len(p) > 3 and p.endswith("е"):
            out.append(p[:-1])
        elif len(p) > 3 and p.endswith("у"):
            out.append(p[:-1])
        elif len(p) > 3 and p.endswith("ю"):
            out.append(p[:-1])
        elif len(p) > 3 and p.endswith("и") and p not in ("сочи", "тбилиси"):
            out.append(p[:-1] + "ь")
        else:
            out.append(p)
    return "-".join(out)

def _place_query_variants(name):
    """FIX 226: варианты запроса для геокодинга: страна по карте, без общих слов, как есть, в именительном падеже."""
    low = (name or "").lower().strip()
    variants = []
    if low in COUNTRY_MAP:
        variants.append(COUNTRY_MAP[low])
    toks = low.split()
    dropped = list(toks)
    while dropped and dropped[0] in GENERIC_PLACE_WORDS:
        dropped.pop(0)
    dropped_name = " ".join(dropped)
    if dropped_name and dropped_name != low:
        variants.append(dropped_name)
    variants.append(name)
    norm = " ".join(_normalize_place_word(t) for t in toks)
    if norm.lower() != low and norm not in variants:
        variants.append(norm)
    if dropped_name:
        norm2 = " ".join(_normalize_place_word(t) for t in dropped)
        if norm2 not in variants:
            variants.append(norm2)
    return variants

async def geocode_city(name):
    """FIX 226: координаты по названию через Open-Meteo. Пробуем варианты, пока не найдём. None - место не найдено."""
    for q in _place_query_variants(name):
        try:
            async with aiohttp.ClientSession(headers={"User-Agent": "EfkaBot/1.0"}) as s:
                async with s.get(f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=ru&format=json", timeout=10) as r:
                    geo = await r.json()
            if geo.get("results"):
                return geo["results"][0]["latitude"], geo["results"][0]["longitude"]
        except Exception:
            continue
    return None

def parse_city_from_text(text):
    # "Какая погода сейчас в Тюмени?" -> ("Tyumen", "Тюмени")
    # "Погода в Москве" -> ("Moscow", "Москве")
    low = (text or "").lower()
    _known = find_known_city(low)
    if _known:
        return _known
    # "в <Место>" - любое место: город, село, деревня, хутор, область, край, страна (FIX 226)
    _cand = extract_place_candidate(low)
    if _cand:
        return (_cand, title_place(_cand))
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
        _COORDS = {"Tyumen": (57.15, 65.54), "Moscow": (55.75, 37.61), "Saint Petersburg": (59.93, 30.33), "Novosibirsk": (55.00, 82.95), "Yekaterinburg": (56.83, 60.60), "Kazan": (55.78, 49.12), "Sochi": (43.58, 39.72), "Krasnodar": (45.03, 38.97), "Omsk": (54.98, 73.36), "Chelyabinsk": (55.16, 61.40), "Samara": (53.19, 50.15), "Ufa": (54.73, 55.95), "Krasnoyarsk": (56.01, 92.86), "Perm": (58.01, 56.29), "Voronezh": (51.67, 39.18), "Volgograd": (48.70, 44.51), "Surgut": (61.25, 73.39), "Khanty-Mansiysk": (61.00, 69.00), "Kurgan": (55.45, 65.33), "Gubakha": (58.85, 57.58)}
        _latlon = _COORDS.get(str(city_en))
        async with aiohttp.ClientSession(headers={"User-Agent": "EfkaBot/1.0"}) as s:
            lat = lon = None
            if _latlon:
                lat, lon = _latlon
            else:
                # FIX 225: геокодинг - в одной функции geocode_city, а не копипастой.
                _g = await geocode_city(city_en)
                lat, lon = _g if _g else (None, None)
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
                        _disp = display_place(str(city))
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
                    _disp2 = display_place(str(city))
                return f"Погода в {_disp2}: {temp}°C (ощущается {feels}°C)\n{desc}\nВлажность: {hum}% | Ветер: {wind} км/ч\n\n{wear}"
    except Exception as e:
        return f"Не смогла узнать погоду... ({e}) Попробуй позже!"
