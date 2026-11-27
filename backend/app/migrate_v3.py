"""Non-destructive, idempotent V3 schema bootstrap. Does NOT use drop/alter statements.
Call after a verified PostgreSQL backup; all V2 tables are preserved.
"""
from sqlalchemy import inspect
from .db import Base,engine,SessionLocal
from . import models,autopilot_models,v3_models  # register complete metadata
from .v3_api import seed_v3

def run():
 existing=set(inspect(engine).get_table_names())
 new=[table for table in Base.metadata.sorted_tables if table.name.startswith('v3_')]
 for table in new:table.create(bind=engine,checkfirst=True)
 with SessionLocal() as db:seed_v3(db)
 after=set(inspect(engine).get_table_names())
 missing=[t.name for t in new if t.name not in after]
 removed=sorted(existing-after)
 if removed or missing:raise RuntimeError(f'Migration validation failed: removed={removed}, missing={missing}')
 return {'added':sorted(after-existing),'preserved':len(existing),'removed':removed,'ok':True}

if __name__=='__main__':
 import json
 print(json.dumps(run(),ensure_ascii=False,indent=2))
