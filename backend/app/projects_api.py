"""GrowthOS internal project manager. Does not leak secrets or automate payments.

All routes require the existing CORIVA admin API key. This is intentionally NOT
multi-tenant authentication; do not expose it to different customer organizations.
"""
from __future__ import annotations
import json, re, secrets, unicodedata, csv, io
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .db import session
from .models import Audit, Lead, utcnow
from .v3_models import V3Business, V3Product
from .autopilot_models import Knowledge, Approval
from .whatsapp_web_models import WebChat, WebPreference
from .project_models import GrowthProject, GrowthProjectLink
from .v3_api import auth
from .agents import score_lead

router=APIRouter(prefix='/api/projects',tags=['Projects / admin internal'],dependencies=[Depends(auth)])

def dep(): yield from session()
def jd(v): return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def jl(v):
    try: return json.loads(v or '{}')
    except (TypeError,ValueError): return {}
def row(v): return {x.name:getattr(v,x.name) for x in v.__table__.columns}
def log(db,action,project_id,detail=''):
    db.add(Audit(action=action,entity='growth_projects',ref_id=str(project_id),detail=str(detail)[:800]))

def slugify(v):
    v=unicodedata.normalize('NFKD',v).encode('ascii','ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]+','-',v).strip('-')[:76] or 'proyecto'

def unique_slug(db,name):
    base=slugify(name)
    if db.scalar(select(GrowthProject.id).where(GrowthProject.slug==base)) is None:return base
    for _ in range(8):
        suffix=secrets.token_hex(3)
        val=(base[:90-len(suffix)]+'-'+suffix)
        if db.scalar(select(GrowthProject.id).where(GrowthProject.slug==val)) is None:return val
    raise HTTPException(503,'No fue posible generar slug')

def bootstrap_projects(db:Session):
    """Non-destructively recognize existing products (including TradeOS) as projects.

    No existing WA conversation, lead, approved doc or product is re-assigned.
    Run after seed_v3 on startup; retry-safe and never overwrites operator settings.
    """
    known={p.product_id for p in db.scalars(select(GrowthProject)).all()}
    changed=False
    for product in db.scalars(select(V3Product).order_by(V3Product.created_at,V3Product.id)).all():
        if product.id in known: continue
        ws=db.get(V3Business,product.workspace_id)
        if not ws:continue
        db.add(GrowthProject(workspace_id=ws.id,product_id=product.id,
            name=product.name,company_name=ws.name,description=product.description or '',
            slug=unique_slug(db,product.name),origin='legacy',status='active',
            knowledge_mode='legacy_shared',settings_json=jd({'onboarded_from':'v3_products','review_required':True})))
        db.flush();known.add(product.id);changed=True
    if changed:db.commit()

def get_project(db,id):
    p=db.get(GrowthProject,id)
    if not p:raise HTTPException(404,'Proyecto inexistente')
    return p

def project_view(db,p):
    product=db.get(V3Product,p.product_id)
    workspace=db.get(V3Business,p.workspace_id)
    return {**row(p),'settings':jl(p.settings_json),
            'workspace':{'id':workspace.id,'name':workspace.name,'brand':workspace.brand} if workspace else None,
            'product':{'id':product.id,'name':product.name,'description':product.description,
                       'currency':product.currency,'tiers':jl(product.tiers_json)} if product else None}

def assert_lead_scope(db,p,lead_id):
    other=db.scalar(select(WebChat.id).where(WebChat.lead_id==lead_id,
        WebChat.product_id!='',WebChat.product_id!=p.product_id).limit(1))
    if other:raise HTTPException(409,'El prospecto tiene conversaciones de otro producto')
    binding=db.scalar(select(GrowthProjectLink).where(
        GrowthProjectLink.resource_type=='lead',GrowthProjectLink.resource_id==lead_id))
    if binding and binding.project_id!=p.id:raise HTTPException(409,'El prospecto pertenece a otro proyecto')

