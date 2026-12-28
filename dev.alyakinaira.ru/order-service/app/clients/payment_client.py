from decimal import Decimal
import httpx
from fastapi import HTTPException, status
from app.core.config import settings
from app.core.logging import get_trace_headers, logger


class PaymentServiceClient:
    def __init__(self) -> None:
        self.base_url = settings.PAYMENT_SERVICE_URL.rstrip("/")
        self.headers = {
            "X-Internal-API-Key": settings.INTERNAL_API_KEY,
        }

    async def create_payment(
        self,
        *,
        order_id: int,
        amount: Decimal,
        user_email: str | None,
        artwork_ids: list[str],
    ) -> str | None:
        url = f"{self.base_url}/api/v1/payments/create"
        payload = {
            "order_id": order_id,
            "amount": float(amount),
            "user_email": user_email,
            "artwork_ids": artwork_ids,
        }
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                headers = {**self.headers, **get_trace_headers()}
                response = await client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()
                return data.get("payment_url")
        except httpx.HTTPStatusError as exc:
            logger.error(
                f"[PAYMENT CLIENT ERROR] HTTP {exc.response.status_code} от payment-service: {exc.response.text}"
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Ошибка создания платежа в payment-service",
            ) from exc
        except httpx.RequestError as exc:
            logger.error(f"[PAYMENT CLIENT ERROR] Сетевая ошибка при обращении к payment-service: {exc}")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Сервис оплаты временно недоступен",
            ) from exc


payment_client = PaymentServiceClient()
