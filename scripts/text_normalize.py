#!/usr/bin/env python3
"""
03 — быстрый нормализатор для телефонного TTS (русский). Версия 2.

Почему свой: runorm (192-714 мс) путает тысячи и коверкает ИНН/№; здесь 0.3-1 мс
и предсказуемое поведение на домене поддержки.

Схема: normalize(text) -> ruaccent (ударения/ё) -> TTS.
"""
import re
import time

from num2words import num2words

DIGITS = dict(zip("0123456789", ("ноль", "один", "два", "три", "четыре",
                                 "пять", "шесть", "семь", "восемь", "девять")))
LETTERS = {"А": "а", "Б": "бэ", "В": "вэ", "Г": "гэ", "Д": "дэ", "Е": "е", "Ж": "жэ",
           "З": "зэ", "И": "и", "К": "ка", "Л": "эль", "М": "эм", "Н": "эн", "О": "о",
           "П": "пэ", "Р": "эр", "С": "эс", "Т": "тэ", "У": "у", "Ф": "эф", "Х": "ха",
           "Ц": "цэ", "Ч": "че", "Ш": "ша", "Щ": "ща", "Э": "э", "Ю": "ю", "Я": "я"}
MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля",
              "августа", "сентября", "октября", "ноября", "декабря"]


