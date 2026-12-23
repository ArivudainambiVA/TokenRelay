import hashlib
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[object] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    virtual_keys: Mapped[list["VirtualKey"]] = relationship(back_populates="tenant")


class VirtualKey(Base):
    __tablename__ = "virtual_keys"

    id: Mapped[object] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    model_allowlist: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

    tenant: Mapped[Tenant] = relationship(back_populates="virtual_keys")

    @staticmethod
    def hash_key(key: str) -> str:
        return hashlib.sha256(key.encode("utf-8")).hexdigest()


class Budget(Base):
    __tablename__ = "budgets"

    tenant_id: Mapped[object] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id"),
        primary_key=True,
    )
    token_limit: Mapped[int] = mapped_column(Integer)
    cost_limit: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    cost_used: Mapped[Decimal] = mapped_column(Numeric(20, 8), default=Decimal(0))


class UsageLedger(Base):
    __tablename__ = "usage_ledger"

    id: Mapped[object] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    tenant_id: Mapped[object] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    model: Mapped[str] = mapped_column(String(128))
    prompt_tokens: Mapped[int] = mapped_column(Integer)
    completion_tokens: Mapped[int] = mapped_column(Integer)
    cost: Mapped[Decimal | None] = mapped_column(Numeric(20, 8), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
