from sqlalchemy.orm import DeclarativeBase

from app.config import get_settings
from insurehub_common.db import make_engine, make_session_factory, session_dependency


class Base(DeclarativeBase):
    pass


engine = make_engine(get_settings().database_url)
SessionLocal = make_session_factory(engine)
get_db = session_dependency(SessionLocal)
