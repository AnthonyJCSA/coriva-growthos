"""Recurring strategies and human-supervised commercial controls. Isolated SQLite only."""
from datetime import datetime,timedelta
from decimal import Decimal
import json
from fastapi.testclient import TestClient
from sqlalchemy import select,func
from test_agent41_e2e import sandbox,setup,KEY
from test_ops51 import create as manual,drain,DRAFT
from app.main import app
from app.db import SessionLocal
from app.models import utcnow
from app.project_models import GrowthProject
from app.payments41 import PaymentOrder
from app.ops51 import OpsRun,OpsTask,OpsArtifact,claim
from app.autonomous52 import Cycle,Occurrence,Learning,Goal, next_slot,tick

SPEC={'name':'Revisión diaria','objective':'Revisar resultados comerciales registrados','profile':'review','roles':['revenue_analyst'],'provider':'rules','enabled':True,'hour':8,'minute':0}
def path(pid):return '/api/autonomous52/projects/'+pid

def make(c,pid,**kw):
    r=c.post(path(pid)+'/cycles',headers=KEY,json=SPEC|kw);assert r.status_code==201,r.text;return r.json()
def force(cid,when=None):
    with SessionLocal() as db:
        x=db.get(Cycle,cid);x.next_at=when or utcnow()-timedelta(seconds=2);db.commit()

def test_lima_slots():
    now=datetime(2026,12,6,12,0)
    assert next_slot({'hour':8,'minute':0,'cadence':'daily'},now)==datetime(2026,12,6,13)
    assert next_slot({'hour':8,'minute':0,'cadence':'daily'},datetime(2026,12,6,13))==datetime(2026,12,7,13)
    assert next_slot({'hour':8,'minute':0,'cadence':'weekly','weekday':0},now)==datetime(2026,12,7,13)

def test_recurrent_idempotency_and_overlap():
    with TestClient(app) as c:
        _,p=setup(c);pid=p['id'];a=make(c,pid);b=make(c,pid,name='Segundo ciclo');now=utcnow();force(a['id'],now-timedelta(days=5));force(b['id'],now-timedelta(days=4));assert tick(now)==2;assert tick(now)==0
        aa=c.get(path(pid)+'/cycles',headers=KEY).json();assert {x['last_status'] for x in aa}=={'queued','skipped_busy'}
        with SessionLocal() as db:assert db.scalar(select(func.count()).select_from(OpsRun))==1;assert db.scalar(select(func.count()).select_from(Occurrence))==2
        drain();force(a['id']);assert tick()==1;drain()
        assert len(c.get(path(pid)+'/cycles/'+a['id']+'/history',headers=KEY).json())==2

def test_scope_pause_and_cloud_permission():
    with TestClient(app) as c:
        trade,p=setup(c);pid=p['id'];other=trade['id'];a=make(c,pid);assert c.get(path(pid)+'/cycles').status_code==401
        assert c.put(path(other)+'/cycles/'+a['id']+'/enabled',headers=KEY,json={'enabled':False}).status_code==404
        assert c.post(path(pid)+'/cycles',headers=KEY,json=SPEC|{'provider':'openai'}).status_code==422
        assert c.post(path(pid)+'/cycles',headers=KEY,json=SPEC|{'roles':['copywriter']}).status_code==422
        assert c.post('/api/autonomous52/plan',headers=KEY,json=SPEC).json()['steps'][1]['role']=='revenue_analyst'
        force(a['id']);assert c.put('/api/v3/safety/emergency-stop',headers=KEY,json={'enabled':True}).status_code==200
        assert tick()==0;assert claim() is None
        assert c.put('/api/v3/safety/emergency-stop',headers=KEY,json={'enabled':False}).status_code==200
        assert tick()==1;drain();assert c.put(path(pid)+'/cycles/'+a['id']+'/enabled',headers=KEY,json={'enabled':False}).json()['enabled'] is False
        force(a['id']);assert tick()==0

def test_goals_only_approved_in_lima_period_and_alerts():
    with TestClient(app) as c:
        trade,p=setup(c);pid=p['id'];start='2026-12-04';end='2026-12-04'
        with SessionLocal() as db:
            for project,amount,state,when in [(p,'214','approved',datetime(2026,12,4,5)),(p,'214','approved',datetime(2026,12,5,5)),(p,'214','pending_verification',None),(trade,'1547','approved',datetime(2026,12,4,6))]:
                db.add(PaymentOrder(project_id=project['id'],product_id=project['product_id'],chat_id='test',amount=amount,status=state,decided_at=when));
            db.commit()
        g=c.post(path(pid)+'/goals',headers=KEY,json={'name':'Meta diciembre','start_day':start,'end_day':end,'target_orders':2,'target_revenue':'428'});assert g.status_code==201,g.text;v=g.json();assert v['actual_orders']==1 and Decimal(v['actual_revenue'])==214 and Decimal(v['revenue_gap'])==214
        a=c.get(path(pid)+'/alerts',headers=KEY).json();assert sum(x['kind']=='payment_review' for x in a)==1;assert sum(x['kind']=='delivery_pending' for x in a)==2
        k=next(x['key'] for x in a if x['kind']=='payment_review');assert c.post(path(trade['id'])+'/alerts/ack',headers=KEY,json={'alert_key':k}).status_code==404
        assert c.post(path(pid)+'/alerts/ack',headers=KEY,json={'alert_key':k}).json()['resolved'] is False
        assert next(x for x in c.get(path(pid)+'/alerts',headers=KEY).json() if x['key']==k)['acknowledged']

