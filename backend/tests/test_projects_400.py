"""Project-manager acceptance tests; no external WhatsApp/Google/LLM side effects."""
import os
os.environ.setdefault('APP_API_KEY','TEST_TEST_GROWTHOS_123456789012345')
os.environ.setdefault('DATABASE_URL','sqlite:////tmp/coriva_growthos_test_2026_v1.db')
os.environ.setdefault('AI_PROVIDER','rules')
from fastapi.testclient import TestClient
from sqlalchemy import select
import pytest
from app.main import app
from app.db import Base,engine,SessionLocal
from app.v3_models import V3Product
from app.models import Lead
from app.autopilot_models import Knowledge
from app.project_models import GrowthProject,GrowthProjectLink
from app.whatsapp_web_models import WebChat,WebPreference
from app.wa_sales_engine import safe_context
from app.projects_api import bootstrap_projects

HEADERS={'X-API-Key':os.environ['APP_API_KEY']}

@pytest.fixture(autouse=True)
def db_reset():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield

def project(c,company='CORIVA PERÚ S.A.C.',name='Anthony Claude MicroLab',product='MicroLab Pro'):
    r=c.post('/api/projects',headers=HEADERS,json={'company_name':company,'name':name,'product_name':product,
      'description':'Materiales educativos de IA y activos digitales','price_pen':'214','includes_igv':True})
    assert r.status_code==201,r.text
    return r.json()

def test_requires_admin_key_and_preserves_legacy_tradeos():
    with TestClient(app) as c:
        assert c.get('/api/projects').status_code==401
        products=c.get('/api/v3/products',headers=HEADERS).json()
        trade=next(x for x in products if x['name']=='CORIVA TradeOS')
        projects=c.get('/api/projects',headers=HEADERS).json()
        assert any(x['product_id']==trade['id'] and x['origin']=='legacy' for x in projects)
        before=[(p['id'],p['name']) for p in projects]
        with SessionLocal() as db:bootstrap_projects(db)
        after=[(p['id'],p['name']) for p in c.get('/api/projects',headers=HEADERS).json()]
        assert before==after

def test_atomic_simple_setup_and_duplicate_block():
    with TestClient(app) as c:
        p=project(c)
        assert p['name']=='Anthony Claude MicroLab' and p['status']=='draft'
        assert p['workspace']['name']=='CORIVA PERÚ S.A.C.'
        assert p['product']['name']=='MicroLab Pro'
        assert p['product']['tiers'][0]['price_pen_igv_included']=='214'
        assert p['knowledge_mode']=='scoped'
        assert c.post('/api/projects',headers=HEADERS,json={'company_name':'CORIVA',
          'name':'anthony claude microlab','product_name':'Otro producto'}).status_code==409
        assert len(c.get('/api/projects',headers=HEADERS).json())==2
        assert c.patch('/api/projects/'+p['id'],headers=HEADERS,json={'name':'Anthony Claude MicroLab 2027'}).json()['name'].endswith('2027')
        assert c.patch('/api/projects/'+p['id'],headers=HEADERS,json={'status':'secret'}).status_code==422
        assert c.put('/api/projects/'+p['id']+'/status',headers=HEADERS,json={'status':'active'}).status_code==200
        assert c.put('/api/projects/'+p['id']+'/status',headers=HEADERS,json={'status':'archived'}).status_code==200
        assert c.put('/api/projects/'+p['id']+'/status',headers=HEADERS,json={'status':'active'}).status_code==409

