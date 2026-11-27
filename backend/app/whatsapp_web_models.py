"""Additional WhatsApp Web bridge tables. Does not modify the existing CRM schema."""
from sqlalchemy import String, Text, Boolean, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, utcnow

class WebChat(Base):
    __tablename__ = 'wa_web_chats'
    id:Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    chat_id:Mapped[str] = mapped_column(String(160), unique=True, index=True)
    display_name:Mapped[str] = mapped_column(String(180), default='')
    phone:Mapped[str] = mapped_column(String(60), default='')
    lead_id:Mapped[str] = mapped_column(String(32), default='', index=True)
    product_id:Mapped[str] = mapped_column(String(32), default='')
    mode:Mapped[str] = mapped_column(String(20), default='bot')
    opted_out:Mapped[bool] = mapped_column(Boolean, default=False)
    last_inbound_at:Mapped[object] = mapped_column(DateTime, nullable=True)
    last_reply_at:Mapped[object] = mapped_column(DateTime, nullable=True)
    created_at:Mapped[object] = mapped_column(DateTime, default=utcnow)

class WebMessage(Base):
    __tablename__ = 'wa_web_messages'
    id:Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    chat_id:Mapped[str] = mapped_column(String(160), index=True)
    external_id:Mapped[str] = mapped_column(String(220), unique=True, nullable=True)
    related_id:Mapped[str] = mapped_column(String(220), default='')
    direction:Mapped[str] = mapped_column(String(8), default='in')
    body:Mapped[str] = mapped_column(Text, default='')
    state:Mapped[str] = mapped_column(String(30), default='received')
    error:Mapped[str] = mapped_column(Text, default='')
    created_at:Mapped[object] = mapped_column(DateTime, default=utcnow)

class WebPreference(Base):
    __tablename__ = 'wa_web_preferences'
    key:Mapped[str] = mapped_column(String(70), primary_key=True)
    value:Mapped[str] = mapped_column(Text, default='{}')
    updated_at:Mapped[object] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
