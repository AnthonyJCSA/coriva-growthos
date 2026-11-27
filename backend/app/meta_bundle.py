"""Meta Marketing API: complete PAUSED web-traffic ad bundle. No activation or spending.
This requires pre-approved copy + image and a real public HTTPS landing URL.
"""
from __future__ import annotations
import json
from pathlib import Path
import httpx
from .artwork import render_post
from .config import settings
from .db import SessionLocal
from .models import Campaign,Creative,utcnow,Audit
from .autopilot_models import MetaBundle

class MetaBundleError(Exception):pass

async def graph_post(client,endpoint,data,files=None):
 s=settings()
 url='https://graph.facebook.com/'+s.meta_graph_version+'/'+endpoint.strip('/')
 if files:
  response=await client.post(url,data=data,files=files)
 else:response=await client.post(url,data=data)
 if response.status_code>=400:raise MetaBundleError('Meta HTTP '+str(response.status_code)+': '+response.text[:270])
 try:return response.json()
 except ValueError as exc:raise MetaBundleError('Meta devolvió JSON inválido') from exc

def save_checkpoint(bundle_id,field,value,status='creating'):
 with SessionLocal() as db:
  b=db.get(MetaBundle,bundle_id)
  setattr(b,field,str(value));b.status=status;db.commit()

async def build_paused_bundle(bundle_id:str):
 s=settings()
 if not(s.meta_token and s.meta_ad_account_id and s.meta_page_id):raise MetaBundleError('META_TOKEN, META_AD_ACCOUNT_ID y META_PAGE_ID son obligatorios')
 with SessionLocal() as db:
  b=db.get(MetaBundle,bundle_id)
  if not b:raise MetaBundleError('Paquete inexistente')
  if b.status!='approved':raise MetaBundleError('Paquete no aprobado o ya ejecutado')
  campaign=db.get(Campaign,b.campaign_id);creative=db.get(Creative,b.creative_id)
  if not campaign or not creative or campaign.status!='aprobada' or creative.status!='aprobada':raise MetaBundleError('Aprobación de campaña y creativo obligatoria')
  if b.daily_budget>s.max_ad_daily_budget or b.daily_budget<=0:raise MetaBundleError('Presupuesto por encima del límite del operador')
  if not b.landing_url.startswith('https://'):raise MetaBundleError('La landing debe ser HTTPS pública')
  account=s.meta_ad_account_id.removeprefix('act_')
  campaign_name=campaign.name
  creative_title=creative.title
  creative_headline=creative.headline
  creative_body=creative.body
  creative_cta=creative.cta
  creative_channel=creative.channel
  landing_url=b.landing_url
  budget=b.daily_budget
  b.status='creating';db.commit()
 try:
  headers={'Authorization':'Bearer '+s.meta_token}
  async with httpx.AsyncClient(headers=headers,timeout=35) as client:
   act=f'act_{account}'
   account_data=await client.get(f'https://graph.facebook.com/{s.meta_graph_version}/{act}',params={'fields':'currency'})
   if account_data.status_code>=400:raise MetaBundleError('No se pudo consultar la divisa de Meta: '+account_data.text[:200])
   currency=account_data.json().get('currency')
   if currency!='PEN':raise MetaBundleError('Seguridad presupuestaria: esta implementación exige cuenta publicitaria en PEN. Encontrada: '+str(currency))
   # No retries for uncertain external POST outcomes. Checkpoint after each success.
   bdata={'name':campaign_name+' [GrowthOS PAUSADO]','objective':'OUTCOME_TRAFFIC','status':'PAUSED','buying_type':'AUCTION','special_ad_categories':'[]'}
   res=await graph_post(client,f'{act}/campaigns',bdata)
   cid=res.get('id')
   if not cid:raise MetaBundleError('Meta no confirmó ID campaña')
   save_checkpoint(bundle_id,'external_campaign_id',cid)
   adset={'name':campaign_name+' - Audiencia Perú','campaign_id':cid,'daily_budget':str(round(budget*100)),'billing_event':'IMPRESSIONS','optimization_goal':'LINK_CLICKS','status':'PAUSED','targeting':json.dumps({'geo_locations':{'countries':['PE']},'age_min':24,'age_max':65}), 'destination_type':'WEBSITE'}
   res=await graph_post(client,f'{act}/adsets',adset)
   adset_id=res.get('id')
   if not adset_id:raise MetaBundleError('Meta no confirmó ID conjunto')
   save_checkpoint(bundle_id,'external_adset_id',adset_id)
   name=render_post(creative_headline,creative_body,creative_cta,creative_channel)
   path=Path(s.media_dir)/name
   with path.open('rb') as fp:
    res=await graph_post(client,f'{act}/adimages',{},files={'filename':(name,fp,'image/png')})
   img=(res.get('images') or {}).get(name,{})
   image_hash=img.get('hash')
   if not image_hash:raise MetaBundleError('Meta no confirmó hash de imagen')
   save_checkpoint(bundle_id,'external_image_hash',image_hash)
   spec={'page_id':s.meta_page_id,'link_data':{'message':(creative_body or creative_headline)[:1000],'link':landing_url,'image_hash':image_hash,'call_to_action':{'type':'LEARN_MORE','value':{'link':landing_url}}}}
   res=await graph_post(client,f'{act}/adcreatives',{'name':creative_title+' [GrowthOS]','object_story_spec':json.dumps(spec)})
   creative_id=res.get('id')
   if not creative_id:raise MetaBundleError('Meta no confirmó creativo')
   save_checkpoint(bundle_id,'external_creative_id',creative_id)
   res=await graph_post(client,f'{act}/ads',{'name':campaign_name+' [PAUSADO]','adset_id':adset_id,'creative':json.dumps({'creative_id':creative_id}),'status':'PAUSED'})
   ad_id=res.get('id')
   if not ad_id:raise MetaBundleError('Meta no confirmó anuncio')
   save_checkpoint(bundle_id,'external_ad_id',ad_id,status='created_paused')
   with SessionLocal() as db:
    b=db.get(MetaBundle,bundle_id);campaign=db.get(Campaign,b.campaign_id)
    campaign.external_id=b.external_campaign_id;campaign.status='en_meta_pausada'
    db.add(Audit(action='meta_bundle_paused',entity='meta_bundle',ref_id=b.id,detail='IDs verificados. Ningún conjunto ni anuncio activado.'));db.commit()
   return {'bundle_id':bundle_id,'external_campaign_id':cid,'adset_id':adset_id,'ad_id':ad_id,'status':'created_paused','spend_enabled':False}
 except Exception as exc:
  with SessionLocal() as db:
   b=db.get(MetaBundle,bundle_id)
   b.status='needs_reconciliation';b.error=f'{type(exc).__name__}: {str(exc)[:350]}'
   db.commit()
  raise
