"""What Apple Calendar and Outlook read: the iCalendar format, described by RFC 5545."""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256

from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarView
from src.domain.model.restock_list import RestockEvent
from src.domain.model.text import one_line

MEDIA_TYPE = "text/calendar"
# In bytes, without the line break.
MAX_LINE = 75
# The format wants something in every calendar. This describes the hours of France, which nobody
# sees, so that a calendar accepts the address even when there is nothing to buy.
FRANCE = """\
BEGIN:VTIMEZONE
TZID:Europe/Paris
BEGIN:STANDARD
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
END:DAYLIGHT
END:VTIMEZONE""".splitlines()


@dataclass(frozen=True)
class _Text:
    # Without a comma: some calendars would show the \ that the format puts before it.
    calendar: str
    event: str
    to_buy: str
    code: str
    latest: str


TEXTS = {
    Language.FRENCH: _Text(
        calendar="WDAWT\u00a0: compléments à racheter",
        event="Réapprovisionnement des compléments alimentaires",
        to_buy="À racheter\u00a0:",
        code="Code promo\u00a0:",
        latest="La liste à jour\u00a0:",
    ),
    Language.ENGLISH: _Text(
        calendar="WDAWT: supplements to buy",
        event="Food supplements to buy again",
        to_buy="To buy:",
        code="Promo code:",
        latest="The latest list:",
    ),
}


def write_calendar(view: CalendarView, *, alone: bool, site_url: str, now: datetime) -> str:
    """`alone` is for a file with the event, that nobody subscribes to.

    Outlook could open it as one more calendar if it had the name of a calendar.
    """
    name = _escape(TEXTS[view.language].calendar)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//WDAWT//Restocks//EN",
        "METHOD:PUBLISH",
    ]
    if not alone:
        lines += [
            # The first one is the standard, and the second one what most calendars read.
            f"NAME:{name}",
            f"X-WR-CALNAME:{name}",
            # How often to come back. Outlook and Apple Calendar have the last word.
            "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
            "X-PUBLISHED-TTL:PT1H",
            *FRANCE,
        ]
    if view.event is not None:
        lines += _event(view.event, view, site_url, now)
    return "".join(f"{_fold(line)}\r\n" for line in [*lines, "END:VCALENDAR"])


def _event(event: RestockEvent, view: CalendarView, site_url: str, now: datetime) -> list[str]:
    # Always the same event, so a calendar moves the one it has instead of adding another, even when
    # the address changes. The identifier of the user alone would lead to their profile.
    calendar = view.calendar
    source = f"{calendar.user_id} {calendar.created_at:%Y%m%d%H%M%S%f}"
    uid = sha256(source.encode()).hexdigest()[:32]
    return [
        "BEGIN:VEVENT",
        f"UID:{uid}@wdawt",
        f"DTSTAMP:{now:%Y%m%dT%H%M%SZ}",
        # Grows with time: a calendar ignores a file that is not newer than the event it has.
        f"SEQUENCE:{int(now.timestamp()) // 60}",
        # Days without hours: the whole day, wherever the user is.
        f"DTSTART;VALUE=DATE:{event.day:%Y%m%d}",
        f"DTEND;VALUE=DATE:{event.day + timedelta(days=1):%Y%m%d}",
        f"SUMMARY:{_escape(TEXTS[view.language].event)}",
        f"DESCRIPTION:{_escape(_description(event, view.language, site_url))}",
        # Nobody is busy because of it. Outlook reads its own line.
        "TRANSP:TRANSPARENT",
        "X-MICROSOFT-CDO-BUSYSTATUS:FREE",
        "END:VEVENT",
    ]


def _description(event: RestockEvent, language: Language, site_url: str) -> str:
    """Without the days of stock left: they would be wrong as soon as the next day."""
    text = TEXTS[language]
    paragraphs = [text.to_buy]
    for item in event.items:
        supplement = item.supplement
        lines = [one_line(supplement.name)]
        if supplement.purchase_url:
            lines.append(supplement.purchase_url)
        if supplement.affiliate_code:
            lines.append(f"{text.code} {one_line(supplement.affiliate_code)}")
        paragraphs.append("\n".join(lines))
    paragraphs.append(f"{text.latest}\n{site_url.rstrip('/')}/me")
    return "\n\n".join(paragraphs)


def _escape(text: str) -> str:
    return re.sub(r"([\\;,])", r"\\\1", text).replace("\n", "\\n")


def _fold(line: str) -> str:
    """Cuts a long line, never in the middle of a character. A space starts what follows."""
    lines, start, size = [], 0, 0
    for index, character in enumerate(line):
        length = len(character.encode())
        if size + length > MAX_LINE:
            lines.append(line[start:index])
            start, size = index, 1
        size += length
    return "\r\n ".join([*lines, line[start:]])