def assign(db,p,resource_type,resource_id):
    if resource_type=='lead':assert_lead_scope(db,p,resource_id)
    existing=db.scalar(select(GrowthProjectLink).where(
        GrowthProjectLink.resource_type==resource_type,GrowthProjectLink.resource_id==resource_id))
    if existing:
        if existing.project_id!=p.id: raise HTTPException(409,'El registro ya pertenece a otro proyecto')
        return existing,False
    link=GrowthProjectLink(project_id=p.id,resource_type=resource_type,resource_id=resource_id)
    db.add(link)
    try:db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'El registro fue asignado simultáneamente')
    return link,True

def linked_ids(db,p,resource):
    return list(db.scalars(select(GrowthProjectLink.resource_id).where(
        GrowthProjectLink.project_id==p.id,GrowthProjectLink.resource_type==resource)).all())

def project_lead_ids(db,p):
    ids=set(linked_ids(db,p,'lead'))
    ids.update(x for x in db.scalars(select(WebChat.lead_id).where(
        WebChat.product_id==p.product_id,WebChat.lead_id!='')).all() if x)
    # Ambiguous legacy ownership requires reconciliation, not exposure in both projects.
    if ids:
        foreign_links=set(db.scalars(select(GrowthProjectLink.resource_id).where(
            GrowthProjectLink.resource_type=='lead',GrowthProjectLink.project_id!=p.id,
            GrowthProjectLink.resource_id.in_(ids))).all())
        foreign_chats=set(db.scalars(select(WebChat.lead_id).where(
            WebChat.lead_id.in_(ids),WebChat.product_id!='',WebChat.product_id!=p.product_id)).all())
        ids.difference_update(foreign_links|foreign_chats)
    return ids

