"""Opt-in recurring strategy runs and deterministic commercial supervision.
No tools that send, publish, spend, approve payments or deliver products.
All times stored as naive UTC, schedules explicitly in America/Lima.
"""
from __future__ import annotations
import asyncio, hashlib, logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import String, Text, Integer, Boolean, DateTime, ForeignKey, UniqueConstraint, select, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.exc import IntegrityError
from .db import Base, SessionLocal, session
from .models import uid, utcnow, Audit
from .project_models import GrowthProject
from .v3_models import V3Product
from .payments41 import PaymentOrder
from .commerce50 import Fulfillment, ReceiptFacts, CommercialEvent, SchemaRelease
from .ops51 import OpsRun, OpsTask, OpsArtifact, RunInput, enqueue_run, plan, jd, jl, safe, view, project
from .v3_api import auth, paused

VERSION='5.2.0-rc1'
LIMA=ZoneInfo('America/Lima')
class Cycle(Base):
    __tablename__='growth_cycles52'
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    project_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_projects.id'),index=True)
    name:Mapped[str]=mapped_column(String(120))
    spec_json:Mapped[str]=mapped_column(Text)
    enabled:Mapped[bool]=mapped_column(Boolean,default=False,index=True)
    next_at:Mapped[object]=mapped_column(DateTime,index=True)
    last_at:Mapped[object|None]=mapped_column(DateTime,nullable=True)
    last_status:Mapped[str]=mapped_column(String(40),default='never')
    last_run_id:Mapped[str]=mapped_column(String(32),default='')
    created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
class Occurrence(Base):
    __tablename__='growth_cycle_occurrences52'
    __table_args__=(UniqueConstraint('cycle_id','scheduled_at',name='uq_cycle52_slot'),)
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    cycle_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_cycles52.id'),index=True)
    scheduled_at:Mapped[object]=mapped_column(DateTime)
    processed_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
    status:Mapped[str]=mapped_column(String(40))
    run_id:Mapped[str]=mapped_column(String(32),default='')
    detail:Mapped[str]=mapped_column(String(240),default='')
class Goal(Base):
    __tablename__='growth_goals52'
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    project_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_projects.id'),index=True)
    name:Mapped[str]=mapped_column(String(120))
    start_day:Mapped[str]=mapped_column(String(10))
    end_day:Mapped[str]=mapped_column(String(10))
    target_orders:Mapped[int]=mapped_column(Integer)
    target_revenue:Mapped[str]=mapped_column(String(30))
    currency:Mapped[str]=mapped_column(String(8))
    created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
class Learning(Base):
    __tablename__='growth_learning52'
    __table_args__=(UniqueConstraint('project_id','artifact_id',name='uq_learning52_artifact'),)
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    project_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_projects.id'),index=True)
    artifact_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_ops_artifacts51.id'))
    lesson:Mapped[str]=mapped_column(Text)
    active:Mapped[bool]=mapped_column(Boolean,default=True)
    created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
class ActionItem(Base):
    __tablename__='growth_action_items52'
    __table_args__=(UniqueConstraint('project_id','artifact_id','action_index',name='uq_action52_source'),)
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    project_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_projects.id'),index=True)
    artifact_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_ops_artifacts51.id'))
    action_index:Mapped[int]=mapped_column(Integer)
    description:Mapped[str]=mapped_column(Text)
    owner:Mapped[str]=mapped_column(String(120))
    due_day:Mapped[str]=mapped_column(String(10),default='')
    status:Mapped[str]=mapped_column(String(24),default='open')
    created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)
    completed_at:Mapped[object|None]=mapped_column(DateTime,nullable=True)
    note:Mapped[str]=mapped_column(Text,default='')
class Acknowledgement(Base):
    __tablename__='growth_alert_ack52'
    __table_args__=(UniqueConstraint('project_id','alert_key',name='uq_alert52_ack'),)
    id:Mapped[str]=mapped_column(String(32),primary_key=True,default=uid)
    project_id:Mapped[str]=mapped_column(String(32),ForeignKey('growth_projects.id'),index=True)
    alert_key:Mapped[str]=mapped_column(String(64))
    created_at:Mapped[object]=mapped_column(DateTime,default=utcnow)

