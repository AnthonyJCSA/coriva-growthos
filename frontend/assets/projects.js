/* CORIVA GrowthOS — Project Manager 4.0 / internal administrator only.
   Every action calls a secured API; never trusts a selected project as auth. */
const PROJECT_KEY='growthos_active_project';
let projectFilter=()=>sessionStorage.getItem(PROJECT_KEY)||'';
async function selectedProject(){
 const id=projectFilter();if(!id)return null;
 try{return await api('/api/projects/'+encodeURIComponent(id));}
 catch(err){if(err.message.includes('404'))sessionStorage.removeItem(PROJECT_KEY);return null;}
}
async function projectsPage(){
 const all=await api('/api/projects');let active=all.find(p=>p.id===projectFilter());
 let stats=active?await api('/api/projects/'+encodeURIComponent(active.id)+'/summary'):null;
 let knowledge=active?await api('/api/projects/'+encodeURIComponent(active.id)+'/knowledge'):[];
 const option=all.map(p=>`<option value="${h(p.id)}" ${p.id===active?.id?'selected':''}>${h(p.name)}</option>`).join('');
 const nav=heading('OPERACIÓN MULTIPROYECTO','Mis proyectos',
 'Crea un proyecto con información básica y configura conocimiento, WhatsApp y CRM cuando lo necesites.',
 '<button class="btn primary small" data-project-action="new">+ Nuevo proyecto</button>');
 const cards=`<section class="panel"><div class="section-row"><h2>Proyectos registrados</h2><span class="pill">${all.length} proyectos</span></div><div class="grid cols2">${all.map(p=>`<div class="v3-card" style="border:1px solid ${p.id===active?.id?'#7862dd':'#344360'};padding:18px;border-radius:12px">
 <div class="section-row"><strong>${h(p.name)}</strong><span class="pill">${h(p.status)}</span></div>
 <p class="mini">${h(p.company_name)}</p><p>${h(p.product?.description||p.description||'Sin descripción comercial')}</p>
 <p class="mini">Producto: ${h(p.product?.name||'No encontrado')} · ${p.origin==='legacy'?'Existente, conservado':'Creado en GrowthOS'}</p>
 <button type="button" class="btn ${active?.id===p.id?'ghost':'primary'} small" data-project-action="select" data-id="${h(p.id)}">${p.id===active?.id?'Seleccionado':'Seleccionar proyecto'}</button>
 </div>`).join('')||empty('Sin proyectos','Crea uno sin modificar TradeOS ni el CRM anterior.')}</div></section>`;
 let detail='';
 if(active){
  detail=`<section class="panel" style="margin-top:16px"><div class="section-row"><h2>${h(active.name)} · Configuración</h2><span class="pill">${h(active.status)}</span></div>
 <p class="mini">Empresa responsable: <b>${h(active.company_name)}</b> · Producto: <b>${h(active.product?.name||'')}</b></p>
 <div class="grid cols4" style="margin-top:14px">${[['Prospectos',stats.leads],['Conversaciones',stats.chats],['Conocimiento aprobado',stats.approved_knowledge],['WhatsApp',stats.whatsapp_selected?'Seleccionado':'No asignado']].map(([a,b])=>`<div class="v3-card"><span class="mini">${h(a)}</span><h3>${h(String(b))}</h3></div>`).join('')}</div>
 <div class="btnbar" style="margin-top:15px">
 <button class="btn ghost small" data-project-action="edit" data-id="${h(active.id)}">Editar datos</button>
 <button class="btn primary small" data-project-action="agent41" data-id="${h(active.id)}">Configurar agente IA 4.1</button>
 <button class="btn ghost small" data-project-action="simulate41" data-id="${h(active.id)}">Probar agente (sin WhatsApp)</button>
 <button class="btn ghost small" data-project-action="paymentConfig" data-id="${h(active.id)}">Configurar pagos QR</button>
 <button class="btn primary small" data-project-action="paymentOrders" data-id="${h(active.id)}">Bandeja de pedidos</button>
 ${!stats.whatsapp_selected?`<button class="btn primary small" data-project-action="whatsapp" data-id="${h(active.id)}">Elegir para WhatsApp</button>`:''}
 <button class="btn ghost small" data-project-action="knowledge" data-id="${h(active.id)}">Agregar conocimiento</button>
 <button class="btn ghost small" data-project-action="leads" data-id="${h(active.id)}">Ver prospectos</button>
 ${active.status==='draft'?`<button class="btn ghost small" data-project-action="activate" data-id="${h(active.id)}">Marcar activo</button>`:''}
 </div><p class="mini">${h(stats.caution)}</p></section>`;
  detail+=`<section class="panel" style="margin-top:16px"><h2>Conocimiento del proyecto</h2>
   ${knowledge.length?knowledge.map(k=>`<div class="kpi-inline"><span>${h(k.title)}</span><span>${pill(k.status)} ${k.status!=='approved'?`<button class="btn ghost small" data-project-action="approve" data-id="${h(k.id)}">Aprobar</button>`:''}</span></div>`).join(''):empty('No hay documentos asignados','Vincula una ficha aprobada o añade información exclusiva del proyecto.')}
   <div class="btnbar"><button class="btn ghost small" data-project-action="attach">Vincular documento existente</button><button class="btn ghost small" data-project-action="knowledge">Nuevo documento</button></div>
  </section>`;
  detail+=`<div class="notice" style="margin-top:16px">Seguridad: este es un administrador interno con una clave compartida. El contexto del proyecto filtra sus vistas de CRM, conocimiento y WhatsApp; los módulos heredados pueden seguir mostrando información global. No habilites acceso a clientes externos ni difusión masiva desde esta versión.</div>`;
 }
 return nav+cards+detail;
}
async function projectHeader(){
 const host=document.querySelector('.top-actions');if(!host)return;
 let control=document.querySelector('#growthos-project-context');
 if(!control){control=document.createElement('div');control.id='growthos-project-context';control.style.cssText='display:flex;align-items:center;gap:6px;max-width:290px';host.prepend(control)}
 try{
 const items=await api('/api/projects');
 const selected=projectFilter();
 control.innerHTML=`<label for="growthos-project-switch" class="mini">Proyecto:</label><select id="growthos-project-switch" aria-label="Proyecto activo" style="max-width:155px;padding:6px;background:#18213a;color:#fff;border:1px solid #465075;border-radius:8px"><option value="">Vista global</option>${items.map(p=>`<option value="${h(p.id)}" ${p.id===selected?'selected':''}>${h(p.name)}</option>`).join('')}</select>`;
 }catch(e){control.textContent='Proyecto: no disponible'}
}
async function projectLeadsPage(){
 const project=await selectedProject();if(!project)return projectsPage();
 const leads=await api('/api/projects/'+encodeURIComponent(project.id)+'/leads');
 return heading('CRM por proyecto',project.name+' · Prospectos','Solo contactos asociados a este proyecto. Los historiales sin asignación permanecen en la vista global.',
 '<button class="btn ghost small" data-project-action="projects">Volver a Mis proyectos</button>'+`<button class="btn primary small" data-project-action="paymentOrders" data-id="${h(project.id)}">Bandeja de pedidos</button>`)+
 `<section class="panel"><div class="section-row"><h2>Prospectos vinculados</h2>${pill(leads.length+' contactos')}</div>`+
 (leads.length?`<div class="tbl-wrap"><table><thead><tr><th>Nombre</th><th>Empresa</th><th>Origen</th><th>Estado</th></tr></thead><tbody>${leads.map(l=>`<tr><td>${h(l.name||'Sin nombre')}</td><td>${h(l.company||'—')}</td><td>${h(l.source||'—')}</td><td>${pill(l.status)}</td></tr>`).join('')}</tbody></table></div>`:empty('Aún no hay prospectos asignados'))+'</section>';
}
document.addEventListener('change',async e=>{
 if(e.target?.id==='growthos-project-switch'){
  if(e.target.value)sessionStorage.setItem(PROJECT_KEY,e.target.value);else sessionStorage.removeItem(PROJECT_KEY);
  if(typeof v3Product!=='undefined'&&e.target.value){
   try{const p=await api('/api/projects/'+encodeURIComponent(e.target.value));v3Product=p.product_id;sessionStorage.setItem('growthos_v3_product',v3Product)}catch{}
  }
  await render();
 }
});
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-project-action]');if(!b)return;
 const act=b.dataset.projectAction,id=b.dataset.id||projectFilter();
 b.disabled=true;
 try{
  if(act==='projects'){page='projects';return await render()}
  if(act==='new'){
   modal('Crear proyecto — dos datos de empresa y producto',simpleForm(
    field('company_name','Empresa responsable','CORIVA PERÚ S.A.C.')+
    field('name','Nombre del proyecto / marca')+
    field('product_name','Producto principal')+
    area('description','¿Qué producto o servicio ofreces?')+
    field('price_pen','Precio referencial (S/)','', 'number'),
    'Crear proyecto'),async values=>{
      const payload={company_name:values.company_name,name:values.name,product_name:values.product_name,
        description:values.description,includes_igv:true};
      if(values.price_pen!=='')payload.price_pen=values.price_pen;
      const p=await api('/api/projects',{method:'POST',json:payload});
      sessionStorage.setItem(PROJECT_KEY,p.id);
      if(typeof v3Product!=='undefined'){v3Product=p.product_id;sessionStorage.setItem('growthos_v3_product',p.product_id)}
      toast('Proyecto creado en borrador. Agrega conocimiento y configura WhatsApp por separado.');
    });return;
  }
  if(act==='select'){
   sessionStorage.setItem(PROJECT_KEY,id);const p=await api('/api/projects/'+encodeURIComponent(id));
   if(typeof v3Product!=='undefined'){v3Product=p.product_id;sessionStorage.setItem('growthos_v3_product',p.product_id)}
   page='projects';return await render();
  }
  if(act==='leads'){page='projectLeads';return await render()}
  if(act==='paymentConfig'){
   const path='/api/payments41/projects/'+encodeURIComponent(id),cfg=await api(path+'/config');
   modal('Pagos autorizados por proyecto',simpleForm(`<p class="mini">El QR se envía como imagen en WhatsApp. La aprobación es siempre humana. PNG, JPEG o WEBP hasta 2 MiB.</p><div class="field"><label>Enviar QR automáticamente al solicitar pago</label><select name="enabled"><option value="false" ${!cfg.enabled?'selected':''}>Desactivado</option><option value="true" ${cfg.enabled?'selected':''}>Activado</option></select></div>`+field('beneficiary','Beneficiario verificado en el banco',cfg.beneficiary)+`<div class="field"><label>Imagen QR ${cfg.has_qr?'(ya configurada; subir otra solo para reemplazar)':''}</label><input name="qr" type="file" accept="image/png,image/jpeg,image/webp"></div><div class="field"><label>Análisis visual OpenAI (envía imagen del comprobante a proveedor externo; requiere informar al cliente)</label><select name="vision"><option value="false" ${!cfg.vision?'selected':''}>Desactivado</option><option value="true" ${cfg.vision?'selected':''}>Activado</option></select></div><label><input name="confirm" type="checkbox" required> He verificado el QR, el beneficiario y la autorización para tratar comprobantes.</label>`,'Guardar pagos'),async(v,f)=>{
    const file=f.elements.qr.files[0];let image_b64=null;
    if(file){if(file.size>2097152)throw Error('Máximo 2 MiB');image_b64=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=reject;reader.readAsDataURL(file)})}
    await api(path+'/config',{method:'PUT',json:{enabled:v.enabled==='true',beneficiary:v.beneficiary,vision:v.vision==='true',confirm:f.elements.confirm.checked,image_b64}});toast('Configuración de pagos guardada');});return;
  }
  if(act==='paymentOrders'){
   const path='/api/payments41/projects/'+encodeURIComponent(id);const items=await api(path+'/orders');
   const states={awaiting_payment:'Esperando pago',pending_verification:'Pendiente de verificar',approved:'Aprobado',rejected:'Rechazado'};
   const host=document.querySelector('#modal-body'),dialog=document.querySelector('#modal');
   host.innerHTML=`<h2>Bandeja de pedidos · CRM</h2><p class="mini">Revisa el abono real en Interbank antes de aprobar. Ninguna imagen confirma un pago.</p>${items.map(o=>`<section class="v3-card" style="margin-top:10px;padding:12px"><strong>${h(o.customer)} · S/${h(o.amount)}</strong> ${pill(states[o.status]||o.status)}<p class="mini">Pedido: ${h(o.id)} · ${h(o.created_at)}</p>${o.receipts.map(r=>`<p class="mini" style="white-space:pre-wrap">${h(r.analysis)}</p><button type="button" class="btn ghost small" data-payment-receipt="${h(r.id)}">Ver comprobante</button>`).join('')||'<p class="mini">Sin imagen adjunta.</p>'}${o.status==='pending_verification'?`<div class="btnbar"><button class="btn primary small" data-payment-decision="approve" data-order="${h(o.id)}">Aprobar depósito</button><button class="btn ghost small" data-payment-decision="reject" data-order="${h(o.id)}">Rechazar</button></div>`:''}${o.bank_reference?`<p class="mini">Operación validada: ${h(o.bank_reference)}</p>`:''}</section>`).join('')||'<p>Sin pedidos registrados.</p>'}<div id="payment-proof" style="margin-top:12px"></div>`;
   if(!dialog.open)dialog.showModal();
   host.querySelectorAll('[data-payment-receipt]').forEach(btn=>btn.onclick=async()=>{try{const r=await api(path+'/receipts/'+encodeURIComponent(btn.dataset.paymentReceipt));const blob=await r.blob();const reader=new FileReader();reader.onload=()=>{const proof=host.querySelector('#payment-proof');proof.replaceChildren();const img=document.createElement('img');img.alt='Comprobante para revisión manual';img.style.maxWidth='100%';img.style.maxHeight='65vh';img.src=String(reader.result);proof.append(img);proof.scrollIntoView({block:'nearest'})};reader.readAsDataURL(blob)}catch(err){toast(err.message)}});
   host.querySelectorAll('[data-payment-decision]').forEach(btn=>btn.onclick=async()=>{const decision=btn.dataset.paymentDecision,o=items.find(x=>x.id===btn.dataset.order);if(!o)return;const payload={decision};if(decision==='approve'){if(!confirm('Confirma que verificaste el abono real en la cuenta bancaria de CORIVA.'))return;payload.bank_checked=true;payload.amount=prompt('Monto exacto abonado en soles:',o.amount)||'';payload.bank_reference=prompt('Referencia bancaria real, no solo la del comprobante:')||'';if(!payload.amount||!payload.bank_reference)return;}else{payload.note=prompt('Motivo del rechazo:')||'';if(!payload.note)return;}btn.disabled=true;try{await api(path+'/orders/'+encodeURIComponent(o.id)+'/decision',{method:'POST',json:payload});toast('Pedido actualizado. Entrega manual.');dialog.close();await render()}catch(err){toast(err.message)}finally{btn.disabled=false}});return;
  }
  if(act==='agent41'){
   const path='/api/agent41/projects/'+encodeURIComponent(id)+'/config', cfg=await api(path);
   const providers=['inherited','openai','ollama','compatible'];
   modal('Agent Studio 4.1',simpleForm(`<div class="field"><label>Motor generativo</label><select name="enabled"><option value="false" ${!cfg.enabled?'selected':''}>Desactivado</option><option value="true" ${cfg.enabled?'selected':''}>Activado</option></select></div><div class="field"><label>Proveedor</label><select name="provider">${providers.map(x=>`<option value="${h(x)}" ${x===cfg.provider?'selected':''}>${h(x)}</option>`).join('')}</select></div>`+field('model','Modelo (vacío: predeterminado)',cfg.model)+field('aliases','Alias separados por comas',cfg.aliases)+area('instructions','Instrucciones comerciales (sin secretos)',cfg.instructions)+area('approved_terms','Condiciones verificadas (opcional)',cfg.approved_terms),'Guardar'),async v=>{
    await api(path,{method:'PUT',json:{...v,enabled:v.enabled==='true'}});toast('Configuración guardada. Simula antes de activar WhatsApp.');});return;
  }
  if(act==='simulate41'){
   const cfg=await api('/api/agent41/projects/'+encodeURIComponent(id)+'/config');
   const path='/api/agent41/projects/'+encodeURIComponent(id)+'/simulate';
   const providers=['inherited','openai','ollama','compatible'];
   const dialog=document.querySelector('#modal'),host=document.querySelector('#modal-body');
   host.innerHTML=`<h2>AI Playground 4.1</h2><p class="mini">Sin envío real ni escritura CRM. El proveedor puede generar consumo facturable.</p><form id="agent41-sim"><div class="field"><label>Proveedor</label><select name="provider">${providers.map(x=>`<option value="${h(x)}" ${x===cfg.provider?'selected':''}>${h(x)}</option>`).join('')}</select></div>${field('model','Modelo (opcional)',cfg.model)}${area('message','Mensaje del cliente','Hola, quiero información de MicroLab Free')}<button type="submit" class="btn primary">Simular</button> <button type="button" id="agent41-reset" class="btn ghost">Limpiar historial</button></form><div id="agent41-result" aria-live="polite" style="white-space:pre-wrap;margin-top:12px"></div>`;
   if(!dialog.open)dialog.showModal();
   const form=host.querySelector('#agent41-sim'), output=host.querySelector('#agent41-result');let history=[];
   host.querySelector('#agent41-reset').onclick=()=>{history=[];output.textContent='Historial limpio.'};
   form.onsubmit=async ev=>{ev.preventDefault();const btn=form.querySelector('[type=submit]');btn.disabled=true;try{
     const v=formValues(form);const result=await api(path,{method:'POST',json:{message:v.message,provider:v.provider,model:v.model,history:history.slice(-10)}});
     const entry='Cliente: '+v.message+'\nAgente: '+(result.answer||'Revisión requerida: '+result.issues.join(', '))+'\nMotor: '+result.provider+' · '+result.model+' · '+(result.intent||'')+'\nFuentes: '+result.sources.map(s=>s.title).join(' | ')+'\nLatencia: '+(result.latency_ms??'—')+' ms'+(result.provider_error?' · '+result.provider_error:'');
     output.textContent+=(output.textContent?'\n\n':'')+entry;
     if(result.answer){history.push({role:'user',text:v.message},{role:'assistant',text:result.answer});form.elements.message.value='';}
   }catch(err){output.textContent='Error: '+err.message}finally{btn.disabled=false}};return;
  }
  if(act==='edit'){
   const p=await api('/api/projects/'+encodeURIComponent(id));
   modal('Editar información básica',simpleForm(field('company_name','Empresa responsable',p.company_name)+field('name','Proyecto',p.name)+area('description','Descripción',p.description),'Guardar'),async v=>{await api('/api/projects/'+encodeURIComponent(id),{method:'PATCH',json:v});toast('Cambios guardados')});return;
  }
  if(act==='activate'){
   if(!confirm('¿Marcar activo? Esto NO activa WhatsApp ni publica campañas.'))return;
   await api('/api/projects/'+encodeURIComponent(id)+'/status',{method:'PUT',json:{status:'active'}});return await render();
  }
  if(act==='whatsapp'){
   if(!confirm('¿Seleccionar este proyecto para conversaciones NUEVAS de WhatsApp? El agente se pausará para revisión; los chats anteriores no cambian.'))return;
   await api('/api/projects/'+encodeURIComponent(id)+'/whatsapp/select',{method:'PUT',json:{confirm:true}});
   toast('Contexto guardado; respuestas automáticas desactivadas hasta aprobación.');return await render();
  }
  if(act==='knowledge'){
   modal('Añadir conocimiento del proyecto',simpleForm(field('title','Título (incluye el nombre del producto)')+area('body','Información verificada que el agente podrá usar una vez aprobada'),'Guardar borrador'),async data=>{await api('/api/projects/'+encodeURIComponent(id)+'/knowledge',{method:'POST',json:data});toast('Guardado como borrador; requiere aprobación');});return;
  }
  if(act==='attach'){
   const choices=await api('/api/projects/'+encodeURIComponent(id)+'/knowledge/available');
   if(!choices.length)throw Error('No hay documentos libres para vincular');
   const options=choices.map(k=>`<option value="${h(k.id)}">${h(k.title)} (${h(k.status)})</option>`).join('');
   modal('Vincular conocimiento ya existente',`<form id="modal-form"><div class="field"><label>Documento</label><select name="knowledge_id">${options}</select></div><div class="form-actions"><button type="submit" class="btn primary">Vincular</button></div></form>`,
    async data=>{await api('/api/projects/'+encodeURIComponent(id)+'/knowledge/attach',{method:'POST',json:data});toast('Documento asociado a este proyecto');});return;
  }
  if(act==='approve'){
   if(!confirm('Confirma que verificaste el contenido y su autorización para atender clientes. ¿Aprobar?'))return;
   await api('/api/projects/'+encodeURIComponent(projectFilter())+'/knowledge/'+encodeURIComponent(id)+'/approve',{method:'PUT'});return await render();
  }
 }catch(err){toast('Proyectos: '+err.message)}finally{b.disabled=false}
});
