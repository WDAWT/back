"""What the e-mails have in common: their headers, and the frame of their HTML version."""

import html
from email.message import EmailMessage
from email.utils import formataddr, localtime, make_msgid
from string import Template

from src.domain.model.email import Language

GREETINGS = {Language.FRENCH: "Bonjour", Language.ENGLISH: "Hello"}
# French puts a space before it.
COLONS = {Language.FRENCH: "\u00a0:", Language.ENGLISH: ":"}

# Tables and inline styles, the only layout that every mail client understands. No image: many
# clients block them, so the logo is made of two coloured cells.
PAGE = Template("""\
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
$content</td></tr>
</table>
$footer<p style="margin:$gap 0 0;font-size:13px;line-height:20px;color:#54645e;">\
What Drugs Are We Taking, $site</p>
</td></tr>
</table>
</body>
</html>
""")


def fill(template: Template, **values: str) -> str:
    """The values are texts, some typed by users: none can add anything to the page."""
    return template.substitute({name: html.escape(value) for name, value in values.items()})


def write(
    *,
    sender: str,
    to: str,
    language: Language,
    subject: str,
    greeting: str,
    site: str,
    text: str,
    content: str,
    footer: str = "",
) -> EmailMessage:
    """`content` and `footer` are HTML, made with `fill`. All the others are texts."""
    message = EmailMessage()
    message["From"] = formataddr(("WDAWT", sender))
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = localtime()
    message["Message-ID"] = make_msgid(domain=sender.partition("@")[2])
    # No out-of-office reply.
    message["Auto-Submitted"] = "auto-generated"
    # Mailjet rewrites the links to count the clicks, unless told otherwise. It would then see the
    # tokens. The other providers ignore these headers.
    message["X-Mailjet-TrackClick"] = "0"
    message["X-Mailjet-TrackOpen"] = "0"
    page = PAGE.substitute(
        language=language.value,
        subject=html.escape(subject),
        greeting=html.escape(greeting),
        site=html.escape(site),
        content=content,
        footer=footer,
        gap="6px" if footer else "16px",
    )
    # Plain ASCII once encoded, so that no server on the way has to change it.
    message.set_content(text, cte="quoted-printable")
    message.add_alternative(page, subtype="html", cte="quoted-printable")
    return message
