"""The e-mail that says what to buy again, and what becomes of the event in the calendar."""

from dataclasses import dataclass
from email.message import EmailMessage
from string import Template
from urllib.parse import urlsplit

from src.adapters.smtp.days import long_day, short_day
from src.adapters.smtp.layout import COLONS, GREETINGS, fill, write
from src.domain.model.email import Language
from src.domain.model.restock_calendar import CalendarStatus
from src.domain.model.restock_email import RestockEmail
from src.domain.model.restock_list import ToBuy
from src.domain.model.stock import REMINDER_NOTICE
from src.domain.model.text import one_line


@dataclass(frozen=True)
class _Calendar:
    title: str
    message: str
    # Leads to the page of the calendar.
    link: str
    # The link is discreet when there is nothing left to do.
    is_button: bool = True


@dataclass(frozen=True)
class _Text:
    # When a single supplement has just reached the threshold, then when there are several.
    subjects: tuple[str, str]
    introductions: tuple[str, str]
    out_of_stock: str
    # For one day, then for more.
    days_left: tuple[str, str]
    # Before that day, then from that day on.
    runs_out: tuple[str, str]
    buy: str
    code: str
    calendars: dict[CalendarStatus, _Calendar]
    bought: tuple[str, str]
    reason: tuple[str, str]


TEXTS = {
    Language.FRENCH: _Text(
        subjects=("$name\u00a0: à réapprovisionner", "$count compléments à réapprovisionner"),
        introductions=(
            "$name passe sous ton seuil de $threshold jours. Voici tous tes compléments à"
            " réapprovisionner en ce moment.",
            "Ces compléments sont passés sous ton seuil de $threshold jours. Les plus urgents sont"
            " en premier.",
        ),
        out_of_stock="En rupture",
        days_left=("Reste $days jour", "Reste $days jours"),
        runs_out=("Rupture estimée au $day", "Rupture estimée au $day"),
        buy="Racheter",
        code="Code promo",
        calendars={
            CalendarStatus.NOT_ADDED: _Calendar(
                "Mets le rappel dans ton calendrier",
                "Dans Apple Calendrier ou Outlook. Tu l'ajoutes une seule fois\u00a0: la date et la"
                " liste suivront ensuite tes achats.",
                "Ajouter à mon calendrier",
            ),
            CalendarStatus.CONNECTED: _Calendar(
                "Dans ton calendrier",
                "La date et la liste se mettent à jour toutes seules\u00a0: tu n'as rien à faire.",
                "Il n'y est pas\u00a0? Ajoute-le de nouveau",
                is_button=False,
            ),
            CalendarStatus.FILE_ADDED: _Calendar(
                "Déjà dans ton calendrier",
                "La date n'a pas changé depuis le fichier que tu as ajouté\u00a0: tu n'as rien à"
                " faire.",
                "Relier mon calendrier pour qu'il se mette à jour tout seul",
                is_button=False,
            ),
            CalendarStatus.FILE_OUTDATED: _Calendar(
                "La date a changé",
                "Le fichier que tu as ajouté indique encore le $file_day.",
                "Mettre mon calendrier à jour",
            ),
        },
        bought=("Tu en as racheté\u00a0?", "Note ton achat pour mettre la liste à jour"),
        reason=(
            "Tu reçois cet e-mail parce que les rappels par e-mail sont activés sur ton compte.",
            "Changer le seuil ou les désactiver",
        ),
    ),
    Language.ENGLISH: _Text(
        subjects=("$name: time to buy more", "$count supplements to buy again"),
        introductions=(
            "$name is now below your $threshold-day threshold. Here are all the supplements you"
            " need to buy again at the moment.",
            "These supplements are now below your $threshold-day threshold. The most urgent ones"
            " come first.",
        ),
        out_of_stock="Out of stock",
        days_left=("$days day left", "$days days left"),
        runs_out=("Runs out around $day", "Ran out around $day"),
        buy="Buy again",
        code="Promo code",
        calendars={
            CalendarStatus.NOT_ADDED: _Calendar(
                "Put the reminder in your calendar",
                "In Apple Calendar or Outlook. You only add it once: the date and the list then"
                " follow your purchases.",
                "Add to my calendar",
            ),
            CalendarStatus.CONNECTED: _Calendar(
                "In your calendar",
                "The date and the list update by themselves: there is nothing to do.",
                "Not there? Add it again",
                is_button=False,
            ),
            CalendarStatus.FILE_ADDED: _Calendar(
                "Already in your calendar",
                "The date is still the one of the file you added: there is nothing to do.",
                "Connect my calendar so that it updates by itself",
                is_button=False,
            ),
            CalendarStatus.FILE_OUTDATED: _Calendar(
                "The date has changed",
                "The file you added still says $file_day.",
                "Update my calendar",
            ),
        },
        bought=("Bought some already?", "Add your purchase to update the list"),
        reason=(
            "You receive this e-mail because e-mail reminders are on for your account.",
            "Change the threshold or turn them off",
        ),
    ),
}

