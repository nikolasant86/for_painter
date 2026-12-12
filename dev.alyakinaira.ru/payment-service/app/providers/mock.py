from decimal import Decimal
from app.core.config import settings
from app.providers.base import BasePaymentProvider, ProviderPaymentResult


class MockPaymentProvider(BasePaymentProvider):
    @property
    def name(self) -> str:
        return "mock"

    async def create_payment(
        self,
        *,
        payment_id: str,
        order_id: int,
        amount: Decimal,
        currency: str,
        user_email: str | None = None,
    ) -> ProviderPaymentResult:
        base_url = settings.PUBLIC_BASE_URL.rstrip("/")
        payment_url = f"{base_url}/api/v1/payments/mock/{payment_id}"
        return ProviderPaymentResult(
            provider_name=self.name,
            provider_payment_id=f"mock_{payment_id}",
            payment_url=payment_url,
        )
