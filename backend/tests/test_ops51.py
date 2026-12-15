"""Agent Operations E2E: isolated database, no real API calls or marketing sends."""
import asyncio,json
from datetime import timedelta
import httpx
import pytest
from sqlalchemy import select,func
from fastapi.testclient import TestClient
from test_agent41_e2e import sandbox,setup,KEY
from app.main import app
from app.db import SessionLocal
from app.config import settings
from app.models import utcnow
from app.ops51 import OpsRun,OpsTask,OpsAttempt,OpsArtifact,process_one,claim,finish,plan,ROLES,MAX_ATTEMPTS,LEASE_SECONDS,TaskError

DRAFT={'title':'Informe QA','summary':'Resumen QA','draft':'Texto completo de prueba '+('detalle '*200),'actions':['Revisar borrador'],'risks':['Hipótesis por validar']}

def create(c,pid,roles=None,**kw):
    data={'objective':'Diseñar estrategia comercial y medir resultados','request_key':'qa-request-0001','provider':'ollama','model':'qwen2.5:3b','roles':roles or []}|kw
    r=c.post('/api/ops51/projects/'+pid+'/runs',headers=KEY,json=data);assert r.status_code==201,r.text
    return r.json()

def detail(c,pid,rid):
    r=c.get(f'/api/ops51/projects/{pid}/runs/{rid}',headers=KEY);assert r.status_code==200,r.text;return r.json()

def drain():
    async def go():
        for _ in range(60):
            if not await process_one():return
        raise AssertionError('unbounded processing')
    asyncio.run(go())

def by(r):return {t['role']:t for t in r['tasks']}
def due():
    with SessionLocal() as db:
        for t in db.scalars(select(OpsTask).where(OpsTask.status=='retry_wait')):t.next_at=utcnow()-timedelta(seconds=1)
        db.commit()

@pytest.mark.parametrize('profile',['launch','content','review','sales','auto'])
def test_plan_order(profile):
    p,steps=plan('Estrategia comercial',profile);seen=set()
    for x in steps:assert set(x['dependencies'])<=seen;seen.add(x['role'])
    assert 'autopilot_orchestrator' in seen
    if profile=='launch':assert seen==set(ROLES)

def test_all_17_roles_outputs_and_scope(monkeypatch):
    calls=[]
    async def llm(msgs,provider,model,**kw):
        payload=json.loads(msgs[1]['content']);calls.append(payload['role']);assert 'TRADE_PRIVATE_MARKER' not in json.dumps(msgs);assert 'MicroLab Pro' in json.dumps(msgs);assert provider=='ollama';return json.dumps(DRAFT)
    monkeypatch.setattr('app.model_hub.chat',llm)
    with TestClient(app) as c:
        trade,micro=setup(c);pid=micro['id'];tid=trade['id']
        doc=c.post(f'/api/projects/{tid}/knowledge',headers=KEY,json={'title':'Trade secret','body':'TRADE_PRIVATE_MARKER'}).json();c.put(f'/api/projects/{tid}/knowledge/{doc["id"]}/approve',headers=KEY)
        catalog=c.get('/api/ops51/catalog',headers=KEY).json();assert len(catalog)==17
        assert c.get('/api/ops51/catalog').status_code==401
        r=create(c,pid,profile='launch');rid=r['id'];assert create(c,pid,profile='launch')['id']==rid
        assert c.get(f'/api/ops51/projects/{tid}/runs/{rid}',headers=KEY).status_code==404
        drain();r=detail(c,pid,rid);assert r['status']=='succeeded' and r['counts']['succeeded']==17;assert len(calls)==15
        assert set(calls)==set(ROLES)-{'autopilot_orchestrator','revenue_analyst'}
        for t in r['tasks']:assert len(t['attempt_history'])==1 and len(t['artifacts'])==1 and t['attempt_history'][0]['duration_ms'] is not None
        rows=c.get(f'/api/ops51/projects/{pid}/artifacts',headers=KEY).json();assert len(rows)==17
        a=next(x for x in rows if x['role']=='copywriter');assert a['result']['draft']==DRAFT['draft'];aid=a['id']
        assert c.get(f'/api/ops51/projects/{tid}/artifacts/{aid}/export',headers=KEY).status_code==404
        assert c.get(f'/api/ops51/projects/{pid}/artifacts/{aid}/export',headers=KEY).json()['result']['draft']==DRAFT['draft']
        url=f'/api/ops51/projects/{pid}/artifacts/{aid}/review';assert c.post(url,headers=KEY,json={'decision':'approved','note':'QA revisado'}).json()=={'status':'approved','published':False};assert c.post(url,headers=KEY,json={'decision':'rejected','note':'No repetir'}).status_code==409
        assert not c.get(f'/api/ops51/projects/{tid}/artifacts',headers=KEY).json()