PLAIN = Template("""\
$greeting,

$introduction

$items

$calendar_title
$calendar_day
$calendar_message
$calendar_link$colon
$calendar_url

$bought
$bought_link$colon
$program_url

$reason
$reason_link$colon
$settings_url

What Drugs Are We Taking, $site
""")

# A long name or a long code without a space must not make the e-mail wider than a phone.
INTRODUCTION = Template("""\
<p style="margin:14px 0 20px;overflow-wrap:anywhere;">$introduction</p>
""")
ITEM = Template("""\
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid\
 #dde5e1;">
<tr><td valign="top" style="padding:16px 12px 0 0;font-size:17px;font-weight:700;\
overflow-wrap:anywhere;">$name</td>
<td valign="top" align="right" style="padding:16px 0 0;white-space:nowrap;"><span\
 style="display:inline-block;padding:2px 10px;border-radius:12px;background:$background;\
color:$color;font-size:15px;line-height:22px;font-weight:700;">$left</span></td></tr>
<tr><td colspan="2" style="padding:2px 0 $space;font-size:15px;line-height:22px;color:#54645e;">\
$runs_out</td></tr>
""")
PURCHASE = Template("""\
<a href="$url" style="display:inline-block;margin:4px 14px 4px 0;padding:8px 18px;\
border:1px solid #047857;border-radius:8px;color:#047857;font-weight:600;text-decoration:none;">\
$buy</a>
""")
CODE = Template("""\
<span style="display:inline-block;overflow-wrap:anywhere;color:#54645e;">$label <b\
 style="display:inline-block;padding:5px 10px;border:1px dashed #9fb0a8;border-radius:6px;\
color:#14161f;font-weight:700;letter-spacing:0.3px;">$code</b></span>
""")
CALENDAR = Template("""\
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:6px 0 0;\
background:#eaf6f0;border-radius:10px;"><tr><td style="padding:18px 20px 20px;">
<p style="margin:0;font-size:14px;line-height:20px;font-weight:600;color:#065f46;">$title</p>
<p style="margin:4px 0 0;font-size:18px;line-height:25px;font-weight:700;">$day</p>
<p style="margin:6px 0 0;font-size:15px;line-height:22px;color:#3c4a45;">$message</p>
""")
CALENDAR_BUTTON = Template("""\
<table role="presentation" cellpadding="0" cellspacing="0" style="margin:16px 0 0;"><tr>
<td style="background:#047857;border-radius:8px;">
<a href="$url" style="display:inline-block;padding:12px 20px;color:#ffffff;font-weight:600;\
text-decoration:none;">$link</a></td>
</tr></table>
""")
CALENDAR_LINK = Template("""\
<p style="margin:10px 0 0;font-size:15px;line-height:22px;"><a href="$url" style="color:#047857;\
font-weight:600;text-decoration:underline;">$link</a></p>
""")
BOUGHT = Template("""\
<p style="margin:20px 0 0;font-size:14px;line-height:21px;color:#54645e;">$text <a href="$url"\
 style="color:#047857;font-weight:600;text-decoration:underline;">$link</a></p>
""")
REASON = Template("""\
<p style="margin:16px 0 0;max-width:520px;font-size:13px;line-height:20px;color:#54645e;">$text\
 <a href="$url" style="color:#54645e;text-decoration:underline;">$link</a></p>
""")

