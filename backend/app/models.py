from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import String, Integer, DateTime, Boolean, ForeignKey, Float, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base

def uid(): return uuid4().hex

def utcnow(): return datetime.now(timezone.utc).replace(tzinfo=None)

class Business(Base):
    __tablename__ = 'business'
    id: Mapped[int] = mapped_column(Integer,primary_key=True,default=1)
    name: Mapped[str] = mapped_column(String(200),default='CORIVA PERÚ S.A.C.')
    offer: Mapped[str] = mapped_column(Text,default='')
    audience: Mapped[str] = mapped_column(Text,default='')
    proof: Mapped[str] = mapped_column(Text,default='')
    positioning: Mapped[str] = mapped_column(Text,default='')
    website: Mapped[str] = mapped_column(String(350),default='')
    contact_whatsapp: Mapped[str] = mapped_column(String(30),default='')
    offer_price: Mapped[float] = mapped_column(Float,default=0)
    target_margin: Mapped[float] = mapped_column(Float,default=40)

class Lead(Base):
    __tablename__ = 'leads'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    name: Mapped[str] = mapped_column(String(180),default='')
    company: Mapped[str] = mapped_column(String(200),default='')
    email: Mapped[str] = mapped_column(String(240),default='')
    phone: Mapped[str] = mapped_column(String(60),default='',index=True)
    need: Mapped[str] = mapped_column(Text,default='')
    source: Mapped[str] = mapped_column(String(70),default='manual')
    status: Mapped[str] = mapped_column(String(50),default='nuevo')
    budget: Mapped[float] = mapped_column(Float,default=0)
    deal_value: Mapped[float] = mapped_column(Float,default=0)
    score: Mapped[int] = mapped_column(Integer,default=0)
    consent_marketing: Mapped[bool] = mapped_column(Boolean,default=False)
    privacy_accepted: Mapped[bool] = mapped_column(Boolean,default=False)
    notes: Mapped[str] = mapped_column(Text,default='')
    last_inbound_at: Mapped[datetime|None] = mapped_column(DateTime,nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow,onupdate=utcnow)

class Campaign(Base):
    __tablename__ = 'campaigns'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    name: Mapped[str] = mapped_column(String(200))
    platform: Mapped[str] = mapped_column(String(30),default='meta')
    objective: Mapped[str] = mapped_column(String(90),default='leads')
    audience: Mapped[str] = mapped_column(Text,default='')
    message: Mapped[str] = mapped_column(Text,default='')
    budget_daily: Mapped[float] = mapped_column(Float,default=15)
    status: Mapped[str] = mapped_column(String(40),default='borrador')
    external_id: Mapped[str] = mapped_column(String(90),default='')
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)

class Creative(Base):
    __tablename__ = 'creatives'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    title: Mapped[str] = mapped_column(String(180),default='')
    kind: Mapped[str] = mapped_column(String(40),default='post')
    channel: Mapped[str] = mapped_column(String(50),default='linkedin')
    headline: Mapped[str] = mapped_column(String(240),default='')
    body: Mapped[str] = mapped_column(Text,default='')
    cta: Mapped[str] = mapped_column(String(200),default='')
    script: Mapped[str] = mapped_column(Text,default='')
    status: Mapped[str] = mapped_column(String(40),default='borrador')
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)

class Touch(Base):
    __tablename__ = 'touches'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    lead_id: Mapped[str] = mapped_column(String(32),ForeignKey('leads.id'),index=True)
    channel: Mapped[str] = mapped_column(String(40),default='manual')
    direction: Mapped[str] = mapped_column(String(20),default='in')
    body: Mapped[str] = mapped_column(Text,default='')
    status: Mapped[str] = mapped_column(String(32),default='registrado')
    external_id: Mapped[str|None] = mapped_column(String(140),unique=True,nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)

class Meeting(Base):
    __tablename__ = 'meetings'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    lead_id: Mapped[str] = mapped_column(String(32),ForeignKey('leads.id'))
    title: Mapped[str] = mapped_column(String(250))
    start_at: Mapped[datetime] = mapped_column(DateTime)
    duration_minutes: Mapped[int] = mapped_column(Integer,default=30)
    google_event_id: Mapped[str] = mapped_column(String(180),default='')
    status: Mapped[str] = mapped_column(String(40),default='local')
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)

class Metric(Base):
    __tablename__ = 'metrics'
    __table_args__ = (UniqueConstraint('platform','external_campaign','day',name='uq_metric_daily'),)
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    platform: Mapped[str] = mapped_column(String(40))
    currency: Mapped[str] = mapped_column(String(10),default='PEN')
    external_campaign: Mapped[str] = mapped_column(String(120))
    campaign_name: Mapped[str] = mapped_column(String(250),default='')
    day: Mapped[str] = mapped_column(String(10))
    spend: Mapped[float] = mapped_column(Float,default=0)
    impressions: Mapped[int] = mapped_column(Integer,default=0)
    clicks: Mapped[int] = mapped_column(Integer,default=0)
    leads: Mapped[int] = mapped_column(Integer,default=0)

class Asset(Base):
    __tablename__ = 'assets'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(100))
    mime: Mapped[str] = mapped_column(String(100),default='')
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)

class Job(Base):
    __tablename__ = 'jobs'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    title: Mapped[str] = mapped_column(String(250))
    owner: Mapped[str] = mapped_column(String(80),default='CORIVA')
    category: Mapped[str] = mapped_column(String(50),default='comercial')
    status: Mapped[str] = mapped_column(String(35),default='pendiente')
    due_at: Mapped[datetime|None] = mapped_column(DateTime,nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)

class Audit(Base):
    __tablename__ = 'audit'
    id: Mapped[str] = mapped_column(String(32),primary_key=True,default=uid)
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(60))
    ref_id: Mapped[str] = mapped_column(String(140),default='')
    detail: Mapped[str] = mapped_column(Text,default='')
    at: Mapped[datetime] = mapped_column(DateTime,default=utcnow)
