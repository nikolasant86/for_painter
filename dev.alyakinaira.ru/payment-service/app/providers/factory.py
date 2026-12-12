from app.core.config import settings
from app.providers.base import BasePaymentProvider
from app.providers.mock import MockPaymentProvider


def get_payment_provider() -> BasePaymentProvider:
    provider_key = settings.PAYMENT_PROVIDER.strip().lower()
    if provider_key == "mock":
        return MockPaymentProvider()
    raise ValueError(f"Неизвестный платежный провайдер: '{settings.PAYMENT_PROVIDER}'")
