from sqlalchemy import text

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.routes import router
from app.seed import seed
from insurehub_common import create_app

settings = get_settings()


def on_startup() -> None:
    Base.metadata.create_all(engine)
    if settings.seed_on_startup:
        with SessionLocal() as db:
            seed(db)


def db_ok() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


app = create_app(
    service_name="catalog-service",
    version="1.0.0",
    settings=settings,
    routers=[router],
    on_startup=on_startup,
    health_check=db_ok,
)