def test_supervised_memory_only_approved_project(monkeypatch):
    async def llm(*args,**kw):return json.dumps(DRAFT)
    monkeypatch.setattr('app.model_hub.chat',llm)
    with TestClient(app) as c:
        trade,p=setup(c);pid=p['id'];manual(c,pid,['revenue_analyst']);drain();a=c.get(f'/api/ops51/projects/{pid}/artifacts',headers=KEY).json()[0];aid=a['id'];payload={'artifact_id':aid,'lesson':'Priorizar pruebas de hipótesis supervisadas.'}
        assert c.post(path(pid)+'/learning',headers=KEY,json=payload).status_code==409
        assert c.post(f'/api/ops51/projects/{pid}/artifacts/{aid}/review',headers=KEY,json={'decision':'approved','note':'QA revisado'}).status_code==200
        assert c.post(path(trade['id'])+'/learning',headers=KEY,json=payload).status_code==404
        res=c.post(path(pid)+'/learning',headers=KEY,json=payload);assert res.status_code==201,res.text;lid=res.json()['id'];assert c.post(path(pid)+'/learning',headers=KEY,json=payload).status_code==409
        r=manual(c,pid,['marketing_director'],request_key='qa-new-lesson');d=c.get(f'/api/ops51/projects/{pid}/runs/{r["id"]}',headers=KEY).json();assert d['context']['strategy_learning'][0]['lesson']==payload['lesson']
        assert c.put(path(pid)+'/learning/'+lid+'/enabled',headers=KEY,json={'enabled':False}).status_code==200
        r=manual(c,pid,['marketing_director'],request_key='qa-lesson-disabled');d=c.get(f'/api/ops51/projects/{pid}/runs/{r["id"]}',headers=KEY).json();assert d['context']['strategy_learning']==[]

def test_inactive_cycle_and_agent_error_alert(monkeypatch):
    import httpx
    async def fail(*args,**kw):raise httpx.HTTPStatusError('secret',request=httpx.Request('POST','https://example.invalid'),response=httpx.Response(401))
    monkeypatch.setattr('app.model_hub.chat',fail)
    with TestClient(app) as c:
        _,p=setup(c);pid=p['id'];a=make(c,pid);force(a['id']);
        with SessionLocal() as db:db.get(GrowthProject,pid).status='paused';db.commit()
        assert tick()==1;assert c.get(path(pid)+'/cycles',headers=KEY).json()[0]['last_status']=='skipped_inactive'
        with SessionLocal() as db:db.get(GrowthProject,pid).status='active';db.commit()
        manual(c,pid,['marketing_director']);drain();a=c.get(path(pid)+'/alerts',headers=KEY).json();assert any(x['kind']=='agent_error' and 'provider_auth' in x['description'] for x in a)

def test_action_assignment_from_approved_artifact(monkeypatch):
    async def llm(*args,**kw):return json.dumps(DRAFT)
    monkeypatch.setattr('app.model_hub.chat',llm)
    with TestClient(app) as c:
        trade,p=setup(c);pid=p['id'];manual(c,pid,['marketing_director']);drain()
        a=next(x for x in c.get(f'/api/ops51/projects/{pid}/artifacts',headers=KEY).json() if x['role']=='marketing_director');aid=a['id'];data={'artifact_id':aid,'action_index':0,'owner':'Operador QA','due_day':'2020-01-01'}
        assert c.post(path(pid)+'/actions',headers=KEY,json=data).status_code==409
        assert c.post(f'/api/ops51/projects/{pid}/artifacts/{aid}/review',headers=KEY,json={'decision':'approved','note':'QA revisado'}).status_code==200
        assert c.post(path(trade['id'])+'/actions',headers=KEY,json=data).status_code==404
        x=c.post(path(pid)+'/actions',headers=KEY,json=data);assert x.status_code==201,x.text;x=x.json();assert x['description']==DRAFT['actions'][0]
        assert c.post(path(pid)+'/actions',headers=KEY,json=data).json()['id']==x['id']
        assert any(a['kind']=='action_overdue' for a in c.get(path(pid)+'/alerts',headers=KEY).json())
        assert c.post(path(pid)+'/actions/'+x['id']+'/complete',headers=KEY,json={'status':'done','note':'Revisado por QA'}).json()['status']=='done'
        assert not any(a['kind']=='action_overdue' for a in c.get(path(pid)+'/alerts',headers=KEY).json())

def test_daily_limit():
    with TestClient(app) as c:
        _,p=setup(c);pid=p['id'];now=utcnow()
        for i in range(4):
            x=make(c,pid,name='Ciclo '+str(i));force(x['id'],now-timedelta(minutes=1));assert tick(now)==1;drain()
        rows=c.get(path(pid)+'/cycles',headers=KEY).json();assert sum(x['last_status']=='queued' for x in rows)==3;assert sum(x['last_status']=='skipped_daily_limit' for x in rows)==1
