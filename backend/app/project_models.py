"""Additive GrowthOS project registry; keeps v3_workspaces and v3_products intact.

Project == a commercial context, not an authorization boundary between customer tenants.
The existing deployment has one administrator API key: do not expose this UI to buyers.
"""
from sqlalchemy import String, Text, DateTime, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from .db import Base
from .models import uid, utcnow

class GrowthProject(Base):
    __tablename__ = 'growth_projects'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(String(32), ForeignKey('v3_workspaces.id'), nullable=False, index=True)
    product_id: Mapped[str] = mapped_column(String(32), ForeignKey('v3_products.id'), nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    company_name: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(20), default='draft', nullable=False)
    origin: Mapped[str] = mapped_column(String(20), default='operator', nullable=False)
    knowledge_mode: Mapped[str] = mapped_column(String(20), default='scoped', nullable=False)
    settings_json: Mapped[str] = mapped_column(Text, default='{}', nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[object] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)

class GrowthProjectLink(Base):
    """One record belongs to at most one project; no destructive FK into legacy resources."""
    __tablename__ = 'growth_project_links'
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    project_id: Mapped[str] = mapped_column(String(32), ForeignKey('growth_projects.id'), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(25), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(160), nullable=False)
    created_at: Mapped[object] = mapped_column(DateTime, default=utcnow, nullable=False)
    __table_args__ = (
        UniqueConstraint('resource_type','resource_id',name='uq_growth_project_resource_owner'),
        Index('ix_growth_project_resource_lookup','project_id','resource_type'),
    )
