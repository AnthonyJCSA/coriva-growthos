"""V3 additive schema. No existing table is altered or dropped."""
from sqlalchemy import String,Text,Integer,Float,Boolean,DateTime,ForeignKey,UniqueConstraint
from sqlalchemy.orm import Mapped,mapped_column
from .db import Base
from .models import uid,utcnow

class V3Business(Base):
 __tablename__='v3_workspaces'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 name:Mapped[str]=mapped_column(String(180),default='CORIVA PERÚ S.A.C.')
 brand:Mapped[str]=mapped_column(String(180),default='CORIVA')
 voice:Mapped[str]=mapped_column(Text,default='Profesional, concreto, humano')
 color:Mapped[str]=mapped_column(String(12),default='#2563eb')
 context_json:Mapped[str]=mapped_column(Text,default='{}')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3Product(Base):
 __tablename__='v3_products'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 workspace_id:Mapped[str]=mapped_column(String(32),ForeignKey('v3_workspaces.id'),index=True)
 name:Mapped[str]=mapped_column(String(160))
 description:Mapped[str]=mapped_column(Text,default='')
 audience:Mapped[str]=mapped_column(Text,default='')
 currency:Mapped[str]=mapped_column(String(8),default='PEN')
 tiers_json:Mapped[str]=mapped_column(Text,default='[]')
 claims_json:Mapped[str]=mapped_column(Text,default='[]')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3AgentConfig(Base):
 __tablename__='v3_agents'
 id:Mapped[str]=mapped_column(String(50),primary_key=True)
 label:Mapped[str]=mapped_column(String(120))
 instruction:Mapped[str]=mapped_column(Text,default='')
 provider:Mapped[str]=mapped_column(String(40),default='inherited')
 enabled:Mapped[bool]=mapped_column(Boolean,default=True)
 tools_json:Mapped[str]=mapped_column(Text,default='[]')
 calls:Mapped[int]=mapped_column(Integer,default=0)
 errors:Mapped[int]=mapped_column(Integer,default=0)

class V3Idea(Base):
 __tablename__='v3_content_ideas'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 workspace_id:Mapped[str]=mapped_column(String(32),index=True)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 problem:Mapped[str]=mapped_column(String(240))
 angle:Mapped[str]=mapped_column(String(180))
 format:Mapped[str]=mapped_column(String(80))
 channel:Mapped[str]=mapped_column(String(40),default='linkedin')
 score:Mapped[int]=mapped_column(Integer,default=0)
 reasoning:Mapped[str]=mapped_column(Text,default='')
 status:Mapped[str]=mapped_column(String(35),default='draft')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
 __table_args__=(UniqueConstraint('workspace_id','product_id','problem','angle','format',name='uq_idea_tuple'),)

class V3ContentReview(Base):
 __tablename__='v3_content_reviews'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 kind:Mapped[str]=mapped_column(String(40),default='copy')
 original:Mapped[str]=mapped_column(Text)
 revised:Mapped[str]=mapped_column(Text)
 rubric_json:Mapped[str]=mapped_column(Text)
 score:Mapped[int]=mapped_column(Integer)
 approved:Mapped[bool]=mapped_column(Boolean,default=False)
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3Magnet(Base):
 __tablename__='v3_micromagnets'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 workspace_id:Mapped[str]=mapped_column(String(32),index=True)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 slug:Mapped[str]=mapped_column(String(90),unique=True)
 title:Mapped[str]=mapped_column(String(220))
 kind:Mapped[str]=mapped_column(String(40),default='calculator')
 config_json:Mapped[str]=mapped_column(Text,default='{}')
 status:Mapped[str]=mapped_column(String(25),default='draft')
 version:Mapped[int]=mapped_column(Integer,default=1)
 views:Mapped[int]=mapped_column(Integer,default=0)
 conversions:Mapped[int]=mapped_column(Integer,default=0)
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3Landing(Base):
 __tablename__='v3_landings'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 workspace_id:Mapped[str]=mapped_column(String(32),index=True)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 magnet_id:Mapped[str]=mapped_column(String(32),default='')
 slug:Mapped[str]=mapped_column(String(90),unique=True)
 headline:Mapped[str]=mapped_column(String(220))
 subtitle:Mapped[str]=mapped_column(Text,default='')
 proof:Mapped[str]=mapped_column(Text,default='')
 cta:Mapped[str]=mapped_column(String(120),default='Solicitar demostración')
 version:Mapped[int]=mapped_column(Integer,default=1)
 variant:Mapped[str]=mapped_column(String(2),default='A')
 status:Mapped[str]=mapped_column(String(25),default='draft')
 visits:Mapped[int]=mapped_column(Integer,default=0)
 signups:Mapped[int]=mapped_column(Integer,default=0)
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3EmailSequence(Base):
 __tablename__='v3_email_sequences'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 workspace_id:Mapped[str]=mapped_column(String(32),index=True)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 name:Mapped[str]=mapped_column(String(160))
 messages_json:Mapped[str]=mapped_column(Text,default='[]')
 enabled:Mapped[bool]=mapped_column(Boolean,default=False)
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3EmailQueue(Base):
 __tablename__='v3_email_queue'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 sequence_id:Mapped[str]=mapped_column(String(32),index=True)
 lead_id:Mapped[str]=mapped_column(String(32),index=True)
 step:Mapped[int]=mapped_column(Integer,default=0)
 scheduled_at:Mapped[object]=mapped_column(DateTime)
 status:Mapped[str]=mapped_column(String(30),default='queued')
 error:Mapped[str]=mapped_column(Text,default='')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
 __table_args__=(UniqueConstraint('sequence_id','lead_id','step',name='uq_email_seq_step'),)

