from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path
import ssl
import aiosmtplib
from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.core.config import settings
from app.core.logging import logger

TEMPLATES_DIR = Path(settings.TEMPLATES_DIR)

jinja_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
)


def render_template(template_name: str, **context) -> str:
    template = jinja_env.get_template(template_name)
    return template.render(**context)


async def send_html_email(
    *,
    to_email: str,
    subject: str,
    html_body: str,
    text_fallback: str,
) -> None:
    msg = EmailMessage()
    msg["From"] = formataddr((settings.SMTP_FROM_NAME, settings.SMTP_USERNAME))
    msg["To"] = to_email
    msg["Subject"] = subject

    msg.set_content(text_fallback, charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    tls_context = ssl.create_default_context()

    await aiosmtplib.send(
        msg,
        hostname=settings.SMTP_HOST,
        port=settings.SMTP_PORT,
        use_tls=settings.SMTP_USE_TLS,
        username=settings.SMTP_USERNAME,
        password=settings.SMTP_PASSWORD,
        tls_context=tls_context,
        timeout=15.0,
    )
    logger.info("[SMTP SENT] Письмо отправлено -> '%s' | Тема: '%s'", to_email, subject)

