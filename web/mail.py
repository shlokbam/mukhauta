"""Real email through the person's own Gmail. Only for a site that runs on their own computer."""
import smtplib
from email.message import EmailMessage

# Addresses that can never exist (RFC 2606), used by the samples.
_MADE_UP = (".example", ".invalid", ".test", "@example.com", "@example.org", "@example.net")


class Gmail:
    def __init__(self, address, app_password, connect=smtplib.SMTP_SSL):
        self._address, self._password, self._connect = address, app_password.replace(" ", ""), connect

    def __call__(self, to, body):
        if to.lower().endswith(_MADE_UP):
            return {"status": "sent", "note": "This address is made up, so no real email went out."}
        message = EmailMessage()
        try:
            message["From"], message["To"], message["Subject"] = self._address, to, "Sent with Mukhauta"
            message.set_content(body)
            with self._connect("smtp.gmail.com", 465, timeout=20) as server:
                server.login(self._address, self._password)
                server.send_message(message, to_addrs=[to])
        except (smtplib.SMTPException, OSError, ValueError) as problem:
            print(f"The email was not sent ({type(problem).__name__})")
            return {"error": "The email could not be sent."}
        return {"status": "sent", "note": "A real email went out from your Gmail."}
