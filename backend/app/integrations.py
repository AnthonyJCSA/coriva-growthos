"""Official API adapters. Never report success before a provider confirms it."""
from datetime import datetime,timedelta,timezone
import json, hashlib,hmac
import httpx
from .config import settings

class IntegrationError(Exception): pass

def availability():
 s=settings()
 return {
  'ollama': {'configured':bool(s.ollama_url),'enabled':s.ai_provider=='ollama','model':s.ollama_model},
  'openai':{'configured':bool(s.openai_api_key),'enabled':s.ai_provider=='openai','model':s.openai_model},
  'meta':{'configured':bool(s.meta_token and s.meta_ad_account_id)},
  'google_ads':{'configured':bool(s.google_ads_developer_token and s.google_ads_customer_id and s.google_ads_refresh_token and s.google_ads_client_id and s.google_ads_client_secret)},
  'whatsapp':{'configured':bool(s.whatsapp_token and s.whatsapp_phone_number_id),'auto_reply':s.whatsapp_auto_reply},
  'google_calendar':{'configured':bool(s.google_calendar_id and s.google_calendar_service_account_file)},
  'video':{'configured':True,'requires_ffmpeg_and_real_footage':True},
 }

def verify_signature(payload:bytes,signature:str) -> bool:
 secret=settings().whatsapp_app_secret
 if not secret: return False
 expected='sha256='+hmac.new(secret.encode(),payload,hashlib.sha256).hexdigest()
 return hmac.compare_digest(expected,signature or '')

async def whatsapp_send(phone:str,body:str)->str:
 s=settings()
 if not(s.whatsapp_token and s.whatsapp_phone_number_id): raise IntegrationError('WhatsApp Cloud API no configurada')
 if not phone or not phone.lstrip('+').isdigit(): raise IntegrationError('Teléfono internacional inválido')
 url=f'https://graph.facebook.com/{s.meta_graph_version}/{s.whatsapp_phone_number_id}/messages'
 payload={'messaging_product':'whatsapp','to':phone.lstrip('+'),'type':'text','text':{'preview_url':False,'body':body}}
 async with httpx.AsyncClient(timeout=25) as client:
  r=await client.post(url,headers={'Authorization':f'Bearer {s.whatsapp_token}'},json=payload)
 if r.status_code>=400: raise IntegrationError(f'WhatsApp HTTP {r.status_code}: {r.text[:250]}')
 try:return r.json()['messages'][0]['id']
 except (IndexError,KeyError,ValueError) as exc: raise IntegrationError('WhatsApp no devolvió ID de mensaje') from exc

async def meta_create_paused(name:str)->str:
 s=settings()
 if not(s.meta_token and s.meta_ad_account_id): raise IntegrationError('Configura META_TOKEN y META_AD_ACCOUNT_ID')
 account=s.meta_ad_account_id.removeprefix('act_')
 url=f'https://graph.facebook.com/{s.meta_graph_version}/act_{account}/campaigns'
 async with httpx.AsyncClient(timeout=30) as client:
  r=await client.post(url,data={'name':name,'objective':'OUTCOME_LEADS','status':'PAUSED','buying_type':'AUCTION','special_ad_categories':'[]','access_token':s.meta_token})
 if r.status_code>=400: raise IntegrationError(f'Meta HTTP {r.status_code}: {r.text[:250]}')
 try:return str(r.json()['id'])
 except (KeyError,ValueError) as exc: raise IntegrationError('Meta no confirmó el ID de campaña') from exc

