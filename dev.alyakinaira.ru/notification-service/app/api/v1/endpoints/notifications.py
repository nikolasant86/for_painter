from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.models.notification import NotificationLog
from app.schemas.notification import NotificationLogOut

router = APIRouter()


@router.get("/logs", response_model=list[NotificationLogOut])
async def get_notification_logs(
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_db_session),
) -> list[NotificationLog]:
    stmt = (
        select(NotificationLog)
        .order_by(NotificationLog.id.desc())
        .limit(limit)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())
