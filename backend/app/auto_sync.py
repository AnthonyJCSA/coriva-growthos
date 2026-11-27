"""Read-only advertising data refresh. Never updates campaigns or budgets."""
from datetime import date,timedelta,datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select
from .config import settings
from .db import SessionLocal
from .integrations import meta_insights,google_ads_insights,IntegrationError
from .models import Metric,Audit

async def sync_recent_ads(days=7):
 s=settings()
 today=datetime.now(ZoneInfo('America/Lima')).date()
 since=(today-timedelta(days=days)).isoformat();until=today.isoformat()
 results={}
 providers={
  'meta':(bool(s.meta_token and s.meta_ad_account_id),meta_insights),
  'google':(all([s.google_ads_developer_token,s.google_ads_customer_id,s.google_ads_refresh_token,s.google_ads_client_id,s.google_ads_client_secret]),google_ads_insights)
 }
 for name,(configured,fetch) in providers.items():
  if not configured:results[name]={'status':'not_configured'};continue
  try:
   records=await fetch(since,until)
   with SessionLocal() as db:
    n=0
    for data in records:
     if not data.get('day') or not data.get('external_campaign'):continue
     m=db.scalar(select(Metric).where(Metric.platform==data['platform'],Metric.external_campaign==data['external_campaign'],Metric.day==data['day']))
     if not m:m=Metric();db.add(m)
     for k in ('platform','currency','external_campaign','campaign_name','day','spend','impressions','clicks','leads'):
      if k in data:setattr(m,k,data[k])
     n+=1
    db.add(Audit(action='auto_sync',entity='metric',detail=f'{name}: {n} fechas/campañas'))
    db.commit()
   results[name]={'status':'synced','records':n}
  except Exception as exc:
   results[name]={'status':'failed','type':type(exc).__name__}
   with SessionLocal() as db:
    db.add(Audit(action='auto_sync_failed',entity='metric',detail=f'{name}: {type(exc).__name__}'));db.commit()
 return results
