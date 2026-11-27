"""GrowthOS 3.2: additive, privacy-conscious sales state for WhatsApp conversations."""
from sqlalchemy import String, Text, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, utcnow

class WaSalesMemory(Base):
    __tablename__ = 'wa_sales_memory'
    chat_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    lead_id: Mapped[str] = mapped_column(String(32), default='', index=True)
    product_id: Mapped[str] = mapped_column(String(32), default='')
    facts_json: Mapped[str] = mapped_column(Text, default='{}')
    last_event_id: Mapped[str] = mapped_column(String(220), default='')
    updated_at: Mapped[object] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

class WaSalesOpportunity(Base):
    __tablename__ = 'wa_sales_opportunities'
    __table_args__=(UniqueConstraint('chat_id','product_key','kind',name='uq_wa_sales_request'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    chat_id: Mapped[str] = mapped_column(String(160), index=True)
    lead_id: Mapped[str] = mapped_column(String(32), index=True)
    product_key: Mapped[str] = mapped_column(String(32), default='general')
    kind: Mapped[str] = mapped_column(String(40), default='demo')
    status: Mapped[str] = mapped_column(String(40), default='requested')
    notes: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow)

class WaSalesReview(Base):
    __tablename__ = 'wa_sales_reviews'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    message_id: Mapped[str] = mapped_column(String(32), unique=True)
    chat_id: Mapped[str] = mapped_column(String(160), index=True)
    reasons_json: Mapped[str] = mapped_column(Text, default='[]')
    status: Mapped[str] = mapped_column(String(25), default='pending')
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[object|None] = mapped_column(DateTime, nullable=True)