class CycleIn(BaseModel):
    name:str=Field(min_length=3,max_length=120)
    objective:str=Field(min_length=10,max_length=2000)
    profile:str=Field('review',pattern='^(auto|launch|review|content|sales)$')
    roles:list[str]=Field(default_factory=list,max_length=17)
    provider:str=Field('ollama',pattern='^(ollama|openai|compatible|rules)$')
    model:str=Field('',max_length=130)
    cadence:str=Field('daily',pattern='^(daily|weekly)$')
    hour:int=Field(8,ge=0,le=23)
    minute:int=Field(0,ge=0,le=59)
    weekday:int=Field(0,ge=0,le=6)
    enabled:bool=False
    allow_cloud:bool=False
    @model_validator(mode='after')
    def check(self):
        if self.provider in {'openai','compatible'} and not self.allow_cloud:raise ValueError('Autoriza explícitamente el consumo externo recurrente')
        _,steps=plan(self.objective,self.profile,self.roles)
        if self.provider=='rules' and any(x['role'] not in {'autopilot_orchestrator','revenue_analyst'} for x in steps):raise ValueError('Selecciona Ollama u otro modelo para roles generativos')
        return self
class Toggle(BaseModel):
    enabled:bool
class GoalIn(BaseModel):
    name:str=Field(min_length=3,max_length=120)
    start_day:date
    end_day:date
    target_orders:int=Field(ge=1,le=1000000)
    target_revenue:Decimal=Field(gt=0,max_digits=15,decimal_places=2)
    @model_validator(mode='after')
    def check(self):
        if self.end_day<self.start_day or (self.end_day-self.start_day).days>366:raise ValueError('Periodo inválido (máximo 367 días)')
        return self
class LessonIn(BaseModel):
    artifact_id:str=Field(min_length=1,max_length=32)
    lesson:str=Field(min_length=10,max_length=2000)
class ActionIn(BaseModel):
    artifact_id:str=Field(min_length=1,max_length=32)
    action_index:int=Field(ge=0,le=29)
    owner:str=Field(min_length=2,max_length=120)
    due_day:date|None=None
class ActionDone(BaseModel):
    status:str=Field(pattern='^(done|cancelled)$')
    note:str=Field(min_length=3,max_length=1000)
class AckIn(BaseModel):
    alert_key:str=Field(pattern=r'^[0-9a-f]{64}$')

def next_slot(spec,now):
    local=now.replace(tzinfo=timezone.utc).astimezone(LIMA)
    d=local.replace(hour=spec['hour'],minute=spec['minute'],second=0,microsecond=0)
    if spec['cadence']=='weekly':
        d+=timedelta(days=(spec['weekday']-d.weekday())%7)
        if d<=local:d+=timedelta(days=7)
    elif d<=local:d+=timedelta(days=1)
    return d.astimezone(timezone.utc).replace(tzinfo=None)

def cycle_view(c):return {**{k:v for k,v in view(c).items() if k!='spec_json'},'spec':{**jl(c.spec_json),'enabled':c.enabled}}
def get_cycle(db,pid,cid,lock=False):
    q=select(Cycle).where(Cycle.id==cid,Cycle.project_id==pid)
    c=db.scalar(q.with_for_update() if lock else q)
    if not c:raise HTTPException(404,'Ciclo inexistente en este proyecto')
    return c

