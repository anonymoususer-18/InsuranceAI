from sqlalchemy import text

from app.config import get_settings
from app.db import Base, engine
from app.routes import internal_router, router
from insurehub_common import create_app

settings = get_settings()


def on_startup() -> None:
    Base.metadata.create_all(engine)


def db_ok() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


app = create_app(
    service_name="policy-service",
    version="1.0.0",
    settings=settings,
    routers=[router, internal_router],
    on_startup=on_startup,
    health_check=db_ok,
)
