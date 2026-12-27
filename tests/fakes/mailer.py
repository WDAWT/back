from src.domain.model.email import Email
from src.domain.model.restock_email import RestockEmail
from src.domain.ports.mailer import EmailNotSentError, Mailer


class FakeMailer(Mailer):
    def __init__(self) -> None:
        self.sent: list[Email] = []
        self.restocks: list[RestockEmail] = []
        self.is_down = False

    async def send(self, email: Email | RestockEmail) -> None:
        if self.is_down:
            raise EmailNotSentError("TimeoutError: timed out")
        if isinstance(email, RestockEmail):
            self.restocks.append(email)
        else:
            self.sent.append(email)