async def meta_insights(since:str,until:str):
 s=settings()
 if not(s.meta_token and s.meta_ad_account_id):raise IntegrationError('Meta Ads no configurado')
 account=s.meta_ad_account_id.removeprefix('act_')
 url=f'https://graph.facebook.com/{s.meta_graph_version}/act_{account}/insights'
 params={'access_token':s.meta_token,'fields':'campaign_id,campaign_name,spend,impressions,clicks,actions,date_start,date_stop','level':'campaign','time_increment':1,'time_range':json.dumps({'since':since,'until':until}),'limit':500}
 out=[]
 async with httpx.AsyncClient(timeout=35) as client:
  acct=await client.get(f'https://graph.facebook.com/{s.meta_graph_version}/act_{account}',params={'fields':'currency','access_token':s.meta_token})
  if acct.status_code>=400:raise IntegrationError('No se pudo leer divisa de cuenta Meta: '+acct.text[:200])
  currency=acct.json().get('currency','UNSPECIFIED')
  for _ in range(20):
   response=await client.get(url,params=params)
   if response.status_code>=400:raise IntegrationError(f'Meta Insights HTTP {response.status_code}: {response.text[:250]}')
   data=response.json();out.extend(data.get('data',[]))
   next_page=data.get('paging',{}).get('next')
   if not next_page:break
   url=next_page;params={}
 return [dict(platform='meta',currency=currency,external_campaign=x.get('campaign_id',''),campaign_name=x.get('campaign_name',''),day=x['date_start'],spend=float(x.get('spend',0)),impressions=int(x.get('impressions',0)),clicks=int(x.get('clicks',0)),leads=sum(int(float(a.get('value',0))) for a in x.get('actions',[]) if a.get('action_type') in {'lead','onsite_conversion.lead_grouped','offsite_conversion.fb_pixel_lead'})) for x in out]

async def google_ads_insights(since:str,until:str):
 s=settings()
 required=[s.google_ads_developer_token,s.google_ads_customer_id,s.google_ads_client_id,s.google_ads_client_secret,s.google_ads_refresh_token]
 if not all(required):raise IntegrationError('Google Ads API no configurada; faltan developer token, customer ID o credenciales OAuth')
 async with httpx.AsyncClient(timeout=35) as client:
  tok=await client.post('https://oauth2.googleapis.com/token',data={'client_id':s.google_ads_client_id,'client_secret':s.google_ads_client_secret,'refresh_token':s.google_ads_refresh_token,'grant_type':'refresh_token'})
  if tok.status_code>=400:raise IntegrationError('OAuth Google Ads falló: '+tok.text[:250])
  token=tok.json()['access_token']
  query=f"SELECT segments.date, campaign.id, campaign.name, metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions, customer.currency_code FROM campaign WHERE segments.date BETWEEN '{since}' AND '{until}'"
  cid=''.join(x for x in s.google_ads_customer_id if x.isdigit())
  r=await client.post(f'https://googleads.googleapis.com/{s.google_ads_api_version}/customers/{cid}/googleAds:searchStream',headers={'Authorization':f'Bearer {token}','developer-token':s.google_ads_developer_token},json={'query':query})
  if r.status_code>=400:raise IntegrationError('Google Ads HTTP '+str(r.status_code)+': '+r.text[:250])
  out=[]
  for batch in r.json():
   for row in batch.get('results',[]):
    metrics=row.get('metrics',{}); campaign=row.get('campaign',{})
    out.append(dict(platform='google',currency=row.get('customer',{}).get('currencyCode','UNSPECIFIED'),external_campaign=str(campaign.get('id','')),campaign_name=campaign.get('name',''),day=row.get('segments',{}).get('date'),spend=float(metrics.get('costMicros',0))/1_000_000,impressions=int(metrics.get('impressions',0)),clicks=int(metrics.get('clicks',0)),leads=int(float(metrics.get('conversions',0)))))
 return out  # spend in the Google Ads account currency, not necessarily PEN

def create_calendar_event(title,start,duration,attendee_email=''):
 s=settings()
 if not(s.google_calendar_id and s.google_calendar_service_account_file):return None
 try:
  from google.oauth2 import service_account
  from google.auth.transport.requests import AuthorizedSession
  creds=service_account.Credentials.from_service_account_file(s.google_calendar_service_account_file,scopes=['https://www.googleapis.com/auth/calendar.events'])
  session=AuthorizedSession(creds)
  payload={'summary':title,'start':{'dateTime':start.isoformat(),'timeZone':'America/Lima'},'end':{'dateTime':(start+timedelta(minutes=duration)).isoformat(),'timeZone':'America/Lima'}}
  # Service accounts may not be permitted to invite guests; record internal event only.
  res=session.post('https://www.googleapis.com/calendar/v3/calendars/'+s.google_calendar_id.replace('@','%40')+'/events',json=payload,timeout=20)
  if res.status_code>=400:raise IntegrationError(f'Calendar HTTP {res.status_code}: {res.text[:250]}')
  return res.json()['id']
 except IntegrationError:raise
 except Exception as exc:raise IntegrationError(f'Calendar: {type(exc).__name__}: {str(exc)[:220]}') from exc
