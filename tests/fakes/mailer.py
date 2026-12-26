from src.domain.model.email import Email
from src.domain.ports.mailer import EmailNotSentError, Mailer


class FakeMailer(Mailer):
    def __init__(self) -> None:
        self.sent: list[Email] = []
        self.is_down = False

    async def send(self, email: Email) -> None:
        if self.is_down:
            raise EmailNotSentError("TimeoutError: timed out")
        self.sent.append(email)
