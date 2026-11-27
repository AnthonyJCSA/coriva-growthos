"""Per-installation provider/model routing. API secrets are read exclusively from .env."""
from __future__ import annotations
import json,re,secrets
import httpx
from fastapi import APIRouter,Depends,HTTPException,Header
from pydantic import BaseModel,Field
from sqlalchemy.orm import Session
from .db import session,SessionLocal
from .config import settings
from .v3_models import V3Preference

router=APIRouter(prefix='/api/models',tags=['AI Model Hub'])

def auth(x_api_key:str|None=Header(None)):
    if not x_api_key or not secrets.compare_digest(x_api_key,settings().app_api_key):raise HTTPException(401,'Acceso privado requerido')
    return True

def dep():yield from session()

def configured(provider):
    s=settings()
    return {'rules':True,'ollama':bool(s.ollama_url),'openai':bool(s.openai_api_key),'compatible':bool(s.openai_compatible_api_key and s.openai_compatible_base_url)}.get(provider,False)

def runtime_model():
    s=settings();p=s.ai_provider
    default={'rules':'local','ollama':s.ollama_model,'openai':s.openai_model,'compatible':s.openai_compatible_model}.get(p,'local')
    try:
        with SessionLocal() as db:
            row=db.get(V3Preference,'ai_runtime')
            if row:
                saved=json.loads(row.value_json)
                provider=saved.get('provider',p);model=saved.get('model',default)
                if provider in {'rules','ollama','openai','compatible'} and configured(provider):return provider,model
    except Exception:
        pass
    return p,default

class ModelChoice(BaseModel):
    provider:str=Field(...,pattern='^(rules|ollama|openai|compatible)$')
    model:str=Field(...,min_length=1,max_length=140,pattern=r'^[a-zA-Z0-9][a-zA-Z0-9.:/_-]{0,139}$')

@router.get('/providers',dependencies=[Depends(auth)])
def list_providers():
    active,model=runtime_model()
    return {'active':{'provider':active,'model':model},'providers':[
        {'id':'rules','label':'Reglas locales','configured':True,'pricing':'sin costo de API; no es un LLM'},
        {'id':'ollama','label':'Ollama local','configured':configured('ollama'),'pricing':'sin tarifa por token; usa recursos del equipo'},
        {'id':'openai','label':'OpenAI API','configured':configured('openai'),'pricing':'de pago según consumo'},
        {'id':'compatible','label':'API compatible (Groq, OpenRouter u otra)','configured':configured('compatible'),'pricing':'depende del proveedor'}]}

@router.get('/catalog/{provider}',dependencies=[Depends(auth)])
async def catalog(provider:str):
    if provider not in {'rules','ollama','openai','compatible'}:raise HTTPException(404,'Proveedor desconocido')
    if provider=='rules':return {'provider':provider,'models':['local'],'connected':True}
    if not configured(provider):return {'provider':provider,'models':[],'connected':False,'reason':'Configura primero el proveedor en .env'}
    s=settings()
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            if provider=='ollama':
                r=await client.get(s.ollama_url.rstrip('/')+'/api/tags');r.raise_for_status()
                names=[x.get('name','') for x in r.json().get('models',[])]
            else:
                base='https://api.openai.com/v1' if provider=='openai' else s.openai_compatible_base_url.rstrip('/')
                token=s.openai_api_key if provider=='openai' else s.openai_compatible_api_key
                r=await client.get(base+'/models',headers={'Authorization':'Bearer '+token});r.raise_for_status()
                names=[x['id'] for x in r.json().get('data',[]) if 'id' in x]
        return {'provider':provider,'models':sorted(names)[:200],'connected':True}
    except (httpx.HTTPError,ValueError,KeyError) as exc:
        return {'provider':provider,'models':[],'connected':False,'reason':type(exc).__name__}

@router.put('/selection',dependencies=[Depends(auth)])
def choose_model(p:ModelChoice,db:Session=Depends(dep)):
    if not configured(p.provider):raise HTTPException(422,'Proveedor sin credenciales/configuración en .env')
    row=db.get(V3Preference,'ai_runtime')
    if not row:row=V3Preference(name='ai_runtime');db.add(row)
    row.value_json=json.dumps(p.model_dump());db.commit()
    return {'provider':p.provider,'model':p.model,'message':'Se aplica a nuevas ejecuciones, no cambia secretos'}

async def chat(messages,provider,model,json_mode=False,timeout=120):
    s=settings()
    if provider=='rules':raise ValueError('Rules no ejecuta modelos generativos')
    async with httpx.AsyncClient(timeout=timeout) as client:
        if provider=='ollama':
            payload={'model':model,'messages':messages,'stream':False}
            if json_mode:payload['format']='json'
            r=await client.post(s.ollama_url.rstrip('/')+'/api/chat',json=payload)
            r.raise_for_status();return r.json()['message']['content']
        base='https://api.openai.com/v1' if provider=='openai' else s.openai_compatible_base_url.rstrip('/')
        token=s.openai_api_key if provider=='openai' else s.openai_compatible_api_key
        if not token or not base.startswith('https://'):raise ValueError('API compatible requiere URL HTTPS y una clave')
        payload={'model':model,'messages':messages}
        if json_mode and provider=='openai':payload['response_format']={'type':'json_object'}
        r=await client.post(base+'/chat/completions',headers={'Authorization':'Bearer '+token},json=payload)
        r.raise_for_status();return r.json()['choices'][0]['message']['content']