def plural(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 14:
        return many
    n %= 10
    return one if n == 1 else few if 2 <= n <= 4 else many


def num(n, gender="m"):
    s = num2words(int(n), lang="ru")
    if gender == "f":
        s = re.sub(r"\bодин\b", "одна", s)
        s = re.sub(r"\bдва\b", "две", s)
    return s


def digitwise(s):
    return " ".join(DIGITS[c] for c in s if c.isdigit())


def ordinal_genitive(n):
    """31 -> 'тридцать первого' (родительный падеж для даты)."""
    s = num2words(int(n), lang="ru", to="ordinal")
    s = re.sub(r"третий$", "третьего", s)
    s = re.sub(r"ий$", "ьего", s) if s.endswith("ий") else s
    s = re.sub(r"ый$", "ого", s)
    s = re.sub(r"ой$", "ого", s)
    return s


# --- единицы измерения: (регексп, gender числа, формы)
UNITS = [
    (r"дн(?:ей|я|ь)", "m", ("день", "дня", "дней")),
    (r"час(?:ов|а)?", "m", ("час", "часа", "часов")),
    (r"мин(?:ут[уы]?)?\.?", "f", ("минуту", "минуты", "минут")),
    (r"рубл(?:ей|я|ь)", "m", ("рубль", "рубля", "рублей")),
    (r"коп(?:еек|ейки|ейка)", "f", ("копейка", "копейки", "копеек")),
    (r"недел(?:ь|и|ю)", "f", ("неделю", "недели", "недель")),
    (r"месяц(?:ев|а)?", "m", ("месяц", "месяца", "месяцев")),
    (r"рабоч(?:их|ие|ий)\s+дн(?:ей|я|ь)", "m", ("рабочий день", "рабочих дня", "рабочих дней")),
]

PHONE = re.compile(r"\+?7[\s\-]?\(?(\d{3})\)?[\s\-]?(\d{3})[\s\-]?(\d{2})[\s\-]?(\d{2})")
ORDER_NO = re.compile(r"(?:№|N\s|номер[ау]?\s*)\s*([0-9][0-9\-]*)", re.I)
CODE_LETTER = re.compile(r"\b(\d{2,6})-([А-ЯЁ])\b")
MONEY = re.compile(r"(\d[\d\s\u00a0]*)(?:[.,](\d{1,2}))?\s*(?:₽|рублей|рубля|рубль|руб\.)")
PERCENT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
DATE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")
TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")
THOUSANDS = re.compile(r"\b\d{1,3}(?:[ \u00a0]\d{3})+\b")
UNIT_NUM = re.compile(r"\b(\d+)\s+(%s)\b" % "|".join(u[0] for u in UNITS))
ABBR = {
    "ИНН": "и н н", "ОГРН": "о г э р эн", "КПП": "к п п", "ИП": "и пэ",
    "ООО": "о о о", "АО": "а о", "ПАО": "п а о", "ПВЗ": "пэ вэ зэ",
    "ул.": "улица", "кв.": "квартира", "т.е.": "то есть", "т.к.": "так как",
    "т.д.": "так далее", "ч.": "часов", "г.": "года",
}


def money(rub, kop):
    out = "%s %s" % (num(rub, "m"), plural(rub, "рубль", "рубля", "рублей"))
    if kop:
        out += " %s %s" % (num(kop, "f"), plural(kop, "копейка", "копейки", "копеек"))
    return out


def normalize(text):
    t = text

    def phone_sub(m):
        d = "".join(m.groups())
        return "семь " + " ".join(DIGITS[c] for c in d)

    t = PHONE.sub(phone_sub, t)

    def order_sub(m):
        return "номер " + digitwise(m.group(1))

    def code_sub(m):
        return "%s %s" % (num(int(m.group(1))), LETTERS.get(m.group(2), m.group(2).lower()))

    t = CODE_LETTER.sub(code_sub, t)
    t = ORDER_NO.sub(order_sub, t)

    def money_sub(m):
        rub = int(re.sub(r"\D", "", m.group(1)) or 0)
        kop = int(m.group(2)) if m.group(2) else 0
        if m.group(2) and len(m.group(2)) == 1:
            kop *= 10
        return money(rub, kop)

    t = MONEY.sub(money_sub, t)

    def date_sub(m):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            return m.group(0)
        return "%s %s %s года" % (ordinal_genitive(d), MONTHS_GEN[mo - 1],
                                  num2words(y, lang="ru", to="ordinal").replace("ый", "ого").replace("ой", "ого"))

    t = DATE.sub(date_sub, t)

    def time_sub(m):
        h, mm = int(m.group(1)), m.group(2)
        return "%s %s" % (num(h), "ноль ноль" if mm == "00" else digitwise(mm))

    t = TIME.sub(time_sub, t)

    t = PERCENT.sub(lambda m: "%s %s" % (
        num(float(m.group(1).replace(",", "."))),
        plural(int(float(m.group(1).replace(",", "."))), "процент", "процента", "процентов")), t)

    for k, v in ABBR.items():
        t = re.sub(r"(?<![а-яА-ЯёЁ])%s(?![а-яА-ЯёЁ])" % re.escape(k), v, t)

    # число + единица измерения (согласование падежа)
    def unit_sub(m):
        n = int(m.group(1))
        unit = m.group(2)
        for pattern, gender, forms in UNITS:
            if re.fullmatch(pattern, unit):
                return "%s %s" % (num(n, gender), plural(n, *forms))
        return m.group(0)

    t = UNIT_NUM.sub(unit_sub, t)

    t = THOUSANDS.sub(lambda m: num(int(re.sub(r"\D", "", m.group(0)))), t)

    def int_sub(m):
        s = m.group(0)
        n = int(s)
        if len(s) > 9 or (len(s) > 1 and s.startswith("0")):
            return digitwise(s)
        return num(n)

    t = re.sub(r"\b\d+\b", int_sub, t)
    t = t.replace("№", " номер ")
    return re.sub(r"\s+", " ", t).strip()


CASES = [
    "Заказ №1423 доставлен в 18:00, сумма 2 500 ₽.",
    "Курьер не дозвонился по +7 912 345-67-89, перенос на 3 марта.",
    "Ваш заказ на 12 990 рублей будет в пункте выдачи с 9 до 21 ч.",
    "Скидка 15% действует до 31.12.2026, промокод NEWYEAR.",
    "Замок на двери сломан, нужна замена по гарантии.",
    "ИП Иванов А.А., ИНН 7712345678, оплата по счёту № 42-Б.",
    "Возврат 1 560,50 ₽ придёт на карту в течение 3 рабочих дней.",
]

if __name__ == "__main__":
    print("=" * 78)
    print("НОРМАЛИЗАТОР v2")
    print("=" * 78)
    total = 0.0
    for src in CASES:
        t0 = time.perf_counter()
        out = normalize(src)
        el = (time.perf_counter() - t0) * 1000
        total += el
        print("\nИСХОДНОЕ : %s" % src)
        print("НОРМАЛ.  : %s" % out)
        print("время    : %.2f мс" % el)
    print("\nсреднее время: %.2f мс на фразу" % (total / len(CASES)))