def test_unverified_unbound_knowledge_never_leaks_between_projects():
    with TestClient(app) as c:
        a=project(c)
        b=project(c,name='Analítica Pro',product='Analítica Pro')
        x=c.post('/api/projects/'+a['id']+'/knowledge',headers=HEADERS,json={
            'title':'MicroLab Pro - catálogo autorizado','body':'MicroLab Pro tiene biblioteca educativa de 90 días y acceso manual.'})
        assert x.status_code==201
        kid=x.json()['id']
        with SessionLocal() as db:
            prod_a=db.get(V3Product,a['product_id'])
            prod_b=db.get(V3Product,b['product_id'])
            assert safe_context(db,None,prod_a,'biblioteca')==[]  # not approved
            assert safe_context(db,None,prod_b,'MicroLab Pro biblioteca')==[]
        assert c.put('/api/projects/'+a['id']+'/knowledge/'+kid+'/approve',headers=HEADERS).status_code==200
        with SessionLocal() as db:
            prod_a=db.get(V3Product,a['product_id'])
            prod_b=db.get(V3Product,b['product_id'])
            assert safe_context(db,None,prod_a,'biblioteca')
            assert safe_context(db,None,prod_b,'MicroLab Pro biblioteca')==[]
        assert c.post('/api/projects/'+b['id']+'/knowledge/attach',headers=HEADERS,json={'knowledge_id':kid}).status_code==409
        assert c.put('/api/projects/'+b['id']+'/knowledge/'+kid+'/approve',headers=HEADERS).status_code==404

def test_crm_and_chats_isolated_by_product_or_explicit_link():
    with TestClient(app) as c:
        a=project(c)
        b=project(c,name='Servicios Pro',product='Servicios Pro')
        with SessionLocal() as db:
            lead_a=Lead(name='Ana Test',phone='999999991',source='manual')
            lead_b=Lead(name='Bea Test',phone='999999992',source='manual')
            db.add_all([lead_a,lead_b]);db.flush()
            chat=WebChat(chat_id='chat-test-123',lead_id=lead_a.id,product_id=a['product_id'],phone='999999991')
            db.add(chat);db.commit()
            aid=lead_a.id;bid=lead_b.id;cid=chat.id
        assert len(c.get('/api/projects/'+a['id']+'/leads',headers=HEADERS).json())==1
        assert c.get('/api/projects/'+b['id']+'/leads',headers=HEADERS).json()==[]
        assert len(c.get('/api/wa-web/chats?project_id='+a['id'],headers=HEADERS).json())==1
        assert c.get('/api/wa-web/chats?project_id='+b['id'],headers=HEADERS).json()==[]
        assert c.post('/api/projects/'+b['id']+'/leads/attach',headers=HEADERS,json={'lead_id':bid}).status_code==200
        assert c.post('/api/projects/'+a['id']+'/leads/attach',headers=HEADERS,json={'lead_id':bid}).status_code==409
        assert c.post('/api/projects/'+b['id']+'/chats/attach',headers=HEADERS,json={'chat_id':cid}).status_code==409
        assert len(c.get('/api/projects/'+b['id']+'/leads',headers=HEADERS).json())==1
        assert c.get('/api/projects/'+a['id']+'/summary',headers=HEADERS).json()['chats']==1

def test_whatsapp_selection_pauses_and_preserves_old_chat():
    with TestClient(app) as c:
        p=project(c)
        with SessionLocal() as db:
            old=db.scalar(select(GrowthProject).where(GrowthProject.origin=='legacy'))
            db.add(WebChat(chat_id='legacy-chat',product_id=old.product_id,phone='988888888'))
            db.add(WebPreference(key='inbox',value='{"auto_reply":true,"product_id":"legacy-product","calendar_auto_booking":true,"daily_limit":10}'))
            db.commit()
        assert c.put('/api/projects/'+p['id']+'/whatsapp/select',headers=HEADERS,json={'confirm':False}).status_code==422
        r=c.put('/api/projects/'+p['id']+'/whatsapp/select',headers=HEADERS,json={'confirm':True})
        assert r.status_code==200 and r.json()['auto_reply'] is False
        with SessionLocal() as db:
            pref=db.get(WebPreference,'inbox')
            from json import loads
            cfg=loads(pref.value)
            assert cfg['auto_reply'] is False and cfg['calendar_auto_booking'] is False
            assert cfg['daily_limit']==10 and cfg['product_id']==p['product_id']
            assert db.scalar(select(WebChat).where(WebChat.chat_id=='legacy-chat')).product_id!=p['product_id']