class CreateProject(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    company_name:str=Field(...,min_length=2,max_length=180)
    name:str=Field(...,min_length=2,max_length=180)
    product_name:str=Field(...,min_length=3,max_length=160)
    description:str=Field('',max_length=3000)
    price_pen:Decimal|None=Field(None,ge=0,le=100000000,max_digits=11,decimal_places=2)
    includes_igv:bool=True

class UpdateProject(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name:str|None=Field(None,min_length=2,max_length=180)
    description:str|None=Field(None,max_length=3000)
    company_name:str|None=Field(None,min_length=2,max_length=180)

class StatusInput(BaseModel):
    status:str=Field(...,pattern='^(draft|active|paused|archived)$')

class KnowledgeIn(BaseModel):
    title:str=Field(...,min_length=3,max_length=240)
    body:str=Field(...,min_length=10,max_length=25000)

class ExistingKnowledgeIn(BaseModel):
    knowledge_id:str=Field(...,min_length=3,max_length=32)

class BindLeadIn(BaseModel):
    lead_id:str=Field(...,min_length=5,max_length=32)

class BindChatIn(BaseModel):
    chat_id:str=Field(...,min_length=5,max_length=32)

class WhatsappSelectIn(BaseModel):
    confirm:bool=False

class ProjectLeadIn(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name:str=Field('',max_length=180)
    company:str=Field('',max_length=200)
    email:str=Field('',max_length=240)
    phone:str=Field('',max_length=60)
    need:str=Field('',max_length=6000)
    source:str=Field('manual',max_length=70)
    status:str=Field('nuevo',pattern='^(nuevo|contactado|calificado|reunion|propuesta|ganado|perdido)$')
    budget:Decimal=Field(Decimal("0"),ge=0,le=10000000)
    deal_value:Decimal=Field(Decimal("0"),ge=0,le=10000000)
    consent_marketing:bool=False
    notes:str=Field('',max_length=3000)

class ProjectLeadPatch(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    name:str|None=Field(None,max_length=180)
    company:str|None=Field(None,max_length=200)
    email:str|None=Field(None,max_length=240)
    phone:str|None=Field(None,max_length=60)
    need:str|None=Field(None,max_length=6000)
    status:str|None=Field(None,pattern='^(nuevo|contactado|calificado|reunion|propuesta|ganado|perdido)$')
    budget:Decimal|None=Field(None,ge=0,le=10000000)
    deal_value:Decimal|None=Field(None,ge=0,le=10000000)
    consent_marketing:bool|None=None
    notes:str|None=Field(None,max_length=3000)

@router.get('/meta/version')
def project_manager_version():
    return {'module':'growthos-project-manager','version':'4.0.0-rc2',
            'mode':'internal_single_operator','external_tenant_ready':False}

@router.get('')
def list_projects(db:Session=Depends(dep)):
    return [project_view(db,p) for p in db.scalars(select(GrowthProject).order_by(GrowthProject.created_at,GrowthProject.id)).all()]

@router.post('',status_code=201)
def create_project(v:CreateProject,db:Session=Depends(dep)):
    if db.scalar(select(GrowthProject.id).where(func.lower(GrowthProject.name)==v.name.lower())):
        raise HTTPException(409,'Ya existe un proyecto con ese nombre')
    if db.scalar(select(V3Product.id).where(func.lower(V3Product.name)==v.product_name.lower())):
        raise HTTPException(409,'El producto ya existe: utiliza el proyecto correspondiente')
    workspace=V3Business(name=v.company_name,brand=v.name,context_json=jd({'created_from':'projects_wizard'}))
    db.add(workspace);db.flush()
    tiers=[{'price_pen_igv_included':str(v.price_pen),'paid_license_from':1,'paid_license_to':None}] if v.price_pen is not None and v.includes_igv else []
    product=V3Product(workspace_id=workspace.id,name=v.product_name,description=v.description,
                      currency='PEN',tiers_json=jd(tiers),claims_json='[]')
    db.add(product);db.flush()
    project=GrowthProject(workspace_id=workspace.id,product_id=product.id,name=v.name,
                           company_name=v.company_name,description=v.description,
                           slug=unique_slug(db,v.name),status='draft',knowledge_mode='scoped',
                           settings_json=jd({'payment_manual':True,'auto_reply':False,
                            'price_pen':str(v.price_pen) if v.price_pen is not None else None,
                            'includes_igv':v.includes_igv,'knowledge_approved':False}))
    db.add(project);db.flush()
    log(db,'project_created',project.id,'created; external actions off')
    db.commit();return project_view(db,project)

@router.get('/{project_id}')
def detail(project_id:str,db:Session=Depends(dep)):
    return project_view(db,get_project(db,project_id))

@router.patch('/{project_id}')
def edit(project_id:str,v:UpdateProject,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    for k,val in v.model_dump(exclude_unset=True).items():
        if val is not None:setattr(p,k,val)
    p.updated_at=utcnow();log(db,'project_updated',p.id);db.commit()
    return project_view(db,p)

@router.put('/{project_id}/status')
def update_status(project_id:str,v:StatusInput,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    if p.status=='archived' and v.status!='archived':raise HTTPException(409,'No se reactiva un proyecto archivado sin revisión')
    p.status=v.status;p.updated_at=utcnow();log(db,'project_status',p.id,v.status);db.commit()
    return project_view(db,p)

@router.get('/{project_id}/summary')
def summary(project_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    lead_ids=project_lead_ids(db,p)
    lead_count=db.scalar(select(func.count(Lead.id)).where(Lead.id.in_(lead_ids))) if lead_ids else 0
    chats=db.scalar(select(func.count(WebChat.id)).where(WebChat.product_id==p.product_id)) or 0
    kb_ids=linked_ids(db,p,'knowledge')
    approved=db.scalar(select(func.count(Knowledge.id)).where(Knowledge.id.in_(kb_ids),Knowledge.status=='approved')) if kb_ids else 0
    pref=db.get(WebPreference,'inbox');conf=jl(pref.value) if pref else {}
    return {'project_id':p.id,'project_name':p.name,'scope':'project_only',
            'leads':lead_count or 0,'chats':chats,'approved_knowledge':approved or 0,
            'whatsapp_selected':conf.get('product_id')==p.product_id,
            'whatsapp_auto_reply':bool(conf.get('auto_reply') and conf.get('product_id')==p.product_id),
            'caution':'Los paneles antiguos (Visión general / Analytics) siguen siendo globales; NO son métricas exclusivas del proyecto.'}

@router.get('/{project_id}/leads')
def leads(project_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    ids=project_lead_ids(db,p)
    if not ids:return []
    from .commerce50 import lead_summary
    rows=list(db.scalars(select(Lead).where(Lead.id.in_(ids)).order_by(Lead.created_at.desc()).limit(500)))
    summaries=lead_summary(db,p.id,[x.id for x in rows])
    return [{**row(x),**summaries[x.id]} for x in rows]

@router.post('/{project_id}/leads',status_code=201)
def create_project_lead(project_id:str,v:ProjectLeadIn,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    data=v.model_dump()
    data['budget']=float(v.budget);data['deal_value']=float(v.deal_value)
    lead=Lead(**data)
    lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget)
    db.add(lead);db.flush()
    assign(db,p,'lead',lead.id)
    log(db,'project_lead_created',p.id,lead.id)
    db.commit();return row(lead)

@router.put('/{project_id}/leads/{lead_id}')
def edit_project_lead(project_id:str,lead_id:str,v:ProjectLeadPatch,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    if lead_id not in project_lead_ids(db,p):raise HTTPException(404,'Lead no pertenece al proyecto')
    lead=db.get(Lead,lead_id)
    if not lead:raise HTTPException(404,'Lead inexistente')
    for key,value in v.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(lead,key,float(value) if isinstance(value,Decimal) else value)
    lead.score=score_lead(lead.name,lead.company,lead.email,lead.need,lead.budget)
    log(db,'project_lead_updated',p.id,lead.id)
    db.commit();return row(lead)

@router.get('/{project_id}/leads/export.csv')
def export_project_leads(project_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id);ids=project_lead_ids(db,p)
    out=io.StringIO();writer=csv.writer(out)
    cols=['id','name','company','email','phone','need','source','status','score','created_at']
    writer.writerow(cols)
    if ids:
        for lead in db.scalars(select(Lead).where(Lead.id.in_(ids)).order_by(Lead.created_at.desc())).all():
            writer.writerow([getattr(lead,col) for col in cols])
    data=out.getvalue().encode('utf-8-sig')
    return StreamingResponse(iter([data]),media_type='text/csv; charset=utf-8',headers={
        'Content-Disposition':'attachment; filename="growthos_project_leads.csv"',
        'Cache-Control':'no-store'})

@router.post('/{project_id}/leads/attach')
def attach_lead(project_id:str,v:BindLeadIn,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    if not db.get(Lead,v.lead_id):raise HTTPException(404,'Lead inexistente')
    _,created=assign(db,p,'lead',v.lead_id)
    log(db,'project_lead_link',p.id,v.lead_id);db.commit()
    return {'ok':True,'created':created}

@router.get('/{project_id}/chats')
def chats(project_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    return [row(c) for c in db.scalars(select(WebChat).where(WebChat.product_id==p.product_id).order_by(WebChat.last_inbound_at.desc()).limit(300)).all()]

@router.post('/{project_id}/chats/attach')
def attach_chat(project_id:str,v:BindChatIn,db:Session=Depends(dep)):
    p=get_project(db,project_id);chat=db.get(WebChat,v.chat_id)
    if not chat:raise HTTPException(404,'Chat inexistente')
    if chat.product_id and chat.product_id!=p.product_id:
        raise HTTPException(409,'Chat de otro producto; reasignación manual explícita necesaria')
    if chat.lead_id:
        prior=db.scalar(select(GrowthProjectLink).where(GrowthProjectLink.resource_type=='lead',GrowthProjectLink.resource_id==chat.lead_id))
        if prior and prior.project_id!=p.id:raise HTTPException(409,'Prospecto asociado a otro proyecto')
    if chat.lead_id:assign(db,p,'lead',chat.lead_id)
    chat.product_id=p.product_id
    log(db,'project_chat_link',p.id,chat.id);db.commit()
    return {'ok':True,'product_id':p.product_id}

@router.get('/{project_id}/knowledge')
def project_knowledge(project_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id);ids=linked_ids(db,p,'knowledge')
    return [row(k) for k in db.scalars(select(Knowledge).where(Knowledge.id.in_(ids)).order_by(Knowledge.created_at.desc())).all()] if ids else []

@router.get('/{project_id}/knowledge/available')
def available_knowledge(project_id:str,db:Session=Depends(dep)):
    get_project(db,project_id)
    bound=set(db.scalars(select(GrowthProjectLink.resource_id).where(GrowthProjectLink.resource_type=='knowledge')).all())
    docs=db.scalars(select(Knowledge).order_by(Knowledge.created_at.desc()).limit(150)).all()
    return [{'id':k.id,'title':k.title,'status':k.status} for k in docs if k.id not in bound]

@router.post('/{project_id}/knowledge',status_code=201)
def add_knowledge(project_id:str,v:KnowledgeIn,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    k=Knowledge(title=v.title,body=v.body,source='project:'+p.id,status='provisional')
    db.add(k);db.flush();assign(db,p,'knowledge',k.id)
    db.add(Approval(kind='knowledge',target_id=k.id,title='Aprobar conocimiento de '+p.name+': '+k.title))
    log(db,'project_knowledge_draft',p.id,k.id);db.commit()
    return row(k)

@router.post('/{project_id}/knowledge/attach')
def attach_knowledge(project_id:str,v:ExistingKnowledgeIn,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    k=db.get(Knowledge,v.knowledge_id)
    if not k:raise HTTPException(404,'Documento inexistente')
    _,created=assign(db,p,'knowledge',k.id)
    log(db,'project_knowledge_link',p.id,k.id);db.commit()
    return {'ok':True,'created':created,'status':k.status}

@router.put('/{project_id}/knowledge/{knowledge_id}/approve')
def approve_knowledge(project_id:str,knowledge_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    if knowledge_id not in linked_ids(db,p,'knowledge'):raise HTTPException(404,'El documento no pertenece al proyecto')
    k=db.get(Knowledge,knowledge_id)
    if not k:raise HTTPException(404,'Documento inexistente')
    k.status='approved'
    # Close existing generic approval records for same doc to keep approval state coherent.
    for a in db.scalars(select(Approval).where(Approval.kind=='knowledge',Approval.target_id==k.id,Approval.status=='pending')).all():
        a.status='approved';a.decided_at=utcnow()
    log(db,'project_knowledge_approved',p.id,k.id);db.commit()
    return {'ok':True,'status':k.status}

@router.put('/{project_id}/whatsapp/select')
def select_whatsapp(project_id:str,v:WhatsappSelectIn,db:Session=Depends(dep)):
    p=get_project(db,project_id)
    if p.status=='archived':raise HTTPException(409,'Proyecto archivado')
    if not v.confirm:raise HTTPException(422,'Confirma explícitamente el cambio de producto')
    row_pref=db.get(WebPreference,'inbox')
    if not row_pref:
        row_pref=WebPreference(key='inbox',value='{}');db.add(row_pref)
    prefs=jl(row_pref.value);prefs.update({'product_id':p.product_id,'auto_reply':False,'calendar_auto_booking':False})
    row_pref.value=jd(prefs)
    log(db,'project_whatsapp_selected',p.id,'Auto-respuesta pausada; no se reasignan chats antiguos')
    db.commit()
    return {'ok':True,'auto_reply':False,'product_id':p.product_id,
            'message':'Producto seleccionado para nuevas conversaciones; revisa la documentación antes de activar respuestas.'}

@router.get('/{project_id}/readiness')
def readiness(project_id:str,db:Session=Depends(dep)):
    p=get_project(db,project_id);s=summary(project_id,db)
    blocking=['Acceso administrativo de GrowthOS utiliza una clave compartida (sin roles ni aislamiento entre clientes)',
              'WhatsApp Web no oficial: sustituir por API oficial para comercialización a terceros',
              'No se ha verificado TLS público, backups restaurados ni operaciones reales de pago']
    if p.knowledge_mode=='scoped' and s['approved_knowledge']==0:
        blocking.append('Sin conocimiento aprobado asignado a este proyecto')
    return {'deployment_class':'single_operator_internal_pilot','production_external_ready':False,
            'blocking':blocking,'project_id':p.id,'checks':s}
