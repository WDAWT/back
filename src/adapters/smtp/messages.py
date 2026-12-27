"""The e-mails that hold a single link, about the account."""

from dataclasses import dataclass
from email.message import EmailMessage
from string import Template
from urllib.parse import urlsplit

from src.adapters.smtp.layout import COLONS, GREETINGS, fill, write
from src.domain.model.email import Email, EmailKind, Language


@dataclass(frozen=True)
class _Text:
    subject: str
    message: str
    button: str
    # Below the button, in small.
    notes: tuple[str, str]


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

CONTENT = Template("""\
<p style="margin:16px 0 0;">$message</p>
<table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0;"><tr>
<td style="background:#047857;border-radius:8px;">
<a href="$url" style="display:inline-block;padding:12px 20px;color:#ffffff;font-weight:600;\
text-decoration:none;">$button</a></td>
</tr></table>
<p style="margin:0;font-size:14px;line-height:21px;color:#54645e;">$note1</p>
<p style="margin:14px 0 0;font-size:14px;line-height:21px;color:#54645e;">$note2</p>
""")


def compose(email: Email, sender: str) -> EmailMessage:
    text = TEXTS[email.kind, email.language]
    greeting = " ".join(filter(None, (GREETINGS[email.language], email.username)))
    site = urlsplit(email.url).netloc
    values = {
        "message": text.message,
        "button": text.button,
        "url": email.url,
        "note1": text.notes[0],
        "note2": text.notes[1],
    }
    return write(
        sender=sender,
        to=email.to,
        language=email.language,
        subject=text.subject,
        greeting=greeting,
        site=site,
        text=PLAIN.substitute(values, greeting=greeting, site=site, colon=COLONS[email.language]),
        content=fill(CONTENT, **values),
    )
