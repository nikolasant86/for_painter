from html import escape
from fastapi import APIRouter, Depends, Form
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import verify_internal_api_key
from app.db.session import get_db_session
from app.models.payment import Payment
from app.schemas.payment import PaymentCreateIn, PaymentOut
from app.services.payment_service import PaymentService

router = APIRouter()


def _to_payment_out(payment: Payment) -> PaymentOut:
    return PaymentOut(
        payment_id=payment.id,
        order_id=payment.order_id,
        amount=payment.amount,
        currency=payment.currency,
        status=payment.status,
        provider=payment.provider,
        payment_url=payment.payment_url,
        created_at=payment.created_at,
    )


def _render_mock_checkout_html(payment: Payment, result_banner: str = "") -> str:
    formatted_amount = f"{payment.amount:,.2f}".replace(",", " ")
    safe_email = escape(payment.user_email or "не указан")
    safe_id = escape(payment.id)

    if payment.status == "pending":
        controls_html = f"""
            <form method="post" action="/api/v1/payments/mock/{safe_id}" class="actions">
                <button type="submit" name="action" value="pay" class="btn btn-pay">
                    Оплатить {formatted_amount} {escape(payment.currency)}
                </button>
                <button type="submit" name="action" value="cancel" class="btn btn-cancel">
                    Отменить оплату
                </button>
            </form>
        """
    else:
        status_label = "Оплата успешно проведена" if payment.status == "succeeded" else "Оплата отменена"
        redirect_param = "paid" if payment.status == "succeeded" else "cancelled"
        controls_html = f"""
            <div class="status-box status-{escape(payment.status)}">
                {result_banner or status_label}
            </div>
            <a href="/catalog.html?payment={redirect_param}&order_id={payment.order_id}" class="btn btn-pay" style="display:block;text-align:center;text-decoration:none;">
                Вернуться в каталог
            </a>
        """

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Оплата заказа №{payment.order_id} | ALYAKINA</title>
    <style>
        body {{
            margin: 0;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            background-color: #f5f2ed;
            font-family: 'Palatino', Georgia, serif;
            color: #2a312e;
            padding: 20px;
            box-sizing: border-box;
        }}
        .card {{
            background: #fff;
            border: 1px solid #e0d5c7;
            max-width: 440px;
            width: 100%;
            padding: 36px 32px;
            box-shadow: 0 6px 24px rgba(0, 0, 0, 0.08);
        }}
        .brand {{
            font-size: 13px;
            letter-spacing: 3px;
            color: #8c8c8c;
            margin-bottom: 12px;
        }}
        h1 {{
            font-size: 24px;
            font-weight: 500;
            margin: 0 0 8px 0;
            color: #000;
        }}
        .meta {{
            font-size: 14px;
            color: #777;
            margin-bottom: 24px;
            line-height: 1.5;
        }}
        .amount-box {{
            background: #f9f7f4;
            border-left: 3px solid #b5a48c;
            padding: 14px 16px;
            margin-bottom: 24px;
        }}
        .amount-label {{
            font-size: 13px;
            color: #8c8c8c;
        }}
        .amount-val {{
            font-size: 22px;
            font-weight: bold;
            color: #000;
            margin-top: 4px;
        }}
        .actions {{
            display: flex;
            flex-direction: column;
            gap: 12px;
        }}
        .btn {{
            padding: 14px 18px;
            font-family: inherit;
            font-size: 15px;
            text-transform: uppercase;
            letter-spacing: 1px;
            cursor: pointer;
            border: 1px solid #2a312e;
            transition: all 0.2s;
        }}
        .btn-pay {{
            background: #000;
            color: #fff;
        }}
        .btn-pay:hover {{
            background: #333;
        }}
        .btn-cancel {{
            background: transparent;
            color: #2a312e;
        }}
        .btn-cancel:hover {{
            background: #f5f2ed;
        }}
        .status-box {{
            padding: 14px;
            margin-bottom: 20px;
            text-align: center;
            font-size: 15px;
        }}
        .status-succeeded {{
            background: #eef7ee;
            color: #1b5e20;
            border: 1px solid #c8e6c9;
        }}
        .status-cancelled {{
            background: #fdf2f2;
            color: #b00020;
            border: 1px solid #f5c6cb;
        }}
    </style>
</head>
<body>
    <div class="card">
        <div class="brand">ALYAKINA • ТЕСТОВЫЙ ШЛЮЗ</div>
        <h1>Заказ №{payment.order_id}</h1>
        <div class="meta">
            Платёж: {safe_id}<br>
            Покупатель: {safe_email}
        </div>
        <div class="amount-box">
            <div class="amount-label">Сумма к оплате</div>
            <div class="amount-val">{formatted_amount} {escape(payment.currency)}</div>
        </div>
        {controls_html}
    </div>
</body>
</html>"""


@router.post(
    "/create",
    response_model=PaymentOut,
    dependencies=[Depends(verify_internal_api_key)],
)
async def create_payment(
    payload: PaymentCreateIn,
    session: AsyncSession = Depends(get_db_session),
) -> PaymentOut:
    service = PaymentService(session)
    payment = await service.create_payment(
        order_id=payload.order_id,
        amount=payload.amount,
        user_email=payload.user_email,
        artwork_ids=[str(i) for i in payload.artwork_ids],
        currency=payload.currency,
    )
    return _to_payment_out(payment)


@router.get("/{payment_id}", response_model=PaymentOut)
async def get_payment_status(
    payment_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> PaymentOut:
    service = PaymentService(session)
    payment = await service.get_payment_by_id(payment_id)
    return _to_payment_out(payment)


@router.get("/mock/{payment_id}", response_class=HTMLResponse)
async def mock_payment_page(
    payment_id: str,
    session: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    service = PaymentService(session)
    payment = await service.get_payment_by_id(payment_id)
    return HTMLResponse(content=_render_mock_checkout_html(payment))


@router.post("/mock/{payment_id}", response_class=HTMLResponse)
async def mock_payment_submit(
    payment_id: str,
    action: str = Form(...),
    session: AsyncSession = Depends(get_db_session),
) -> HTMLResponse:
    service = PaymentService(session)
    payment = await service.complete_payment(payment_id=payment_id, action=action)
    banner = (
        f"Заказ №{payment.order_id} успешно оплачен! Чек и детали отправлены."
        if payment.status == "succeeded"
        else f"Оплата по заказу №{payment.order_id} отменена. Работы возвращены в каталог."
    )
    return HTMLResponse(content=_render_mock_checkout_html(payment, result_banner=banner))