def test_live_new_chat_does_not_reuse_lead_from_other_project():
    """Chat IDs and phone numbers can be reused across brands without leaking CRM fields."""
    import app.whatsapp_web_api as wa
    with TestClient(app) as c:
        p=project(c)
        with SessionLocal() as db:
            existing=Lead(name='TradeOS Persona',phone='911222333',email='tradeos@example.test',source='manual')
            db.add(existing);db.flush()
            db.add(WebPreference(key='inbox',value=__import__('json').dumps({'auto_reply':False,'product_id':p['product_id']})))
            db.commit();prior=existing.id
        # Auth with bridge secret is tested in its own suite. Here use a direct endpoint with a temporary valid secret.
        from app.config import settings
        s=settings();prev_secret=s.wa_web_bridge_secret;prev_enabled=s.wa_web_enabled
        s.wa_web_bridge_secret='R'*36;s.wa_web_enabled=True
        try:
            resp=c.post('/api/wa-web/inbound',headers={'X-Bridge-Key':'R'*36},json={
              'event_id':'evt-new-microlab-1','chat_id':'new-chat-123','phone':'911222333','name':'MicroLab Comprador',
              'body':'Hola, quiero saber el precio','kind':'text'})
            assert resp.status_code==200,resp.text
            with SessionLocal() as db:
                wa_chat=db.scalar(select(WebChat).where(WebChat.chat_id=='new-chat-123'))
                assert wa_chat.product_id==p['product_id']
                assert wa_chat.lead_id!=prior
                assert db.get(Lead,prior).email=='tradeos@example.test'
                assert db.scalar(select(GrowthProjectLink).where(
                    GrowthProjectLink.resource_type=='lead',GrowthProjectLink.resource_id==wa_chat.lead_id)).project_id==p['id']
        finally:s.wa_web_bridge_secret=prev_secret;s.wa_web_enabled=prev_enabled

def test_internal_pilot_not_falsely_reported_as_external_saas_ready():
    with TestClient(app) as c:
        p=project(c)
        r=c.get('/api/projects/'+p['id']+'/readiness',headers=HEADERS)
        assert r.status_code==200
        assert r.json()['production_external_ready'] is False
        assert any('conocimiento' in t.lower() for t in r.json()['blocking'])

def test_project_lead_crud_export_scoped_and_audited():
    with TestClient(app) as c:
        a=project(c)
        b=project(c,name='Academia Otra',product='Academia Otra Pro')
        created=c.post('/api/projects/'+a['id']+'/leads',headers=HEADERS,json={
            'name':'Cliente Interno','email':'test@example.test','source':'manual','status':'nuevo',
            'need':'Consulta de MicroLab Pro','consent_marketing':False})
        assert created.status_code==201,created.text
        lid=created.json()['id']
        assert c.get('/api/projects/'+a['id']+'/leads',headers=HEADERS).json()[0]['id']==lid
        assert c.get('/api/projects/'+b['id']+'/leads',headers=HEADERS).json()==[]
        assert c.put('/api/projects/'+b['id']+'/leads/'+lid,headers=HEADERS,json={'name':'Intento cross project'}).status_code==404
        assert c.put('/api/projects/'+a['id']+'/leads/'+lid,headers=HEADERS,json={'status':'calificado'}).json()['status']=='calificado'
        exa=c.get('/api/projects/'+a['id']+'/leads/export.csv',headers=HEADERS)
        exb=c.get('/api/projects/'+b['id']+'/leads/export.csv',headers=HEADERS)
        assert 'Cliente Interno' in exa.text
        assert 'Cliente Interno' not in exb.text
        assert c.post('/api/projects/'+b['id']+'/leads',headers=HEADERS,json={'status':'illegal'}).status_code==422


def test_existing_unassigned_chat_is_not_silently_reassigned_to_a_new_brand():
    from app.config import settings
    with TestClient(app) as c:
        p=project(c)
        with SessionLocal() as db:
            db.add(WebChat(chat_id='existing-unassigned',product_id='',mode='bot',phone='900111222'))
            db.add(WebPreference(key='inbox',value=__import__('json').dumps({'auto_reply':False,'product_id':p['product_id']})))
            db.commit()
        config=settings();old_enabled=config.wa_web_enabled;old_secret=config.wa_web_bridge_secret
        config.wa_web_enabled=True;config.wa_web_bridge_secret='R'*36
        try:
            r=c.post('/api/wa-web/inbound',headers={'X-Bridge-Key':'R'*36},json={
              'event_id':'event-existing-unassigned-01','chat_id':'existing-unassigned','phone':'900111222',
              'name':'Cliente Antiguo','body':'Quiero información','kind':'text'})
            assert r.status_code==200,r.text
            with SessionLocal() as db:
                chat=db.scalar(select(WebChat).where(WebChat.chat_id=='existing-unassigned'))
                assert chat.product_id=='' and chat.mode=='human'
        finally:config.wa_web_enabled=old_enabled;config.wa_web_bridge_secret=old_secret