# The background and the text of what is left: out of stock, soon, and later.
RED, YELLOW, GREY = ("#fde6e5", "#a8211f"), ("#fff0d1", "#7a4300"), ("#e8eeeb", "#14161f")


def compose_restock(email: RestockEmail, sender: str) -> EmailMessage:
    language, text = email.language, TEXTS[email.language]
    calendar = text.calendars[email.calendar_status]
    items = email.event.items
    several = len(email.new) > 1
    known = {
        "name": one_line(email.new[0].supplement.name),
        "count": len(items),
        "threshold": email.threshold_days,
        "file_day": email.file_date and long_day(email.file_date, language),
    }
    introduction = Template(text.introductions[several]).substitute(known)
    message = Template(calendar.message).substitute(known)
    day = long_day(email.event.day, language)
    day = day[0].upper() + day[1:]
    greeting = f"{GREETINGS[language]} {email.username}"
    site = urlsplit(email.program_url).netloc
    return write(
        sender=sender,
        to=email.to,
        language=language,
        subject=Template(text.subjects[several]).substitute(known),
        greeting=greeting,
        site=site,
        text=PLAIN.substitute(
            greeting=greeting,
            introduction=introduction,
            items="\n\n".join(_plain_item(item, language) for item in items),
            calendar_title=calendar.title,
            calendar_day=day,
            calendar_message=message,
            calendar_link=calendar.link,
            calendar_url=email.calendar_url,
            bought=text.bought[0],
            bought_link=text.bought[1],
            program_url=email.program_url,
            reason=text.reason[0],
            reason_link=text.reason[1],
            settings_url=email.settings_url,
            colon=COLONS[language],
            site=site,
        ),
        content="".join(
            [
                fill(INTRODUCTION, introduction=introduction),
                *(_item(item, language) for item in items),
                fill(CALENDAR, title=calendar.title, day=day, message=message),
                fill(
                    CALENDAR_BUTTON if calendar.is_button else CALENDAR_LINK,
                    url=email.calendar_url,
                    link=calendar.link,
                ),
                "</td></tr></table>\n",
                fill(BOUGHT, text=text.bought[0], url=email.program_url, link=text.bought[1]),
            ]
        ),
        footer=fill(REASON, text=text.reason[0], url=email.settings_url, link=text.reason[1]),
    )


def _left(item: ToBuy, language: Language) -> str:
    text = TEXTS[language]
    if item.days_left <= 0:
        return text.out_of_stock
    return Template(text.days_left[item.days_left > 1]).substitute(days=item.days_left)


def _runs_out(item: ToBuy, language: Language) -> str:
    return Template(TEXTS[language].runs_out[item.days_left <= 0]).substitute(
        day=short_day(item.runs_out_on, language)
    )


def _plain_item(item: ToBuy, language: Language) -> str:
    text, supplement, colon = TEXTS[language], item.supplement, COLONS[language]
    lines = [
        one_line(supplement.name),
        f"{_left(item, language)}. {_runs_out(item, language)}.",
    ]
    if supplement.purchase_url:
        lines.append(f"{text.buy}{colon} {supplement.purchase_url}")
    if supplement.affiliate_code:
        lines.append(f"{text.code}{colon} {one_line(supplement.affiliate_code)}")
    return "\n".join(lines)


def _item(item: ToBuy, language: Language) -> str:
    text, supplement = TEXTS[language], item.supplement
    if item.days_left <= 0:
        background, color = RED
    else:
        background, color = YELLOW if item.days_left <= REMINDER_NOTICE.days else GREY
    how = ""
    if supplement.purchase_url:
        how += fill(PURCHASE, url=supplement.purchase_url, buy=text.buy)
    if supplement.affiliate_code:
        how += fill(CODE, label=text.code, code=one_line(supplement.affiliate_code))
    if how:
        how = (
            '<tr><td colspan="2" style="padding:10px 0 18px;font-size:15px;line-height:22px;">\n'
            f"{how}</td></tr>\n"
        )
    return (
        fill(
            ITEM,
            name=one_line(supplement.name),
            background=background,
            color=color,
            left=_left(item, language),
            space="0" if how else "18px",
            runs_out=_runs_out(item, language),
        )
        + how
        + "</table>\n"
    )
