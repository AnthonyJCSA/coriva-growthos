"""GrowthOS 2.0 additions only: preserves v1 schema/data; create_all adds tables."""
from sqlalchemy import String, Text, Integer, DateTime, Float, Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, utcnow

class AgentRun(Base):
    __tablename__='agent_runs'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    objective: Mapped[str]=mapped_column(Text)
    mode: Mapped[str]=mapped_column(String(30),default='launch')
    status: Mapped[str]=mapped_column(String(30),default='queued',index=True)
    owner: Mapped[str]=mapped_column(String(60),default='CORIVA')
    current_step: Mapped[str]=mapped_column(String(70),default='')
    error: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)
    updated_at: Mapped[object]=mapped_column(DateTime,default=utcnow,onupdate=utcnow)
    lease_at: Mapped[object|None]=mapped_column(DateTime,nullable=True)
    attempts: Mapped[int]=mapped_column(Integer,default=0)

class AgentStep(Base):
    __tablename__='agent_steps'
    __table_args__=(UniqueConstraint('run_id','step_key',name='uq_agent_run_step'),)
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    run_id: Mapped[str]=mapped_column(String(32),ForeignKey('agent_runs.id'),index=True)
    step_key: Mapped[str]=mapped_column(String(70))
    phase: Mapped[int]=mapped_column(Integer,default=1)
    label: Mapped[str]=mapped_column(String(150))
    status: Mapped[str]=mapped_column(String(35),default='queued')
    result_json: Mapped[str]=mapped_column(Text,default='{}')
    error: Mapped[str]=mapped_column(Text,default='')
    finished_at: Mapped[object|None]=mapped_column(DateTime,nullable=True)

class Evidence(Base):
    __tablename__='evidence'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    run_id: Mapped[str]=mapped_column(String(32),index=True,default='')
    kind: Mapped[str]=mapped_column(String(30),default='web')
    title: Mapped[str]=mapped_column(String(240),default='')
    url: Mapped[str]=mapped_column(Text,default='')
    excerpt: Mapped[str]=mapped_column(Text,default='')
    origin: Mapped[str]=mapped_column(String(50),default='operator')
    fetched_at: Mapped[object]=mapped_column(DateTime,default=utcnow)

class Knowledge(Base):
    __tablename__='knowledge'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    title: Mapped[str]=mapped_column(String(240))
    body: Mapped[str]=mapped_column(Text)
    source: Mapped[str]=mapped_column(String(400),default='')
    status: Mapped[str]=mapped_column(String(24),default='provisional')
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)

class Approval(Base):
    __tablename__='approvals'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    run_id: Mapped[str]=mapped_column(String(32),default='',index=True)
    kind: Mapped[str]=mapped_column(String(50))
    target_id: Mapped[str]=mapped_column(String(70),default='')
    title: Mapped[str]=mapped_column(String(220))
    details_json: Mapped[str]=mapped_column(Text,default='{}')
    status: Mapped[str]=mapped_column(String(25),default='pending')
    decided_at: Mapped[object|None]=mapped_column(DateTime,nullable=True)
    note: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)

class LandingDraft(Base):
    __tablename__='landing_drafts'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    run_id: Mapped[str]=mapped_column(String(32),default='')
    slug: Mapped[str]=mapped_column(String(100),unique=True)
    headline: Mapped[str]=mapped_column(String(220))
    subtitle: Mapped[str]=mapped_column(Text)
    cta: Mapped[str]=mapped_column(String(120),default='Solicitar diagnóstico')
    status: Mapped[str]=mapped_column(String(30),default='draft')
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)

class SocialPost(Base):
    __tablename__='social_posts'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    creative_id: Mapped[str]=mapped_column(String(32),ForeignKey('creatives.id'))
    channel: Mapped[str]=mapped_column(String(35),default='export')
    status: Mapped[str]=mapped_column(String(35),default='pending_approval')
    scheduled_at: Mapped[object]=mapped_column(DateTime)
    approved_at: Mapped[object|None]=mapped_column(DateTime,nullable=True)
    published_at: Mapped[object|None]=mapped_column(DateTime,nullable=True)
    provider_id: Mapped[str]=mapped_column(String(160),default='')
    error: Mapped[str]=mapped_column(Text,default='')

class Rulebook(Base):
    __tablename__='rulebooks'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    name: Mapped[str]=mapped_column(String(70),unique=True)
    cadence: Mapped[str]=mapped_column(String(18),default='daily')
    enabled: Mapped[bool]=mapped_column(Boolean,default=False)
    last_period: Mapped[str]=mapped_column(String(32),default='')
    last_run_at: Mapped[object|None]=mapped_column(DateTime,nullable=True)

class Insight(Base):
    __tablename__='insights'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    run_id: Mapped[str]=mapped_column(String(32),default='',index=True)
    kind: Mapped[str]=mapped_column(String(50),default='recommendation')
    title: Mapped[str]=mapped_column(String(210))
    rationale: Mapped[str]=mapped_column(Text)
    evidence_json: Mapped[str]=mapped_column(Text,default='{}')
    priority: Mapped[str]=mapped_column(String(20),default='medium')
    status: Mapped[str]=mapped_column(String(20),default='open')
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)

class Conversion(Base):
    __tablename__='conversions'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    lead_id: Mapped[str]=mapped_column(String(32),ForeignKey('leads.id'),index=True)
    event_type: Mapped[str]=mapped_column(String(35))
    source: Mapped[str]=mapped_column(String(70),default='crm')
    campaign_id: Mapped[str]=mapped_column(String(120),default='')
    value: Mapped[float]=mapped_column(Float,default=0)
    currency: Mapped[str]=mapped_column(String(12),default='PEN')
    occurred_at: Mapped[object]=mapped_column(DateTime,default=utcnow)
    note: Mapped[str]=mapped_column(Text,default='')

class MetaBundle(Base):
    """External IDs checkpointed after each API call; uncertain responses never automatically retried."""
    __tablename__='meta_bundles'
    id: Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    campaign_id: Mapped[str]=mapped_column(String(32),ForeignKey('campaigns.id'))
    creative_id: Mapped[str]=mapped_column(String(32),ForeignKey('creatives.id'))
    landing_url: Mapped[str]=mapped_column(Text)
    daily_budget: Mapped[float]=mapped_column(Float)
    status: Mapped[str]=mapped_column(String(35),default='pending_approval')
    external_campaign_id: Mapped[str]=mapped_column(String(120),default='')
    external_adset_id: Mapped[str]=mapped_column(String(120),default='')
    external_image_hash: Mapped[str]=mapped_column(String(120),default='')
    external_creative_id: Mapped[str]=mapped_column(String(120),default='')
    external_ad_id: Mapped[str]=mapped_column(String(120),default='')
    error: Mapped[str]=mapped_column(Text,default='')
    created_at: Mapped[object]=mapped_column(DateTime,default=utcnow)
