"""Versioned additive data migration. Old records are retained, never auto-approved.
Run after the existing metadata bootstrap; only one API replica should initialize.
"""
import json
from decimal import Decimal
from sqlalchemy import select
from .commerce50 import SchemaRelease,ReceiptFacts,Fulfillment,apply_facts,event
from .payments41 import PaymentReceipt,PaymentOrder,PaymentConfig

def migrate(db):
    version='005_commerce50'
    if db.get(SchemaRelease,version):return
    for r,o in db.execute(select(PaymentReceipt,PaymentOrder).join(PaymentOrder,PaymentReceipt.order_id==PaymentOrder.id)):
        if db.get(ReceiptFacts,r.id):continue
        cfg=db.get(PaymentConfig,o.project_id)
        duplicate=bool(db.scalar(select(PaymentReceipt.id).where(PaymentReceipt.sha256==r.sha256,PaymentReceipt.order_id!=o.id).limit(1)))
        f=ReceiptFacts(receipt_id=r.id,expected_amount=Decimal(o.amount),expected_beneficiary=cfg.beneficiary if cfg else '',duplicate=duplicate,external_allowed=False,status='queued',provider='legacy_local',legacy_analysis=r.analysis or '')
        db.add(f)
        # Legacy JSON remains intact; schedule fresh local extraction on each stored image.
        event(db,o.project_id,'receipt.received',r.id,queued=True)
    for o in db.scalars(select(PaymentOrder).where(PaymentOrder.status=='approved')):
        if not db.get(Fulfillment,o.id):db.add(Fulfillment(order_id=o.id,status='pending'))
    db.add(SchemaRelease(version=version));db.commit()