def tick(now=None,limit=10):
    """One transaction per slot: lock, create DAG, record result and advance together.
    No catch-up storm; process one overdue slot and skip overlap. Global stop pauses scheduling.
    """
    now=now or utcnow(); processed=0
    with SessionLocal() as db:
        if paused(db):return 0
        ids=list(db.scalars(select(Cycle.id).where(Cycle.enabled==True,Cycle.next_at<=now).order_by(Cycle.next_at).limit(limit)))
    for cid in ids:
        with SessionLocal() as db:
            if paused(db):break
            c=db.scalar(select(Cycle).where(Cycle.id==cid).with_for_update(skip_locked=True))
            if not c or not c.enabled or c.next_at>now:continue
            spec=jl(c.spec_json);slot=c.next_at;g=db.scalar(select(GrowthProject).where(GrowthProject.id==c.project_id).with_for_update())
            status='queued';detail='';rid=''
            if not g or g.status!='active':status='skipped_inactive';detail='Proyecto no activo'
            elif db.scalar(select(OpsRun.id).where(OpsRun.project_id==c.project_id,OpsRun.status.in_(['queued','running'])).limit(1)):
                status='skipped_busy';detail='Ya existe una ejecución activa del proyecto'
            elif db.scalar(select(func.count()).select_from(Occurrence).join(Cycle,Occurrence.cycle_id==Cycle.id).where(Cycle.project_id==c.project_id,Occurrence.status=='queued',Occurrence.processed_at>=utc_day(now.replace(tzinfo=timezone.utc).astimezone(LIMA).date().isoformat())))>=3:
                status='skipped_daily_limit';detail='Máximo 3 nuevos objetivos automáticos diarios por proyecto'
            else:
                key='cycle_'+hashlib.sha256((cid+slot.isoformat()).encode()).hexdigest()[:48]
                try:
                    with db.begin_nested():
                        r=enqueue_run(db,c.project_id,RunInput(objective=spec['objective'],request_key=key,profile=spec['profile'],roles=spec['roles'],provider=spec['provider'],model=spec['model'],external_research=False));rid=r.id
                except HTTPException as ex:status='needs_config';detail='No se pudo preparar el objetivo: HTTP '+str(ex.status_code)
            db.add(Occurrence(cycle_id=cid,scheduled_at=slot,processed_at=now,status=status,run_id=rid,detail=detail))
            c.next_at=next_slot(spec,now);c.last_at=now;c.last_status=status;c.last_run_id=rid
            db.commit();processed+=1
    return processed

async def worker_loop():
    while True:
        try:await asyncio.to_thread(tick)
        except Exception:logging.exception('GrowthOS 52 scheduler: cycle failed; will retry')
        await asyncio.sleep(15)

router=APIRouter(prefix='/api/autonomous52',dependencies=[Depends(auth)])
def dep():yield from session()
@router.get('/version')
def version():return {'version':VERSION,'timezone':'America/Lima','external_actions':False}
@router.get('/projects/{pid}/cycles')
def cycles(pid:str,db=Depends(dep)):
    project(db,pid);return [cycle_view(c) for c in db.scalars(select(Cycle).where(Cycle.project_id==pid).order_by(Cycle.created_at.desc()))]
@router.post('/projects/{pid}/cycles',status_code=201)
def create(pid:str,p:CycleIn,db=Depends(dep)):
    g=project(db,pid)
    if p.enabled and g.status!='active':raise HTTPException(409,'Proyecto inactivo')
    if db.scalar(select(func.count()).select_from(Cycle).where(Cycle.project_id==pid))>=30:raise HTTPException(409,'Máximo 30 ciclos por proyecto')
    spec=p.model_dump();spec['objective']=safe(spec['objective']);spec['name']=safe(spec['name'])
    c=Cycle(project_id=pid,name=spec['name'],spec_json=jd(spec),enabled=p.enabled,next_at=next_slot(spec,utcnow()));db.add(c);db.commit();return cycle_view(c)
@router.put('/projects/{pid}/cycles/{cid}')
def edit(pid:str,cid:str,p:CycleIn,db=Depends(dep)):
    g=project(db,pid);c=get_cycle(db,pid,cid,True)
    if p.enabled and g.status!='active':raise HTTPException(409,'Proyecto inactivo')
    spec=p.model_dump();spec['objective']=safe(spec['objective']);spec['name']=safe(spec['name']);c.name=spec['name'];c.spec_json=jd(spec);c.enabled=p.enabled;c.next_at=next_slot(spec,utcnow());db.commit();return cycle_view(c)
@router.put('/projects/{pid}/cycles/{cid}/enabled')
def toggle(pid:str,cid:str,p:Toggle,db=Depends(dep)):
    g=project(db,pid);c=get_cycle(db,pid,cid,True)
    if p.enabled and g.status!='active':raise HTTPException(409,'Proyecto inactivo')
    c.enabled=p.enabled;c.next_at=next_slot(jl(c.spec_json),utcnow());db.commit();return cycle_view(c)
@router.get('/projects/{pid}/cycles/{cid}/history')
def history(pid:str,cid:str,db=Depends(dep)):
    get_cycle(db,pid,cid);return [view(x) for x in db.scalars(select(Occurrence).where(Occurrence.cycle_id==cid).order_by(Occurrence.scheduled_at.desc()).limit(50))]
@router.post('/plan')
def preview(p:CycleIn):
    profile,steps=plan(p.objective,p.profile,p.roles);return {'profile':profile,'steps':steps,'external_actions':False}

