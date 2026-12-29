"""Turn the dates and times people write into the values date and time inputs accept.

A browser silently drops anything but the ISO form ("2015-04-21", "22:19"), leaving the
field empty, so the text is converted first and refused when its meaning is not certain.
"""

import re
from datetime import date, datetime, time

PICKER_FORMATS = {
    "date": "YYYY-MM-DD, such as 2015-04-21",
    "time": "HH:MM in 24-hour time, such as 22:19",
    "datetime-local": "YYYY-MM-DDTHH:MM, such as 2015-04-21T22:19",
    "month": "YYYY-MM, such as 2015-04",
    "week": "YYYY-Www, such as 2015-W17",
}

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y")
_TIME_FORMATS = ("%H:%M", "%H:%M:%S", "%I:%M %p", "%I:%M:%S %p", "%I %p")
_MONTH_FORMATS = ("%Y-%m", "%Y/%m", "%m/%Y", "%B %Y", "%b %Y")


def _parse(text: str, formats: tuple[str, ...]) -> datetime | None:
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _date(text: str) -> date | None:
    numeric = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", text)
    if numeric:
        first, second, year = map(int, numeric.groups())
        if first <= 12 and second <= 12 and first != second:
            raise ValueError(
                f"{text!r} could be {date(year, first, second)} or {date(year, second, first)}. "
                "Nothing was typed; pass the date as YYYY-MM-DD."
            )
        month, day = (second, first) if first > 12 else (first, second)
        try:
            return date(year, month, day)
        except ValueError:
            return None
    words = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", text.replace(",", " "), flags=re.IGNORECASE)
    found = _parse(" ".join(words.split()), _DATE_FORMATS)
    return found.date() if found else None


def _time(text: str) -> time | None:
    # "10:19AM", "10:19 a.m." -> "10:19 AM"
    text = re.sub(r"\s*([ap])\.?m\.?$", r" \1m", text.strip(), flags=re.IGNORECASE).upper()
    found = _parse(text, _TIME_FORMATS)
    return found.time() if found else None


def _iso_time(value: time) -> str:
    return value.isoformat("seconds" if value.second else "minutes")


def _datetime(text: str) -> str | None:
    try:
        exact = datetime.fromisoformat(text)
    except ValueError:
        exact = None
    if exact is not None and exact.tzinfo is None and re.search(r"\d[T ]\d", text):
        return f"{exact.date()}T{_iso_time(exact.time())}"
    words = text.split()
    for cut in range(1, len(words)):
        clock = _time(" ".join(words[cut:]))
        if clock is None:
            continue
        day = _date(" ".join(words[:cut]).rstrip(","))
        if day is not None:
            return f"{day}T{_iso_time(clock)}"
    return None


def picker_value(input_type: str, text: str) -> str:
    """``text`` as the value an input of this type stores; unchanged for other types.

    Raises ValueError, naming the format to use, when it is not a date or time of that
    kind or could mean two different dates.
    """
    text = text.strip() if input_type in PICKER_FORMATS else text
    if input_type not in PICKER_FORMATS or not text:
        return text
    value: str | None = None
    if input_type == "date":
        day = _date(text)
        value = day.isoformat() if day else None
    elif input_type == "time":
        clock = _time(text)
        value = _iso_time(clock) if clock else None
    elif input_type == "datetime-local":
        value = _datetime(text)
    elif input_type == "month":
        month = _parse(" ".join(text.replace(",", " ").split()), _MONTH_FORMATS)
        value = f"{month:%Y-%m}" if month else None
    elif re.fullmatch(r"\d{4}-W\d{2}", text.upper()):
        value = text.upper()
    if value is None:
        raise ValueError(
            f"{text!r} is not a valid value for this {input_type} field, so nothing was typed. "
            f"Use {PICKER_FORMATS[input_type]}."
        )
    return value
