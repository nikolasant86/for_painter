from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.logging import logger
from app.models.artwork import Artwork

INITIAL_ARTWORKS: list[dict] = [
    {"title": "Цветы", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 4000, "image_url": "media/catalog/cvetj-bumaga-akvarel.jpeg", "sort_order": 1},
    {"title": "Груши", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 1000, "image_url": "media/catalog/grushi-bumaga-akvarel.jpeg", "sort_order": 2},
    {"title": "Сумеречное озеро", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 3000, "image_url": "media/catalog/sumerechnoe-ozero.jpeg", "sort_order": 3},
    {"title": "Корова на закате", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 10000, "image_url": "media/catalog/korova-na-zakate.jpeg", "sort_order": 4},
    {"title": "Корова в траве", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 5000, "image_url": "media/catalog/korova-v-trave.jpeg", "sort_order": 5},
    {"title": "Крыши", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 1000, "image_url": "media/catalog/krjshi-bumaga-akvarel.jpeg", "sort_order": 6},
    {"title": "Поздний вечер", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 3000, "image_url": "media/catalog/pozdnii-vecher.jpeg", "sort_order": 7},
    {"title": "Этюд с облаками", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 2000, "image_url": "media/catalog/etud-s-oblakami.jpeg", "sort_order": 8},
    {"title": "У озера", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 7000, "image_url": "media/catalog/u-ozera.jpeg", "sort_order": 9},
    {"title": "Яблоня", "author": "Ирина Алякина", "material": "Бумага, фломастеры", "size": "18 см х 20 см", "price": 3000, "image_url": "media/catalog/yablonya-bumaga-flomaster.jpeg", "sort_order": 10},
    {"title": "Восход луны", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 5000, "image_url": "media/catalog/voshod-lunj.jpeg", "sort_order": 11},
    {"title": "Яблони", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 10000, "image_url": "media/catalog/yabloni-bumaga-akvarel.jpeg", "sort_order": 12},
    {"title": "Ветер", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 3000, "image_url": "media/catalog/veter.jpeg", "sort_order": 13},
    {"title": "За огородами", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 3000, "image_url": "media/catalog/za-ogorodami.jpeg", "sort_order": 14},
    {"title": "Солнце", "author": "Ирина Алякина", "material": "Бумага, акварель", "size": "18 см х 20 см", "price": 2000, "image_url": "media/catalog/solnce-bumaga-akvarel.jpeg", "sort_order": 15},
]


async def seed_initial_artworks(session: AsyncSession) -> None:
    try:
        result = await session.execute(select(func.count(Artwork.id)))
        count = result.scalar_one()

        if count == 0:
            session.add_all([Artwork(**item) for item in INITIAL_ARTWORKS])
            await session.commit()
            logger.info(f"[DB INIT] Таблица 'artworks' заполнена ({len(INITIAL_ARTWORKS)} картин).")
        else:
            logger.info(f"[DB READY] Подключение к '{settings.DB_NAME}' успешно (в каталоге {count} работ).")
    except Exception as e:
        await session.rollback()
        logger.error(f"[DB ERROR] Ошибка проверки/заполнения начальных данных: {e}")

