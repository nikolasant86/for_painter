from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class ProviderPaymentResult:
    provider_name: str
    provider_payment_id: str
    payment_url: str


class BasePaymentProvider(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        ...

    @abstractmethod
    async def create_payment(
        self,
        *,
        payment_id: str,
        order_id: int,
        amount: Decimal,
        currency: str,
        user_email: str | None = None,
    ) -> ProviderPaymentResult:
        """Создает платеж во внешнем шлюзе (или mock-шлюзе) и возвращает ссылку на оплату."""
        ...