def utc_day(s):return datetime.combine(date.fromisoformat(s),datetime.min.time(),tzinfo=LIMA).astimezone(timezone.utc).replace(tzinfo=None)
def goal_view(db,g):
    from .v3_models import V3Product
    rows=list(db.execute(select(PaymentOrder,V3Product.currency).join(V3Product,V3Product.id==PaymentOrder.product_id).where(PaymentOrder.project_id==g.project_id,PaymentOrder.status=='approved',PaymentOrder.decided_at>=utc_day(g.start_day),PaymentOrder.decided_at<utc_day(g.end_day)+timedelta(days=1))))
    # PaymentOrder lacks currency snapshot. Only PEN QR orders are supported by current engine.
    valid=[o for o,c in rows if c==g.currency=='PEN'];total=sum((Decimal(o.amount) for o in valid),Decimal(0));return {**view(g),'actual_orders':len(valid),'actual_revenue':str(total),'excluded_orders':len(rows)-len(valid),'revenue_gap':str(Decimal(g.target_revenue)-total),'basis':'approved_orders_decided_at_PEN; not net profit'}
@router.post('/projects/{pid}/goals',status_code=201)
def add_goal(pid:str,p:GoalIn,db=Depends(dep)):
    g=project(db,pid);prod=db.get(V3Product,g.product_id)
    if not prod or prod.currency!='PEN':raise HTTPException(409,'Metas de ingresos disponibles para pedidos QR en PEN')
    x=Goal(project_id=pid,name=safe(p.name),start_day=p.start_day.isoformat(),end_day=p.end_day.isoformat(),target_orders=p.target_orders,target_revenue=str(p.target_revenue),currency='PEN');db.add(x);db.commit();return goal_view(db,x)
@router.get('/projects/{pid}/goals')
def goals(pid:str,db=Depends(dep)):
    project(db,pid);return [goal_view(db,g) for g in db.scalars(select(Goal).where(Goal.project_id==pid).order_by(Goal.created_at.desc()).limit(30))]

@router.post('/projects/{pid}/learning',status_code=201)
def learn(pid:str,p:LessonIn,db=Depends(dep)):
    from .ops51 import artifact_scope
    a=artifact_scope(db,pid,p.artifact_id)
    if a.status!='approved':raise HTTPException(409,'Primero revisa y aprueba el entregable')
    if db.scalar(select(Learning.id).where(Learning.project_id==pid,Learning.artifact_id==a.id)):raise HTTPException(409,'Ya existe una lección para este entregable')
    x=Learning(project_id=pid,artifact_id=a.id,lesson=safe(p.lesson));db.add(x);db.commit();return view(x)
@router.get('/projects/{pid}/learning')
def lessons(pid:str,db=Depends(dep)):
    project(db,pid);return [view(x) for x in db.scalars(select(Learning).where(Learning.project_id==pid).order_by(Learning.created_at.desc()).limit(100))]
@router.put('/projects/{pid}/learning/{lid}/enabled')
def learning_toggle(pid:str,lid:str,p:Toggle,db=Depends(dep)):
    x=db.scalar(select(Learning).where(Learning.id==lid,Learning.project_id==pid))
    if not x:raise HTTPException(404,'Lección inexistente')
    x.active=p.enabled;db.commit();return view(x)

@router.get('/projects/{pid}/actions')
def actions(pid:str,db=Depends(dep)):
    project(db,pid);return [view(x) for x in db.scalars(select(ActionItem).where(ActionItem.project_id==pid).order_by(ActionItem.created_at.desc()).limit(200))]
@router.post('/projects/{pid}/actions',status_code=201)
def action_create(pid:str,p:ActionIn,db=Depends(dep)):
    from .ops51 import artifact_scope
    a=artifact_scope(db,pid,p.artifact_id)
    if a.status!='approved':raise HTTPException(409,'El entregable debe estar aprobado')
    entries=jl(a.result_json).get('actions',[])
    if p.action_index>=len(entries):raise HTTPException(422,'Acción inexistente en el entregable')
    q=select(ActionItem).where(ActionItem.project_id==pid,ActionItem.artifact_id==a.id,ActionItem.action_index==p.action_index)
    old=db.scalar(q)
    if old:return view(old)
    x=ActionItem(project_id=pid,artifact_id=a.id,action_index=p.action_index,description=safe(entries[p.action_index]),owner=safe(p.owner),due_day=p.due_day.isoformat() if p.due_day else '')
    try:
        db.add(x);db.flush();db.add(Audit(action='autonomous52_action_created',entity='growth_action_items52',ref_id=x.id,detail=pid));db.commit()
    except IntegrityError:
        db.rollback();x=db.scalar(q)
        if not x:raise
    return view(x)
