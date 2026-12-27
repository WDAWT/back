"""What Apple Calendar and Outlook receive."""

import re
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus, CalendarView, RestockCalendar
from src.domain.model.restock_list import RestockEvent, ToBuy
from src.entrypoints.api.icalendar import write_calendar
from tests.unit.helpers import ALICE, BOB, a_supplement

NOW = datetime(2026, 12, 24, 7, 5, 9, tzinfo=UTC)
CALENDAR = RestockCalendar(ALICE.id, "a-secret-token", NOW)


def item(name: str, url: str | None = None, code: str | None = None) -> ToBuy:
    supplement = replace(a_supplement(ALICE, name), purchase_url=url, affiliate_code=code)
    return ToBuy(supplement, date(2026, 12, 29), days_left=5, emailed_at=NOW)


def write(
    *items: ToBuy,
    language: Language = Language.FRENCH,
    calendar: RestockCalendar = CALENDAR,
    now: datetime = NOW,
    alone: bool = False,
) -> str:
    event = RestockEvent(date(2026, 12, 31), items) if items else None
    view = CalendarView(calendar, CalendarStatus.CONNECTED, language, event)
    return write_calendar(view, alone=alone, site_url="https://front.example/", now=now)


def read(calendar: str) -> dict[str, str]:
    """The lines of the event, unfolded, by name. Without event, an empty dictionary."""
    unfolded = calendar.replace("\r\n ", "")
    event = re.search("BEGIN:VEVENT\r\n(.*)\r\nEND:VEVENT", unfolded, re.DOTALL)
    return dict(line.split(":", 1) for line in event[1].split("\r\n")) if event else {}


def test_the_event_in_french() -> None:
    omega = item("Oméga-3", "https://shop.example/omega-3")
    vitamin = item("Vitamine D3", "https://shop.example/d3", "CAMILLE10")

    event = read(write(omega, vitamin, item("Zinc")))

    assert re.fullmatch("[0-9a-f]{32}@wdawt", event.pop("UID"))
    assert int(event.pop("SEQUENCE")) * 60 == NOW.replace(second=0).timestamp()
    assert event == {
        "DTSTAMP": "20261224T070509Z",
        # The end is the day after: it is not part of the event.
        "DTSTART;VALUE=DATE": "20261231",
        "DTEND;VALUE=DATE": "20270101",
        "SUMMARY": "Réapprovisionnement des compléments alimentaires",
        "DESCRIPTION": (
            r"À racheter :\n\n"
            r"Oméga-3\nhttps://shop.example/omega-3\n\n"
            r"Vitamine D3\nhttps://shop.example/d3\nCode promo : CAMILLE10\n\n"
            r"Zinc\n\n"
            r"La liste à jour :\nhttps://front.example/me"
        ).replace(" :", "\N{NO-BREAK SPACE}:"),
        "TRANSP": "TRANSPARENT",
        "X-MICROSOFT-CDO-BUSYSTATUS": "FREE",
    }


def test_the_event_in_english() -> None:
    calendar = write(item("Zinc", code="ZINC5"), language=Language.ENGLISH)

    assert "\r\nX-WR-CALNAME:WDAWT: supplements to buy\r\n" in calendar
    event = read(calendar)
    assert event["SUMMARY"] == "Food supplements to buy again"
    assert event["DESCRIPTION"] == (
        r"To buy:\n\nZinc\nPromo code: ZINC5\n\nThe latest list:\nhttps://front.example/me"
    )


def test_an_empty_calendar_is_still_a_calendar() -> None:
    calendar = write()

    assert calendar.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:")
    for line in ("METHOD:PUBLISH", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"):
        assert f"\r\n{line}\r\n" in calendar
    assert calendar.endswith("END:VTIMEZONE\r\nEND:VCALENDAR\r\n")
    assert read(calendar) == {}


def test_a_calendar_moves_the_event_it_already_has() -> None:
    before = read(write(item("Zinc")))
    after = read(write(item("Whey"), now=NOW + timedelta(hours=1)))

    assert before["UID"] == after["UID"]
    assert int(before["SEQUENCE"]) < int(after["SEQUENCE"]) < 2**31
    # The file that they add again, even after changing the address.
    changed = replace(CALENDAR, token="another-token")
    assert read(write(item("Zinc"), calendar=changed, alone=True))["UID"] == before["UID"]


def test_nothing_in_the_calendar_leads_to_the_account_or_to_the_address() -> None:
    calendar = write(item("Zinc"))

    assert CALENDAR.token not in calendar
    assert str(ALICE.id) not in calendar
    # Someone who knows the identifier of a user cannot find it there either.
    uid = read(calendar)["UID"]
    later = replace(CALENDAR, created_at=NOW + timedelta(microseconds=1))
    assert read(write(item("Zinc"), calendar=later))["UID"] != uid
    assert read(write(item("Zinc"), calendar=replace(CALENDAR, user_id=BOB.id)))["UID"] != uid


def test_a_file_with_the_event_is_not_one_more_calendar() -> None:
    lines = write(item("Zinc"), alone=True).split("\r\n")

    # Outlook opens the event itself only without a name for the calendar.
    assert lines[:5] == [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//WDAWT//Restocks//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
    ]
    assert lines[-3:] == ["END:VEVENT", "END:VCALENDAR", ""]


def test_a_long_line_is_cut_between_two_characters() -> None:
    name = "Zinc 🍀 é" * 40

    calendar = write(item(name))

    assert max(len(line.encode()) for line in calendar.split("\r\n")) == 75
    assert "\n" not in calendar.replace("\r\n", "")
    assert name in read(calendar)["DESCRIPTION"]


def test_a_name_cannot_add_anything_to_the_calendar() -> None:
    evil = item("A; B, C\\D\r\nEND:VEVENT\u2028X", "https://shop.example/a;b,c", "1\n2")

    calendar = write(evil)

    assert calendar.count("END:VEVENT") == 2
    assert calendar.count("\r\nEND:VEVENT") == 1
    description = read(calendar)["DESCRIPTION"]
    assert r"A\; B\, C\\D END:VEVENT X\nhttps://shop.example/a\;b\,c\n" in description
    assert "1 2" in description