def test_dependency_failure_independent_and_retry(monkeypatch):
    calls=[];fail=True
    async def llm(msgs,*a,**kw):
        role=json.loads(msgs[1]['content'])['role'];calls.append(role)
        if role=='market_researcher' and fail:raise httpx.HTTPStatusError('secret',request=httpx.Request('POST','https://example.invalid'),response=httpx.Response(401))
        return json.dumps(DRAFT)
    monkeypatch.setattr('app.model_hub.chat',llm)
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];rid=create(c,pid,['audience_analyst','revenue_analyst'])['id'];drain();r=detail(c,pid,rid);t=by(r)
        assert r['status']=='partial' and t['market_researcher']['status']=='needs_config' and t['market_researcher']['error_code']=='provider_auth';assert t['audience_analyst']['status']=='blocked';assert t['revenue_analyst']['status']=='succeeded'
        assert 'secret' not in json.dumps(t['market_researcher']);old=t['revenue_analyst']['artifacts'][0]['id'];fail=False
        path=f'/api/ops51/projects/{pid}/runs/{rid}/tasks/{t["market_researcher"]["id"]}/retry';assert c.post(path,headers=KEY,json={'provider':'openai','model':'gpt-4.1-mini'}).status_code==200
        drain();r=detail(c,pid,rid);t=by(r);assert r['status']=='succeeded';assert t['revenue_analyst']['artifacts'][0]['id']==old;assert len(t['market_researcher']['attempt_history'])==2;assert t['market_researcher']['attempt_history'][1]['provider']=='openai';assert calls.count('audience_analyst')==1

def test_retry_invalid_json_and_bounded_timeout(monkeypatch):
    calls=[]
    async def llm(msgs,*a,**kw):
        role=json.loads(msgs[1]['content'])['role'];calls.append(role)
        if role=='marketing_director':return 'not-json' if calls.count(role)==1 else json.dumps(DRAFT)
        raise httpx.ReadTimeout('private data')
    monkeypatch.setattr('app.model_hub.chat',llm)
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];rid=create(c,pid,['marketing_director','market_researcher'])['id'];drain();r=detail(c,pid,rid);assert by(r)['marketing_director']['error_code']=='invalid_output';assert by(r)['market_researcher']['status']=='retry_wait'
        for _ in range(3):due();drain()
        r=detail(c,pid,rid);t=by(r);assert t['marketing_director']['status']=='succeeded' and t['marketing_director']['attempts']==2;assert t['market_researcher']['status']=='failed' and t['market_researcher']['attempts']==MAX_ATTEMPTS;assert t['market_researcher']['error_code']=='timeout';assert 'private data' not in json.dumps(t['market_researcher'])

def test_missing_search_config_no_model_call(monkeypatch):
    monkeypatch.setattr(settings(),'brave_search_api_key','')
    async def fail(*args,**kw):raise AssertionError('search config missing; no model call')
    monkeypatch.setattr('app.model_hub.chat',fail)
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];rid=create(c,pid,['market_researcher','revenue_analyst'],external_research=True)['id'];drain();t=by(detail(c,pid,rid));assert t['market_researcher']['error_code']=='search_not_configured';assert t['revenue_analyst']['status']=='succeeded'

def test_expired_lease_and_late_completion(monkeypatch):
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];rid=create(c,pid,['revenue_analyst'])['id'];old=claim();assert old['data']['role']=='autopilot_orchestrator'
        fresh=claim(utcnow()+timedelta(seconds=LEASE_SECONDS+1));assert fresh['task_id']==old['task_id'] and fresh['number']==2
        assert not finish(old,DRAFT,[]);assert finish(fresh,DRAFT,[]);drain();r=detail(c,pid,rid);t=by(r)['autopilot_orchestrator'];assert r['status']=='succeeded' and len(t['artifacts'])==1 and t['attempt_history'][0]['error_code']=='worker_lease_expired'

def test_cancel_fences_inflight(monkeypatch):
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id'];rid=create(c,pid,['marketing_director'])['id'];job=claim();assert c.post(f'/api/ops51/projects/{pid}/runs/{rid}/cancel',headers=KEY).json()['status']=='cancelled';assert not finish(job,DRAFT,[]);assert claim() is None;assert not c.get(f'/api/ops51/projects/{pid}/artifacts',headers=KEY).json()

def test_legacy_and_snapshot_not_assigned(monkeypatch):
    from app.autopilot_models import AgentRun,AgentStep
    with TestClient(app) as c:
        _,micro=setup(c);pid=micro['id']
        with SessionLocal() as db:
            r=AgentRun(objective='old objective',status='failed',error='test legacy');db.add(r);db.flush();db.add(AgentStep(run_id=r.id,step_key='research',phase=1,label='Investigación',status='failed',error='no search'));db.commit()
        legacy=c.get('/api/ops51/legacy',headers=KEY).json();assert legacy['scope']=='global_legacy_unassigned' and legacy['runs'][0]['steps'][0]['error']=='no search';assert c.get(f'/api/ops51/projects/{pid}/runs',headers=KEY).json()==[]
