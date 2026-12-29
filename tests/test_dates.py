"""Dates and times as people write them, converted for date and time inputs."""

import pytest

from browsercontrol.tools._dates import picker_value


@pytest.mark.parametrize(
    ("kind", "text", "value"),
    [
        ("date", "2015-04-21", "2015-04-21"),
        ("date", "04/21/2015", "2015-04-21"),
        ("date", "21.4.2015", "2015-04-21"),
        ("date", "04/04/2015", "2015-04-04"),
        ("date", "April 21st, 2015", "2015-04-21"),
        ("date", "21 Apr 2015", "2015-04-21"),
        ("date", " ", ""),
        ("time", "22:19", "22:19"),
        ("time", "9:05", "09:05"),
        ("time", "10:19AM", "10:19"),
        ("time", "11:37 p.m.", "23:37"),
        ("time", "12 am", "00:00"),
        ("time", "10:19:30", "10:19:30"),
        ("datetime-local", "2015-04-21T22:19", "2015-04-21T22:19"),
        ("datetime-local", "2015-04-21 22:19:00", "2015-04-21T22:19"),
        ("datetime-local", "April 21, 2015, 10:19 PM", "2015-04-21T22:19"),
        ("datetime-local", "04/21/2015 10:19PM", "2015-04-21T22:19"),
        ("month", "April 2015", "2015-04"),
        ("week", "2015-w17", "2015-W17"),
        ("text", " 04/05/2015 ", " 04/05/2015 "),
    ],
)
def test_converts(kind: str, text: str, value: str) -> None:
    assert picker_value(kind, text) == value


@pytest.mark.parametrize(
    ("kind", "text", "message"),
    [
        ("date", "04/05/2015", "could be 2015-04-05 or 2015-05-04"),
        ("date", "02/30/2015", "YYYY-MM-DD"),
        ("date", "soon", "YYYY-MM-DD"),
        ("time", "25:00", "HH:MM"),
        ("datetime-local", "2015-04-21", "YYYY-MM-DDTHH:MM"),
        ("month", "13/2015", "YYYY-MM"),
        ("week", "17", "YYYY-Www"),
    ],
)
def test_refuses(kind: str, text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        picker_value(kind, text)
