"""What the e-mails say. The integration tests send them for real."""

import itertools

import pytest

from src.adapters.smtp.messages import compose
from src.domain.model.email import Email, EmailKind, Language

SENDER = "no-reply@mail.front.example"
E_MAILS = list(itertools.product(EmailKind, Language))
LINK = "https://front.example/reset-password#token=a-token"


def an_email(
    kind: EmailKind = EmailKind.PASSWORD_RESET,
    language: Language = Language.FRENCH,
    username: str | None = "Camille",
) -> Email:
    return Email(kind, "camille@example.com", username, language, LINK)


def parts(email: Email) -> tuple[str, str]:
    """The text version and the HTML version, as they are read."""
    text, page = compose(email, SENDER).iter_parts()
    return text.get_content(), page.get_content()


@pytest.mark.parametrize(("kind", "language"), E_MAILS)
def test_both_versions_have_the_link_and_the_name(kind: EmailKind, language: Language) -> None:
    text, page = parts(an_email(kind, language))

    assert text.count(LINK) == page.count(LINK) == 1
    assert f'<a href="{LINK}"' in page
    assert f'<html lang="{language}">' in page
    for version in (text, page):
        assert "Camille" in version
        assert "What Drugs Are We Taking, front.example" in version
        assert "$" not in version


@pytest.mark.parametrize(("language", "greeting"), [("fr", "Bonjour"), ("en", "Hello")])
def test_an_address_that_nobody_confirmed_receives_no_name(language: str, greeting: str) -> None:
    text, page = parts(an_email(language=Language(language), username=None))

    assert text.startswith(f"{greeting},\n")
    assert f">{greeting}</h1>" in page
    assert "None" not in text + page


def test_each_e_mail_has_its_own_subject() -> None:
    subjects = [
        str(compose(an_email(kind, language), SENDER)["Subject"]) for kind, language in E_MAILS
    ]

    assert subjects == [
        "Choisis un nouveau mot de passe",
        "Choose a new password",
        "Confirme ton adresse e-mail",
        "Confirm your e-mail",
        "Ton mot de passe a changé",
        "Your password has changed",
    ]


def test_the_headers() -> None:
    message = compose(an_email(), SENDER)

    assert message["From"] == f"WDAWT <{SENDER}>"
    assert message["To"] == "camille@example.com"
    assert message["Message-ID"].endswith("@mail.front.example>")
    assert message["Date"]
    assert message["Auto-Submitted"] == "auto-generated"
    # Otherwise, Mailjet would replace the link by one of its own, and see the token.
    assert message["X-Mailjet-TrackClick"] == message["X-Mailjet-TrackOpen"] == "0"


def test_the_name_cannot_add_anything_to_the_page() -> None:
    text, page = parts(an_email(username='<a href="//evil">$url'))

    assert 'Bonjour <a href="//evil">$url,' in text
    assert "Bonjour &lt;a href=&quot;//evil&quot;&gt;$url</h1>" in page


def test_the_message_only_uses_ascii_on_the_way() -> None:
    message = compose(an_email(username="Zoé 🍀"), SENDER)

    assert message.as_bytes().isascii()
    assert "Zoé 🍀" in parts(an_email(username="Zoé 🍀"))[0]
