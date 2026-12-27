import asyncio
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from typing import Literal

from src.adapters.smtp.messages import compose
from src.adapters.smtp.restock_message import compose_restock
from src.domain.model.email import Email
from src.domain.model.restock_email import RestockEmail
from src.domain.ports.mailer import EmailNotSentError, Mailer

type Security = Literal["starttls", "tls", "none"]

# In seconds, for each exchange with the server.
TIMEOUT = 10
# How many e-mails leave at the same time. The others wait.
THREADS = 4


class SmtpMailer(Mailer):
    """Works with any provider. `smtplib` waits for the server, so it runs in a thread.

    These threads are only for the e-mails. A server that does not answer would otherwise fill
    those that check the passwords, and nobody could log in.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        security: Security,
        username: str,
        password: str,
        sender: str,
    ) -> None:
        self._host = host
        self._port = port
        self._security = security
        self._username = username
        self._password = password
        self._sender = sender
        self._threads = ThreadPoolExecutor(THREADS, thread_name_prefix="smtp")

    async def send(self, email: Email | RestockEmail) -> None:
        if isinstance(email, RestockEmail):
            message = compose_restock(email, self._sender)
        else:
            message = compose(email, self._sender)
        try:
            await asyncio.get_running_loop().run_in_executor(
                self._threads, self._deliver, message, email.to
            )
        except (smtplib.SMTPException, OSError) as error:
            # Without its cause, which can name the recipient.
            raise EmailNotSentError(_reason(error)) from None

    def _deliver(self, message: EmailMessage, to: str) -> None:
        with self._connect() as server:
            server.login(self._username, self._password)
            server.send_message(message, self._sender, [to])

    def _connect(self) -> smtplib.SMTP:
        # Given, otherwise `smtplib` asks the DNS for the name of this machine, which can be slow.
        name = self._sender.partition("@")[2]
        if self._security == "tls":
            context = ssl.create_default_context()
            return smtplib.SMTP_SSL(self._host, self._port, name, timeout=TIMEOUT, context=context)
        server = smtplib.SMTP(self._host, self._port, name, timeout=TIMEOUT)
        if self._security == "starttls":
            try:
                # Fails if the server does not offer it: the password never leaves in clear.
                server.starttls(context=ssl.create_default_context())
            except BaseException:
                server.close()
                raise
        return server


def _reason(error: smtplib.SMTPException | OSError) -> str:
    """Enough to fix the settings, without the answer of the server, which can name someone."""
    if isinstance(error, smtplib.SMTPResponseException):
        return f"{type(error).__name__} {error.smtp_code}"
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = sorted({code for code, _ in error.recipients.values()})
        return f"{type(error).__name__} {', '.join(map(str, codes))}"
    # The others are written by Python: no server, no address.
    return f"{type(error).__name__}: {error}"