class V3Funnel(Base):
 __tablename__='v3_funnels'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 workspace_id:Mapped[str]=mapped_column(String(32),index=True)
 name:Mapped[str]=mapped_column(String(160))
 definition_json:Mapped[str]=mapped_column(Text,default='{}')
 enabled:Mapped[bool]=mapped_column(Boolean,default=False)
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3FunnelEvent(Base):
 __tablename__='v3_funnel_events'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 funnel_id:Mapped[str]=mapped_column(String(32),index=True)
 lead_id:Mapped[str]=mapped_column(String(32),default='',index=True)
 event_type:Mapped[str]=mapped_column(String(60))
 event_key:Mapped[str]=mapped_column(String(100),unique=True)
 state_json:Mapped[str]=mapped_column(Text,default='{}')
 status:Mapped[str]=mapped_column(String(25),default='queued')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3VideoJob(Base):
 __tablename__='v3_video_jobs'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 kind:Mapped[str]=mapped_column(String(60),default='reel')
 brief_json:Mapped[str]=mapped_column(Text,default='{}')
 status:Mapped[str]=mapped_column(String(35),default='draft')
 remote_id:Mapped[str]=mapped_column(String(150),default='')
 result_json:Mapped[str]=mapped_column(Text,default='{}')
 error:Mapped[str]=mapped_column(Text,default='')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3Signal(Base):
 __tablename__='v3_social_signals'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 platform:Mapped[str]=mapped_column(String(35))
 event_id:Mapped[str]=mapped_column(String(160),unique=True)
 kind:Mapped[str]=mapped_column(String(50))
 text:Mapped[str]=mapped_column(Text,default='')
 received_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
 action:Mapped[str]=mapped_column(String(40),default='review')

class V3Preference(Base):
 __tablename__='v3_preferences'
 name:Mapped[str]=mapped_column(String(80),primary_key=True)
 value_json:Mapped[str]=mapped_column(Text,default='{}')
 updated_at:Mapped[object]=mapped_column(DateTime,default=utcnow,onupdate=utcnow)

class V3AgentTrace(Base):
 __tablename__='v3_agent_traces'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 agent_id:Mapped[str]=mapped_column(String(50),index=True)
 run_id:Mapped[str]=mapped_column(String(32),default='')
 action:Mapped[str]=mapped_column(String(60))
 status:Mapped[str]=mapped_column(String(30))
 detail_json:Mapped[str]=mapped_column(Text,default='{}')
 duration_ms:Mapped[int]=mapped_column(Integer,default=0)
 cost_usd:Mapped[float]=mapped_column(Float,default=0)
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3LicenseSale(Base):
 __tablename__='v3_license_sales'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 lead_id:Mapped[str]=mapped_column(String(32),default='')
 amount_pen:Mapped[float]=mapped_column(Float,default=0)
 paid:Mapped[bool]=mapped_column(Boolean,default=False)
 founder_free:Mapped[bool]=mapped_column(Boolean,default=False)
 invoice_ref:Mapped[str]=mapped_column(String(150),default='')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class V3CampaignLink(Base):
 __tablename__='v3_campaign_links'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 campaign_id:Mapped[str]=mapped_column(String(32),unique=True)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 landing_id:Mapped[str]=mapped_column(String(32),default='')
 magnet_id:Mapped[str]=mapped_column(String(32),default='')
 sequence_id:Mapped[str]=mapped_column(String(32),default='')
 funnel_id:Mapped[str]=mapped_column(String(32),default='')

class V3EditorialItem(Base):
 __tablename__='v3_editorial_calendar'
 id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
 product_id:Mapped[str]=mapped_column(String(32),index=True)
 campaign_id:Mapped[str]=mapped_column(String(32),index=True,default='')
 content_idea_id:Mapped[str]=mapped_column(String(32),default='')
 scheduled_for:Mapped[object]=mapped_column(DateTime)
 channel:Mapped[str]=mapped_column(String(40),default='linkedin')
 title:Mapped[str]=mapped_column(String(220))
 caption:Mapped[str]=mapped_column(Text,default='')
 status:Mapped[str]=mapped_column(String(30),default='draft')
 created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