def test_rc2_blocks_implicit_cross_project_lead_and_chat_reassignment():
    with TestClient(app) as c:
        a=project(c);b=project(c,name='Otro proyecto',product='Otro producto')
        with SessionLocal() as db:
            lead=Lead(name='Cliente de A',phone='900000001');db.add(lead);db.flush()
            chat=WebChat(chat_id='scope-a-rc2',lead_id=lead.id,product_id=a['product_id'])
            db.add(chat);db.commit();lid=lead.id;cid=chat.id
        assert c.post('/api/projects/'+b['id']+'/leads/attach',headers=HEADERS,json={'lead_id':lid}).status_code==409
        assert c.put('/api/wa-web/chats/'+cid,headers=HEADERS,json={'mode':'bot','product_id':b['product_id']}).status_code==409
        assert c.get('/api/projects/'+b['id']+'/leads',headers=HEADERS).json()==[]
        assert c.get('/api/projects/'+a['id']+'/leads',headers=HEADERS).json()[0]['id']==lid


def test_rc2_paused_and_draft_projects_cannot_auto_reply():
    from app.whatsapp_web_api import permitted
    from app.models import utcnow
    with TestClient(app) as c:
        a=project(c)
        with SessionLocal() as db:
            chat=WebChat(chat_id='scope-paused-rc2',product_id=a['product_id'],mode='bot')
            db.add(chat);db.flush()
            assert permitted(chat,{'auto_reply':True},db,utcnow())==(False,'project_not_active')
            db.get(GrowthProject,a['id']).status='paused';db.flush()
            assert permitted(chat,{'auto_reply':True},db,utcnow())==(False,'project_not_active')


def test_rc2_version_and_patch_preflight():
    with TestClient(app) as c:
        assert c.get('/api/health').json()['project_manager_version']=='4.0.0-rc2'
        assert c.get('/api/projects/meta/version',headers=HEADERS).json()['version']=='4.0.0-rc2'
        r=c.options('/api/projects/any',headers={'Origin':'http://localhost:3078','Access-Control-Request-Method':'PATCH','Access-Control-Request-Headers':'X-API-Key,Content-Type'})
        assert r.status_code==200


def test_rc2_legacy_inbound_does_not_reuse_scoped_lead():
    from app.config import settings
    with TestClient(app) as c:
        a=project(c)
        with SessionLocal() as db:
            old=db.scalar(select(GrowthProject).where(GrowthProject.origin=='legacy'))
            lead=Lead(name='Scoped Customer',phone='900123456');db.add(lead);db.flush()
            db.add(GrowthProjectLink(project_id=a['id'],resource_type='lead',resource_id=lead.id))
            db.add(WebPreference(key='inbox',value=__import__('json').dumps({'auto_reply':False,'product_id':old.product_id})))
            db.commit();prior=lead.id
        s=settings();old_enabled=s.wa_web_enabled;old_secret=s.wa_web_bridge_secret
        s.wa_web_enabled=True;s.wa_web_bridge_secret='R'*36
        try:
            r=c.post('/api/wa-web/inbound',headers={'X-Bridge-Key':'R'*36},json={'event_id':'event-legacy-rc2-001','chat_id':'legacy-rc2-chat','phone':'900123456','name':'Legacy Customer','body':'Hola','kind':'text'})
            assert r.status_code==200,r.text
            with SessionLocal() as db:
                chat=db.scalar(select(WebChat).where(WebChat.chat_id=='legacy-rc2-chat'))
                assert chat.lead_id!=prior
        finally:s.wa_web_enabled=old_enabled;s.wa_web_bridge_secret=old_secret
