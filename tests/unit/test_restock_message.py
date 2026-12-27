"""What the restock e-mail says. The integration tests send it for real."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from src.adapters.smtp.days import long_day, short_day
from src.adapters.smtp.restock_message import compose_restock
from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus
from src.domain.model.restock_email import RestockEmail
from src.domain.model.restock_list import RestockEvent, ToBuy
from tests.unit.helpers import ALICE, a_supplement

SENDER = "no-reply@mail.front.example"
CALENDAR = "https://front.example/calendar#token=a-token"
TODAY = date(2026, 12, 24)
SHOP = "https://shop.example/d3?size=90&ref=1"


def item(name: str, days_left: int, url: str | None = None, code: str | None = None) -> ToBuy:
    supplement = replace(a_supplement(ALICE, name), purchase_url=url, affiliate_code=code)
    return ToBuy(supplement, TODAY + timedelta(days=days_left), days_left, emailed_at=None)


OMEGA = item("Oméga-3", -3, "https://shop.example/omega-3")
VITAMIN = item("Vitamine D3", 5, SHOP, "CAMILLE10")
MAGNESIUM = item("Magnésium", 25)


def an_email(
    *items: ToBuy,
    new: tuple[ToBuy, ...] | None = None,
    language: Language = Language.FRENCH,
    status: CalendarStatus = CalendarStatus.NOT_ADDED,
) -> RestockEmail:
    return RestockEmail(
        to="camille@example.com",
        username="Camille",
        language=language,
        threshold_days=30,
        event=RestockEvent(TODAY + timedelta(days=1), items),
        new=items if new is None else new,
        calendar_status=status,
        file_date=date(2027, 1, 11),
        calendar_url=CALENDAR,
        program_url="https://front.example/me",
        settings_url="https://front.example/settings#reminders",
    )


def parts(email: RestockEmail) -> tuple[str, str]:
    """The text version and the HTML version, as they are read."""
    text, page = compose_restock(email, SENDER).iter_parts()
    return text.get_content(), page.get_content()


def test_the_text_in_french() -> None:
    text, _ = parts(an_email(OMEGA, VITAMIN, MAGNESIUM))

    assert (
        text.replace("\N{NO-BREAK SPACE}", " ")
        == """\
Bonjour Camille,

Ces compléments sont passés sous ton seuil de 30 jours. Les plus urgents sont en premier.

Oméga-3
En rupture. Rupture estimée au 21 décembre.
Racheter : https://shop.example/omega-3

Vitamine D3
Reste 5 jours. Rupture estimée au 29 décembre.
Racheter : https://shop.example/d3?size=90&ref=1
Code promo : CAMILLE10

Magnésium
Reste 25 jours. Rupture estimée au 18 janvier.

Mets le rappel dans ton calendrier
Vendredi 25 décembre
Dans Apple Calendrier ou Outlook. Tu l'ajoutes une seule fois : la date et la liste suivront \
ensuite tes achats.
Ajouter à mon calendrier :
https://front.example/calendar#token=a-token

Tu en as racheté ?
Note ton achat pour mettre la liste à jour :
https://front.example/me

Tu reçois cet e-mail parce que les rappels par e-mail sont activés sur ton compte.
Changer le seuil ou les désactiver :
https://front.example/settings#reminders

What Drugs Are We Taking, front.example
"""
    )


def test_the_text_in_english() -> None:
    text, _ = parts(an_email(OMEGA, VITAMIN, language=Language.ENGLISH))

    assert text.startswith("""\
Hello Camille,

These supplements are now below your 30-day threshold. The most urgent ones come first.

Oméga-3
Out of stock. Ran out around December 21.
Buy again: https://shop.example/omega-3

Vitamine D3
5 days left. Runs out around December 29.
Buy again: https://shop.example/d3?size=90&ref=1
Promo code: CAMILLE10

