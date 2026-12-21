"""Run as a separate service. One durable worker by default; no auto-spending actions."""
import asyncio, logging
from datetime import timedelta
from sqlalchemy import select
from .db import SessionLocal,Base,engine
from .models import utcnow
from .autopilot_models import AgentRun
from .autopilot_engine import execute_run,scheduled_tick,process_social
from .auto_sync import sync_recent_ads
from .v3_api import deliver_due_emails, seed_v3
from .config import settings
from .commerce50 import process_receipts,process_notifications
from .ops51 import worker_loop as ops_worker_loop
from .autonomous52 import worker_loop as autonomous_worker_loop
from . import payments41, moodle54
from . import wa_sales_models  # metadata for GrowthOS 3.2

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')

async def one_cycle():
 await process_receipts()
 await moodle54.process()
 await moodle54.notify()
 await process_notifications()
 with SessionLocal() as db:
  scheduled_tick(db)
  runs=db.scalars(select(AgentRun).where(AgentRun.status=='queued').order_by(AgentRun.created_at).limit(4)).all()
  # Recover stale worker crash; completed checkpoints are reused.
  stale=db.scalars(select(AgentRun).where(AgentRun.status=='running',AgentRun.lease_at<utcnow()-timedelta(minutes=10)).limit(4)).all()
  ids=list(dict.fromkeys([x.id for x in runs+stale]))
 if any(x.mode in ('review','monitor') for x in runs+stale):
  result=await sync_recent_ads(7)
  logging.info('Actualización de métricas (solo lectura): %s',result)
 for run_id in ids:await execute_run(run_id)
 await process_social()
 # SMTP stays disabled by default; outbound requires consent and explicit opt-in.
 await asyncio.to_thread(deliver_due_emails)
 return len(ids)

async def commerce_loop():
 logging.info('GrowthOS worker iniciado; polling cada %s s',settings().worker_poll_seconds)
 while True:
  try:
   n=await one_cycle()
   if n:logging.info('Procesadas %s ejecuciones',n)
  except Exception:logging.exception('Fallo de ciclo; se reintentará')
  await asyncio.sleep(max(2,settings().worker_poll_seconds))

async def main():
 Base.metadata.create_all(bind=engine)
 with SessionLocal() as db:seed_v3(db)
 await asyncio.gather(commerce_loop(),ops_worker_loop(),autonomous_worker_loop())

if __name__=='__main__':asyncio.run(main())
