"""The text and the look of the e-mails."""

import html
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, localtime, make_msgid
from string import Template
from urllib.parse import urlsplit

from src.domain.model.email import Email, EmailKind, Language


@dataclass(frozen=True)
class _Text:
    subject: str
    message: str
    button: str
    # Below the button, in small.
    notes: tuple[str, str]


GREETINGS = {Language.FRENCH: "Bonjour", Language.ENGLISH: "Hello"}

TEXTS = {
    (EmailKind.PASSWORD_RESET, Language.FRENCH): _Text(
        "Choisis un nouveau mot de passe",
        "Tu as demandé à changer ton mot de passe sur WDAWT. Ce bouton t'emmène le choisir.",
        "Choisir un nouveau mot de passe",
        (
            "Le lien marche une seule fois, pendant une heure.",
            "Tu n'as rien demandé\u00a0? Ignore cet e-mail\u00a0: ton mot de passe ne change pas.",
        ),
    ),
    (EmailKind.PASSWORD_RESET, Language.ENGLISH): _Text(
        "Choose a new password",
        "You asked to change your password on WDAWT. This button takes you there.",
        "Choose a new password",
        (
            "The link works once, for one hour.",
            "Didn't ask for it? Ignore this e-mail: your password stays the same.",
        ),
    ),
    (EmailKind.EMAIL_VERIFICATION, Language.FRENCH): _Text(
        "Confirme ton adresse e-mail",
        "Confirme que cette adresse est bien la tienne. C'est ici qu'arrivera le lien si tu"
        " oublies ton mot de passe.",
        "Confirmer mon adresse",
        (
            "Le lien marche une seule fois, pendant 24 heures.",
            "Tu n'as pas de compte sur WDAWT\u00a0? Ignore cet e-mail.",
        ),
    ),
    (EmailKind.EMAIL_VERIFICATION, Language.ENGLISH): _Text(
        "Confirm your e-mail",
        "Confirm that this address is yours. This is where the link will arrive if you forget"
        " your password.",
        "Confirm my e-mail",
        (
            "The link works once, for 24 hours.",
            "No account on WDAWT? Ignore this e-mail.",
        ),
    ),
    (EmailKind.PASSWORD_CHANGED, Language.FRENCH): _Text(
        "Ton mot de passe a changé",
        "Ton mot de passe WDAWT vient de changer. Tous tes appareils ont été déconnectés.",
        "Me connecter",
        (
            "C'était toi\u00a0? Tu n'as rien d'autre à faire.",
            "Ce n'était pas toi\u00a0? Demande tout de suite un nouveau lien avec"
            " «\u00a0Mot de passe oublié\u00a0?\u00a0» sur la page de connexion.",
        ),
    ),
    (EmailKind.PASSWORD_CHANGED, Language.ENGLISH): _Text(
        "Your password has changed",
        "Your WDAWT password has just changed. All your devices have been logged out.",
        "Log in",
        (
            "Was it you? There is nothing else to do.",
            "It wasn't you? Ask for a new link right away with “Forgot your password?” on the"
            " login page.",
        ),
    ),
}

PLAIN = Template("""\
$greeting,

$message

$button$colon
$url

$note1
$note2

What Drugs Are We Taking, $site
""")

# Tables and inline styles, the only layout that every mail client understands. No image: many
# clients block them, so the logo is made of two coloured cells.
HTML = Template("""\
<!doctype html>
<html lang="$language">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>$subject</title>
</head>
<body style="margin:0;padding:0;background:#f3f6f5;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f6f5;\
font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#14161f;">
<tr><td align="center" style="padding:32px 16px 16px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;\
background:#ffffff;border:1px solid #dde5e1;border-radius:12px;">
<tr><td style="padding:26px 28px 30px;font-size:16px;line-height:24px;">
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td valign="middle">
<table role="presentation" cellpadding="0" cellspacing="0"><tr>
<td width="13" height="12" style="background:#047857;border-radius:6px 0 0 6px;\
font-size:0;line-height:0;">&nbsp;</td>
<td width="1" style="font-size:0;line-height:0;">&nbsp;</td>
<td width="13" height="12" style="background:#93dcc0;border-radius:0 6px 6px 0;\
font-size:0;line-height:0;">&nbsp;</td>
</tr></table></td>
<td valign="middle" style="padding-left:9px;font-size:17px;font-weight:700;">WDAWT</td>
</tr></table>
<h1 style="margin:18px 0 0;font-size:24px;line-height:30px;font-weight:700;">$greeting</h1>
<p style="margin:16px 0 0;">$message</p>
<table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0;"><tr>
<td style="background:#047857;border-radius:8px;">
<a href="$url" style="display:inline-block;padding:12px 20px;color:#ffffff;font-weight:600;\
text-decoration:none;">$button</a></td>
</tr></table>
<p style="margin:0;font-size:14px;line-height:21px;color:#54645e;">$note1</p>
<p style="margin:14px 0 0;font-size:14px;line-height:21px;color:#54645e;">$note2</p>
</td></tr>
</table>
<p style="margin:16px 0 0;font-size:13px;line-height:20px;color:#54645e;">\
What Drugs Are We Taking, $site</p>
</td></tr>
</table>
</body>
</html>
""")


def compose(email: Email, sender: str) -> EmailMessage:
    text = TEXTS[email.kind, email.language]
    values = {
        "greeting": " ".join(filter(None, (GREETINGS[email.language], email.username))),
        "language": email.language.value,
        "subject": text.subject,
        "message": text.message,
        "button": text.button,
        # French puts a space before it.
        "colon": "\u00a0:" if email.language is Language.FRENCH else ":",
        "url": email.url,
        "note1": text.notes[0],
        "note2": text.notes[1],
        "site": urlsplit(email.url).netloc,
    }
    message = EmailMessage()
    message["From"] = formataddr(("WDAWT", sender))
    message["To"] = email.to
    message["Subject"] = text.subject
    message["Date"] = localtime()
    message["Message-ID"] = make_msgid(domain=sender.partition("@")[2])
    # No out-of-office reply.
    message["Auto-Submitted"] = "auto-generated"
    # Mailjet rewrites the links to count the clicks, unless told otherwise. It would then see the
    # tokens. The other providers ignore these headers.
    message["X-Mailjet-TrackClick"] = "0"
    message["X-Mailjet-TrackOpen"] = "0"
    # Plain ASCII once encoded, so that no server on the way has to change it.
    message.set_content(PLAIN.substitute(values), cte="quoted-printable")
    message.add_alternative(
        HTML.substitute({name: html.escape(value) for name, value in values.items()}),
        subtype="html",
        cte="quoted-printable",
    )
    return message