Put the reminder in your calendar
Friday, December 25
""")


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize("status", list(CalendarStatus))
def test_both_versions_say_the_same(status: CalendarStatus, language: Language) -> None:
    text, page = parts(an_email(OMEGA, VITAMIN, language=language, status=status))

    assert f'<html lang="{language}">' in page
    assert text.count(CALENDAR) == page.count(f'href="{CALENDAR}"') == 1
    for url in ("https://front.example/me", "https://front.example/settings#reminders"):
        assert f"\n{url}\n" in text
        assert f'<a href="{url}"' in page
    assert f'<a href="{SHOP.replace("&", "&amp;")}"' in page
    for version in (text, page):
        assert version.count("CAMILLE10") == 1
        assert "What Drugs Are We Taking, front.example" in version
        assert "$" not in version
        assert "None" not in version


@pytest.mark.parametrize(
    ("status", "title", "link", "is_button"),
    [
        (
            CalendarStatus.NOT_ADDED,
            "Mets le rappel dans ton calendrier",
            "Ajouter à mon calendrier",
            True,
        ),
        (
            CalendarStatus.CONNECTED,
            "Dans ton calendrier",
            "Il n&#x27;y est pas\N{NO-BREAK SPACE}? Ajoute-le de nouveau",
            False,
        ),
        (
            CalendarStatus.FILE_ADDED,
            "Déjà dans ton calendrier",
            "Relier mon calendrier pour qu&#x27;il se mette à jour tout seul",
            False,
        ),
        (
            CalendarStatus.FILE_OUTDATED,
            "La date a changé",
            "Mettre mon calendrier à jour",
            True,
        ),
    ],
)
def test_what_is_left_to_do_with_the_calendar(
    status: CalendarStatus, title: str, link: str, is_button: bool
) -> None:
    text, page = parts(an_email(VITAMIN, status=status))

    assert f">{title}</p>" in page
    assert f">{link}</a>" in page
    # The only other button leads to a shop: it is outlined.
    assert ("background:#047857;border-radius:8px;" in page) == is_button
    assert "Vendredi 25 décembre" in page
    assert ("indique encore le lundi 11 janvier." in text) == (
        status is CalendarStatus.FILE_OUTDATED
    )


@pytest.mark.parametrize(
    ("language", "subject", "introduction"),
    [
        (
            Language.FRENCH,
            "Magnésium\N{NO-BREAK SPACE}: à réapprovisionner",
            "Magnésium passe sous ton seuil de 30 jours. Voici tous tes compléments à"
            " réapprovisionner en ce moment.",
        ),
        (
            Language.ENGLISH,
            "Magnésium: time to buy more",
            "Magnésium is now below your 30-day threshold. Here are all the supplements you need"
            " to buy again at the moment.",
        ),
    ],
)
def test_a_single_newcomer_is_named(language: Language, subject: str, introduction: str) -> None:
    email = an_email(OMEGA, VITAMIN, MAGNESIUM, new=(MAGNESIUM,), language=language)

    assert compose_restock(email, SENDER)["Subject"] == subject
    for version in parts(email):
        assert introduction in version
        assert "Oméga-3" in version


@pytest.mark.parametrize(
    ("language", "subject"),
    [
        (Language.FRENCH, "3 compléments à réapprovisionner"),
        (Language.ENGLISH, "3 supplements to buy again"),
    ],
)
def test_several_newcomers_are_counted_with_the_others(language: Language, subject: str) -> None:
    email = an_email(OMEGA, VITAMIN, MAGNESIUM, new=(VITAMIN, MAGNESIUM), language=language)

    assert compose_restock(email, SENDER)["Subject"] == subject


@pytest.mark.parametrize(
    ("days_left", "french", "english", "color"),
    [
        (-1, "En rupture", "Out of stock", "#a8211f"),
        (0, "En rupture", "Out of stock", "#a8211f"),
        (1, "Reste 1 jour", "1 day left", "#7a4300"),
        (7, "Reste 7 jours", "7 days left", "#7a4300"),
        (8, "Reste 8 jours", "8 days left", "#14161f"),
    ],
)
def test_how_urgent_it_is(days_left: int, french: str, english: str, color: str) -> None:
    for language, left in ((Language.FRENCH, french), (Language.ENGLISH, english)):
        text, page = parts(an_email(item("Zinc", days_left), language=language))

        assert f"\n{left}. " in text
        assert ("Ran out around" in text) is (language is Language.ENGLISH and days_left <= 0)
        assert f'color:{color};font-size:15px;line-height:22px;font-weight:700;">{left}<' in page


def test_a_name_cannot_add_anything() -> None:
    evil = item("<b>$url</b>\r\nBcc: spy@evil.example", 5, code="<i>10")
    email = replace(an_email(evil), username="<Camille>")
    message = compose_restock(email, SENDER)

    assert message["Subject"] == (
        "<b>$url</b> Bcc: spy@evil.example\N{NO-BREAK SPACE}: à réapprovisionner"
    )
    assert message["Bcc"] is None
    _, page = parts(email)
    assert "&lt;b&gt;$url&lt;/b&gt; Bcc: spy@evil.example</td>" in page
    assert "&lt;i&gt;10</b>" in page
    assert "Bonjour &lt;Camille&gt;</h1>" in page


def test_the_message_is_ready_for_any_server() -> None:
    message = compose_restock(an_email(OMEGA), SENDER)

    assert message.as_bytes().isascii()
    assert message["To"] == "camille@example.com"
    assert message["Auto-Submitted"] == "auto-generated"
    # Otherwise, Mailjet would see the address of the calendar.
    assert message["X-Mailjet-TrackClick"] == "0"


@pytest.mark.parametrize(
    ("day", "short", "long", "english"),
    [
        (date(2027, 2, 1), "1er février", "lundi 1er février", "Monday, February 1"),
        (date(2027, 8, 22), "22 août", "dimanche 22 août", "Sunday, August 22"),
    ],
)
def test_the_days(day: date, short: str, long: str, english: str) -> None:
    assert short_day(day, Language.FRENCH) == short
    assert long_day(day, Language.FRENCH) == long
    assert long_day(day, Language.ENGLISH) == english
