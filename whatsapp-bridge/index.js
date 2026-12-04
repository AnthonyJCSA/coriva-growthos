'use strict';
/** Unofficial WhatsApp Web adapter. INBOUND-ONLY auto replies, no bulk outbound/anti-detection. */
const http=require('node:http');
const qr=require('qrcode');
const {Client,LocalAuth,MessageMedia}=require('whatsapp-web.js');
const {privateType,stableEventId,acceptableReply}=require('./policy');
const {MAX_B64,sendReply}=require('./payment-media');
const SECRET=process.env.WA_WEB_BRIDGE_SECRET||'';
const API=process.env.WA_WEB_BACKEND_URL||'http://api:8000';
if(SECRET.length<30)throw new Error('WA_WEB_BRIDGE_SECRET debe tener 30+ caracteres');
const PORT=Number(process.env.WA_WEB_BRIDGE_PORT||3099);
const state={status:'starting',qr:null,phone:null,last_error:null,
  diagnostic:{event_message:0,event_message_create:0,candidates:0,ignored_own:0,
  ignored_non_private:0,ignored_missing_id:0,duplicates:0,delivered_to_backend:0,
  backend_errors:0,replies_sent:0,last_inbound_at:null}};
const inflight=new Set();
const processed=new Map();
function seenRecently(id){
  const now=Date.now();
  if(processed.size>3000)for(const [k,v] of processed)if(v<now)processed.delete(k);
  return (processed.get(id)||0)>now;
}
function markProcessed(id){processed.set(id,Date.now()+600000)}
let client;
let starting=false;
function setStatus(v){state.status=v;}
async function post(path,data){
  const r=await fetch(`${API}${path}`,{method:'POST',headers:{'Content-Type':'application/json','X-Bridge-Key':SECRET},body:JSON.stringify(data),signal:AbortSignal.timeout(130000)});
  if(!r.ok)throw Error(`GrowthOS HTTP ${r.status}`);
  return await r.json();
}
async function handleMessage(msg,source){
  const d=state.diagnostic;
  if(source==='message')d.event_message++;else d.event_message_create++;
  const kind=privateType(msg);
  if(kind==='own'){d.ignored_own++;return;}
  if(kind==='non_private'){d.ignored_non_private++;return;}
  const event_id=stableEventId(msg);
  if(!event_id){d.ignored_missing_id++;return;}
  d.candidates++; d.last_inbound_at=new Date().toISOString();
  if(inflight.has(event_id)||seenRecently(event_id)){d.duplicates++;return;}
  inflight.add(event_id);
  try{
    // @lid identifies a private contact but is not the user's phone number.
    const from=msg.from;
    const data={event_id,chat_id:from,phone:from.endsWith('@c.us')?from.split('@')[0]:'',
      name:String(msg._data?.notifyName||'').slice(0,180),
      body:typeof msg.body==='string'?msg.body.slice(0,4000):'',
      kind:msg.hasMedia?'media':'text',is_group:false,from_me:false};
    if(msg.hasMedia && msg.type==='image'){
      try{
        const media=await msg.downloadMedia();
        if(media && /^image\/(png|jpeg|webp)$/.test(media.mimetype) && typeof media.data==='string' && media.data.length<=MAX_B64)data.media_b64=media.data;
      }catch(err){console.warn('WA image download unavailable');}
    }
    let answer;
    try{
      answer=await post('/api/wa-web/inbound',data);
      d.delivered_to_backend++;markProcessed(event_id);
      console.log('WA inbound aceptado: fuente='+source+' tipo='+from.split('@')[1]+' entrega=ok auto='+Boolean(answer?.send));
    }catch(err){d.backend_errors++;console.error('Error inbound GrowthOS:',String(err.message).slice(0,150));return;}
    if(!acceptableReply(answer))return;
    try{
      const sent=await sendReply(client,MessageMedia,from,answer);
      await post('/api/wa-web/delivery',{message_id:answer.message_id,state:'auto_sent',external_id:sent?.id?._serialized||''});
      d.replies_sent++;
    }catch(err){
      console.error('Error auto-respuesta WhatsApp:',String(err.message).slice(0,150));
      try{await post('/api/wa-web/delivery',{message_id:answer.message_id,state:'auto_failed',error:String(err.message).slice(0,200)})}catch{}
    }
  }finally{inflight.delete(event_id)}
}
async function initialize(){
  if(starting)return;starting=true;
  client=new Client({authStrategy:new LocalAuth({clientId:'coriva-growthos',dataPath:'/app/.sessions'}),
     puppeteer:{headless:true,executablePath:process.env.PUPPETEER_EXECUTABLE_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-setuid-sandbox','--disable-dev-shm-usage']}});
  client.on('qr',async q=>{try{state.qr=await qr.toDataURL(q,{width:320,margin:2});setStatus('qr');}catch(err){state.last_error='Error QR';}});
  client.on('authenticated',()=>{state.qr=null;setStatus('authenticating')});
  client.on('ready',async()=>{state.qr=null;state.phone=client.info?.wid?.user||null;setStatus('ready');console.log('WhatsApp Web: sesión lista')});
  client.on('auth_failure',()=>{state.qr=null;state.phone=null;setStatus('error');state.last_error='Autenticación fallida'});
  client.on('disconnected',reason=>{state.qr=null;state.phone=null;setStatus('disconnected');state.last_error=String(reason).slice(0,90)});
  // Some WhatsApp builds emit only one of these events. Deduplication guards dual delivery.
  client.on('message',msg=>{handleMessage(msg,'message').catch(e=>console.error('Error message:',e.message))});
  client.on('message_create',msg=>{handleMessage(msg,'message_create').catch(e=>console.error('Error message_create:',e.message))});
  try{await client.initialize()}catch(e){state.last_error=String(e.message).slice(0,160);setStatus('error');console.error('Init falló:',state.last_error)}
}
async function readBody(req){
 return await new Promise((resolve,reject)=>{
  let b='';req.on('data',x=>{b+=x.toString();if(b.length>10000){reject(Error('payload too large'));req.destroy()}});
  req.on('end',()=>{try{resolve(JSON.parse(b||'{}'))}catch(err){reject(err)}});req.on('error',reject);
 });
}
function reply(res,status,obj){res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(obj));}
http.createServer(async(req,res)=>{
  if(req.headers['x-bridge-key']!==SECRET)return reply(res,401,{detail:'Unauthorized'});
  try{
    if(req.url==='/status'&&req.method==='GET')return reply(res,200,state);
    if(req.url==='/logout'&&req.method==='POST'){
      if(client){await client.logout();state.qr=null;state.phone=null;setStatus('disconnected');}
      return reply(res,200,{ok:true});
    }
    if(req.url==='/send'&&req.method==='POST'){
      const p=await readBody(req);
      if(state.status!=='ready')return reply(res,409,{detail:'WhatsApp no conectado'});
      if(!p.chat_id || !(/@(?:c\.us|lid)$/.test(p.chat_id)) || !p.text || p.text.length>1600 || !p.message_id)return reply(res,422,{detail:'invalid request'});
      // Only GrowthOS' authenticated internal API calls this endpoint; it verifies an existing inbound conversation.
      const sent=await client.sendMessage(p.chat_id,p.text,{sendSeen:false});
      return reply(res,200,{ok:true,external_id:sent?.id?._serialized||''});
    }
    return reply(res,404,{detail:'not found'});
  }catch(err){console.error('bridge API error:',err.message);reply(res,500,{detail:'bridge error'})}
}).listen(PORT,'0.0.0.0',()=>console.log('CORIVA bridge interno escuchando'));
initialize().catch(err=>{state.last_error=err.message;setStatus('error')});
