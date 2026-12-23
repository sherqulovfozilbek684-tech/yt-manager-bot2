"""Juda oddiy kalit-qiymat ombori (Postgres yoki SQLite).
Render Free'da disk vaqtinchalik, shuning uchun tashqi bepul Postgres (Neon/Supabase) ishlatiladi."""
import asyncio
import json
from typing import Any, Optional

from sqlalchemy import Column, DateTime, String, Text, create_engine, func
from sqlalchemy.orm import Session, declarative_base

from .config import get_settings

Base = declarative_base()


class KV(Base):
    __tablename__ = "kv"
    key = Column(String(200), primary_key=True)
    value = Column(Text, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


_engine = None


def _url() -> str:
    u = get_settings().database_url
    if u.startswith("postgres://"):
        u = "postgresql://" + u[len("postgres://"):]
    if u.startswith("postgresql://"):
        u = "postgresql+psycopg2://" + u[len("postgresql://"):]
    return u


def engine():
    global _engine
    if _engine is None:
        _engine = create_engine(_url(), pool_pre_ping=True, pool_recycle=300)
    return _engine


def init_db() -> None:
    Base.metadata.create_all(engine())


def kv_get(key: str) -> Optional[str]:
    with Session(engine()) as s:
        row = s.get(KV, key)
        return row.value if row else None


def kv_set(key: str, value: str) -> None:
    with Session(engine()) as s:
        s.merge(KV(key=key, value=value))
        s.commit()


def kv_delete(key: str) -> None:
    with Session(engine()) as s:
        row = s.get(KV, key)
        if row:
            s.delete(row)
            s.commit()


# async o'ramalar
async def aget(key: str) -> Optional[str]:
    return await asyncio.to_thread(kv_get, key)


async def aset(key: str, value: str) -> None:
    await asyncio.to_thread(kv_set, key, value)


async def adel(key: str) -> None:
    await asyncio.to_thread(kv_delete, key)


async def aget_json(key: str) -> Any:
    raw = await aget(key)
    return json.loads(raw) if raw else None


async def aset_json(key: str, value: Any) -> None:
    await aset(key, json.dumps(value, ensure_ascii=False))