@router.post('/projects/{pid}/actions/{aid}/complete')
def action_complete(pid:str,aid:str,p:ActionDone,db=Depends(dep)):
    x=db.scalar(select(ActionItem).where(ActionItem.project_id==pid,ActionItem.id==aid).with_for_update())
    if not x:raise HTTPException(404,'Tarea inexistente')
    if x.status!='open':raise HTTPException(409,'Tarea ya cerrada')
    x.status=p.status;x.note=safe(p.note);x.completed_at=utcnow();db.add(Audit(action='autonomous52_action_closed',entity='growth_action_items52',ref_id=x.id,detail=p.status));db.commit();return view(x)

def alerts_for(db,pid):
    project(db,pid);out=[]
    def add(kind,subject,version,description,target):
        key=hashlib.sha256((kind+'|'+subject+'|'+str(version)).encode()).hexdigest();out.append({'key':key,'kind':kind,'subject':subject,'description':description,'target':target})
    for o in db.scalars(select(PaymentOrder).where(PaymentOrder.project_id==pid,PaymentOrder.status.in_(['pending_verification','approved']))):
        if o.status=='pending_verification':add('payment_review',o.id,o.created_at,'Pedido pendiente de verificación bancaria','commerceOrders')
        elif not db.get(Fulfillment,o.id) or db.get(Fulfillment,o.id).status!='delivered':add('delivery_pending',o.id,o.decided_at,'Pago aprobado: entrega pendiente','commerceOrders')
    for t in db.scalars(select(OpsTask).join(OpsRun,OpsTask.run_id==OpsRun.id).where(OpsRun.project_id==pid,OpsTask.status.in_(['failed','needs_config']))):
        add('agent_error',t.id,t.attempts,t.role+' · '+t.error_code+' · '+t.error,'ops51');out[-1]['run_id']=t.run_id
    for e in db.scalars(select(CommercialEvent).where(CommercialEvent.project_id==pid,CommercialEvent.state=='failed')):
        add('event_error',e.id,e.state,e.kind+' · '+safe(e.error),'commerceAutomation')
    for c in db.scalars(select(Cycle).where(Cycle.project_id==pid,Cycle.last_status=='needs_config')):
        add('cycle_error',c.id,c.last_at,'Ciclo requiere configuración: '+c.name,'autonomous52')
    today=utcnow().replace(tzinfo=timezone.utc).astimezone(LIMA).date().isoformat()
    for a in db.scalars(select(ActionItem).where(ActionItem.project_id==pid,ActionItem.status=='open',ActionItem.due_day!='',ActionItem.due_day<today)):
        add('action_overdue',a.id,a.due_day,'Tarea interna vencida: '+a.description[:200],'autonomous52')
    ack=set(db.scalars(select(Acknowledgement.alert_key).where(Acknowledgement.project_id==pid)))
    for x in out:x['acknowledged']=x['key'] in ack
    return out
@router.get('/projects/{pid}/alerts')
def alerts(pid:str,db=Depends(dep)):return alerts_for(db,pid)
@router.post('/projects/{pid}/alerts/ack')
def ack(pid:str,p:AckIn,db=Depends(dep)):
    a=next((x for x in alerts_for(db,pid) if x['key']==p.alert_key),None)
    if not a:raise HTTPException(404,'Incidencia no activa')
    if not a['acknowledged']:
        try:db.add(Acknowledgement(project_id=pid,alert_key=p.alert_key));db.commit()
        except IntegrityError:
            db.rollback()
            if not db.scalar(select(Acknowledgement.id).where(Acknowledgement.project_id==pid,Acknowledgement.alert_key==p.alert_key)):raise
    return {'acknowledged':True,'resolved':False}

def migrate(db):
    if not db.get(SchemaRelease,'007_autonomous52'):db.add(SchemaRelease(version='007_autonomous52'));db.commit()
