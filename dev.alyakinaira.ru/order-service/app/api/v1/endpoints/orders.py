from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OrderCustomer, get_order_customer
from app.db.session import get_db_session
from app.models.order import Order
from app.schemas.order import OrderCreateIn, OrderOut, OrderItemDetailOut, OrderDetailOut
from app.services.order_service import OrderService

router = APIRouter()

def _to_order_out(order: Order, payment_url: str | None = None) -> OrderOut:
    return OrderOut(
        order_id=order.id,
        status=order.status,
        total_amount=order.total_amount,
        artwork_ids=[item.artwork_id for item in order.items],
        payment_url=payment_url,
        created_at=order.created_at,
    )

@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(
    payload: OrderCreateIn,
    customer: OrderCustomer = Depends(get_order_customer),
    session: AsyncSession = Depends(get_db_session),
) -> OrderOut:
    service = OrderService(session)
    items_data = (
        [item.model_dump() for item in payload.items]
        if payload.items is not None
        else None
    )
    order, payment_url = await service.create_order(
        customer_name=payload.customer_name,
        customer_contact=payload.customer_contact,
        delivery_address=payload.delivery_address,
        comment=payload.comment,
        items=items_data,
        user_id=customer.user_id,
        session_id=customer.session_id,
    )
    return _to_order_out(order, payment_url=payment_url)

@router.post("/{order_id}/confirm", response_model=OrderOut)
async def confirm_order(
    order_id: int,
    session: AsyncSession = Depends(get_db_session),
) -> OrderOut:
    service = OrderService(session)
    order = await service.confirm_order(order_id)
    return _to_order_out(order)


@router.post("/{order_id}/cancel", response_model=OrderOut)
async def cancel_order(
    order_id: int,
    session: AsyncSession = Depends(get_db_session),
) -> OrderOut:
    service = OrderService(session)
    order = await service.cancel_order(order_id)
    return _to_order_out(order)

@router.get("/{order_id}", response_model=OrderDetailOut)
async def get_order(
    order_id: int,
    session: AsyncSession = Depends(get_db_session),
) -> OrderDetailOut:
    service = OrderService(session)
    order = await service.get_order_by_id(order_id)
    return OrderDetailOut(
        order_id=order.id,
        status=order.status,
        total_amount=order.total_amount,
        customer_name=order.customer_name,
        customer_contact=order.customer_contact,
        delivery_address=order.delivery_address,
        comment=order.comment,
        user_id=order.user_id,
        session_id=order.session_id,
        items=[
            OrderItemDetailOut(
                artwork_id=item.artwork_id,
                title=item.title,
                price=item.price,
            )
            for item in order.items
        ],
        created_at=order.created_at,
    )
