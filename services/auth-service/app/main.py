from sqlalchemy import select, text

from app.config import get_settings
from app.db import Base, SessionLocal, engine
from app.models import User
from app.passwords import hash_password
from app.routes import router
from insurehub_common import create_app
from insurehub_common.auth import ROLE_ADMIN

settings = get_settings()


def bootstrap_admin() -> None:
    """Create the admin account from ADMIN_EMAIL/ADMIN_PASSWORD if both are set."""
    if not (settings.admin_email and settings.admin_password):
        return
    with SessionLocal() as db:
        email = settings.admin_email.lower()
        if db.scalar(select(User).where(User.email == email)):
            return
        db.add(
            User(
                email=email,
                full_name="InsureHub Admin",
                password_hash=hash_password(
                    settings.admin_password, settings.password_hash_iterations
                ),
                role=ROLE_ADMIN,
            )
        )
        db.commit()


def on_startup() -> None:
    Base.metadata.create_all(engine)
    bootstrap_admin()


def db_ok() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


app = create_app(
    service_name="auth-service",
    version="1.0.0",
    settings=settings,
    routers=[router],
    on_startup=on_startup,
    health_check=db_ok,
)
