/* Model Hub: actual provider and model selection, secret keys stay only in the server .env */
async function modelHubPage(){
 const data=await api('/api/models/providers');
 const p=data.active.provider,mdl=data.active.model;
 return heading('Centro de modelos','Elige la IA de CORIVA','Cambia entre modelos locales y APIs comerciales para los nuevos trabajos de los agentes, sin reiniciar Docker.')+
 `<section class="panel"><div class="section-row"><h2>Motor en uso</h2><span class="pill good">${h(p)} · ${h(mdl)}</span></div><div class="grid cols2">${data.providers.map(x=>`<div class="item-card" style="margin:6px 0"><div><h3>${h(x.label)}</h3><p>${h(x.pricing)}</p>${pill(x.configured?'Configurable':'Faltan credenciales')}</div><button type="button" class="btn ghost small" data-mh-act="catalog" data-provider="${h(x.id)}" ${!x.configured?'disabled':''}>Ver modelos</button></div>`).join('')}</div><form id="model-hub-form"><div class="form-grid"><div class="field"><label>Proveedor</label><select name="provider" id="model-hub-provider">${data.providers.filter(x=>x.configured).map(x=>`<option value="${h(x.id)}" ${x.id===p?'selected':''}>${h(x.label)}</option>`).join('')}</select></div><div class="field"><label>Modelo (nombre exacto)</label><input name="model" id="model-hub-model" value="${h(mdl)}" required maxlength="140"></div></div><button type="submit" class="btn primary">Guardar modelo de los agentes</button></form><div id="model-hub-catalog" class="hint" style="margin-top:14px">Usa «Ver modelos» para consultar los instalados o disponibles. La API de OpenAI se factura aparte.</div></section>`;
}
$('#content').addEventListener('click',async e=>{
 const b=e.target.closest('[data-mh-act]');if(!b)return;
 b.disabled=true;try{
   const p=b.dataset.provider;
   if(b.dataset.mhAct==='choose')return;
   const r=await api('/api/models/catalog/'+p);
   const el=$('#model-hub-catalog');
   el.innerHTML=r.connected?`<b>${h(p)}:</b> ${r.models.length?r.models.map(m=>`<button type="button" class="btn ghost small" data-mh-act="choose" data-model="${h(m)}" data-provider="${h(p)}">${h(m)}</button>`).join(' '):'No se encontraron modelos.'}`:`No conectado: ${h(r.reason||'Verifica el proveedor')}`;
 }catch(err){toast('Model Hub: '+err.message)}finally{b.disabled=false}
});
$('#content').addEventListener('click',e=>{
 const b=e.target.closest('[data-mh-act="choose"]');if(!b)return;
 $('#model-hub-provider').value=b.dataset.provider;$('#model-hub-model').value=b.dataset.model;
});
$('#content').addEventListener('submit',async e=>{
 if(e.target.id!=='model-hub-form')return;
 e.preventDefault();const b=e.target.querySelector('button[type="submit"]');b.disabled=true;
 try{const p=Object.fromEntries(new FormData(e.target));await api('/api/models/selection',{method:'PUT',json:p});toast('Modelo actualizado');await render()}
 catch(err){toast(err.message)}finally{b.disabled=false}
});
