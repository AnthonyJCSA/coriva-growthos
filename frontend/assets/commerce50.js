/* GrowthOS 5.0: project-first operations. All monetary state comes from the API. */
const commerceStates={no_order:'Sin pedido',awaiting_payment:'Esperando pago',pending_verification:'Pendiente de verificar',approved:'Pago aprobado',rejected:'Pago rechazado',not_started:'No iniciada',pending:'Pendiente de entrega',delivered:'Entregado',queued:'Análisis en cola',consistent:'Datos coincidentes',observed:'Con observaciones',failed:'Análisis fallido',running:'Procesando',done:'Procesado',recorded:'Registrado'};
const commerceState=x=>commerceStates[x]||x||'No registrado';
const commerceMoney=x=>x===null||x===undefined?'No identificado':dinero(x);
const commerceProjectNotice=()=>heading('OPERACIÓN POR PROYECTO','Selecciona un proyecto','Los datos comerciales no se mezclan entre marcas.',btn('Mis proyectos','nav','projects','primary'));
const commerceBtn=(name,act,id='',extra='')=>`<button type="button" class="btn ghost small" data-commerce="${h(act)}" data-id="${h(id)}" ${extra}>${h(name)}</button>`;
async function director50Page(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();
 const base='/api/commerce50/projects/'+encodeURIComponent(p.id);const [d,runs]=await Promise.all([api(base+'/director'),api(base+'/director/runs')]);
 const cards=[['Prospectos',d.leads],['Pagos aprobados',commerceMoney(d.approved_total)],['Por verificar',commerceMoney(d.pending_total)],['Conversión histórica',d.conversion===null?'Sin datos':(d.conversion*100).toFixed(1)+'%']];
 return heading('CENTRO DE MANDO',p.name+' · Growth Director','Prioridades calculadas con pedidos y prospectos reales. El Director no autoriza gastos ni depósitos.',btn('CRM','nav','projectLeads')+btn('Pedidos','nav','commerceOrders','primary')+btn('Planificar y ejecutar agentes','nav','ops51','primary')+btn('Ciclos autónomos','nav','autonomous52')+btn('Entregables','nav','opsLibrary')+commerceBtn('Revisión rápida','directorRun'))+
 `<div class="grid cols4">${cards.map(([l,v])=>`<section class="panel stat"><div class="stat-label">${h(l)}</div><div class="stat-value">${h(v)}</div></section>`).join('')}</div><div class="grid cols2" style="margin-top:16px"><section class="panel"><h2>Prioridades operativas</h2>${d.actions.map(a=>`<div class="kpi-inline"><span>${h(a.title)} · ${h(a.count)}</span>${btn('Revisar','nav','commerceOrders')}</div>`).join('')||empty('Sin tareas financieras pendientes')}<p class="mini">No se envía seguimiento promocional sin autorización.</p></section><section class="panel"><h2>Pipeline financiero</h2>${Object.entries(d.states).map(([s,n])=>`<div class="kpi-inline"><span>${h(commerceState(s))}</span><b>${h(n)}</b></div>`).join('')}<div class="kpi-inline"><span>Entregas pendientes</span><b>${h(d.delivery_pending)}</b></div></section></div><section class="panel" style="margin-top:16px"><h2>Eventos comerciales</h2>${d.events.map(e=>`<div class="kpi-inline"><span>${h(e.kind)}</span><span>${pill(commerceState(e.state))} · ${h(e.created_at)}</span></div>`).join('')||empty('Sin eventos registrados')}<p class="mini">Métricas acumuladas del proyecto; el estado financiero se deriva de pedidos aprobados, no de estimaciones del LLM.</p></section><section class="panel" style="margin-top:16px"><h2>Revisiones del Director</h2>${runs.map(r=>`<div class="v3-card"><b>${h(r.objective)}</b><p>${h(r.recommendation)}</p><p class="mini">${h(r.provider)} · ${h(r.model)} · ${h(r.created_at)} · Recomendación, no ejecución</p></div>`).join('')||empty('Sin revisiones todavía')}</section>`;
}
async function commerceCRMPage(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();
 const leads=await api('/api/projects/'+encodeURIComponent(p.id)+'/leads');cache.leads=leads;
 const counts={};for(const l of leads)counts[l.payment_status]=(counts[l.payment_status]||0)+1;
 return heading('CRM COMERCIAL',p.name+' · Leads','Estado comercial, último pedido, ingresos aprobados y entrega. Un lead puede tener más de un pedido.',btn('Nuevo prospecto','lead-new','','primary')+btn('Exportar CSV','leads-export')+btn('Pedidos','nav','commerceOrders'))+
 `<div class="grid cols4">${Object.entries(counts).map(([s,n])=>`<section class="panel stat"><div class="stat-label">${h(commerceState(s))}</div><div class="stat-value">${h(n)}</div></section>`).join('')}</div><section class="panel" style="margin-top:16px"><h2>Prospectos</h2>${leads.length?`<div class="tbl-wrap"><table><thead><tr><th>Prospecto</th><th>Etapa</th><th>Último pedido</th><th>Pago</th><th>Total aprobado</th><th>Entrega</th><th>Acciones</th></tr></thead><tbody>${leads.map(l=>`<tr><td><b>${h(l.name||'Sin nombre')}</b><div class="mini">${h(l.company||l.source||'')}</div></td><td>${pill(l.status)}</td><td>${h(commerceMoney(l.order_amount))}</td><td>${pill(commerceState(l.payment_status))}</td><td>${h(commerceMoney(l.paid_total))}</td><td>${pill(commerceState(l.delivery_status))}</td><td>${commerceBtn('Ficha','lead',l.id)} ${btn('Editar','lead-edit',l.id)}</td></tr>`).join('')}</tbody></table></div>`:empty('No hay prospectos asociados')}</section>`;
}
function receiptFactsHTML(r){
 const f=r.facts;if(!f)return `<p class="mini">Resultado previo: ${h(r.analysis)}</p>`;
 const items=[['Monto esperado',commerceMoney(f.expected_amount)],['Monto extraído',commerceMoney(f.extracted_amount)],['Diferencia',commerceMoney(f.difference)],['Moneda',f.currency],['Fecha',f.transaction_date],['Hora',f.transaction_time],['Banco',f.bank_name],['Operación',f.operation],['Beneficiario',f.beneficiary],['Monto coincide',f.amount_match===null?'Desconocido':f.amount_match?'Sí':'No'],['Beneficiario coincide',f.beneficiary_match===null?'Desconocido':f.beneficiary_match?'Sí':'No'],['Duplicado',f.duplicate?'Sí':'No detectado'],['Motor',f.provider+' '+f.model]];
 return `<div class="v3-card" style="padding:12px;margin-top:8px"><b>Comprobante</b> ${pill(commerceState(f.status))}<div class="grid cols2">${items.map(([l,v])=>`<div class="kpi-inline"><span class="mini">${h(l)}</span><b>${h(v??'No identificado')}</b></div>`).join('')}</div>${f.flags.length?`<p class="notice">${h(f.flags.join(' · ').replaceAll('_',' '))}</p>`:'<p class="mini">Coincidencias documentales no acreditan abono bancario.</p>'}${commerceBtn('Ver imagen original','receipt',r.id)}</div>`;
}
function orderHTML(o,withActions=true){
 return `<section class="panel" style="margin-top:12px"><div class="section-row"><h3>${h(o.customer||'Pedido')} · ${h(commerceMoney(o.amount))}</h3>${pill(commerceState(o.status))}</div><p class="mini">${h(o.id)} · ${h(o.created_at)} · Entrega: ${h(commerceState(o.delivery_status))}</p>${o.verified_by?`<p class="mini">Decidido por ${h(o.verified_by)} · ${h(o.decided_at||'')}</p>`:''}${o.bank_reference?`<p class="mini">Referencia confirmada: ${h(o.bank_reference)}</p>`:''}${o.note?`<p>${h(o.note)}</p>`:''}${o.receipts.map(receiptFactsHTML).join('')||'<p class="mini">Sin imagen adjunta.</p>'}${withActions&&o.status==='pending_verification'?`<div class="btnbar">${commerceBtn('Aprobar depósito','approve',o.id)}${commerceBtn('Rechazar','reject',o.id)}</div>`:''}${withActions&&o.status==='approved'&&o.delivery_status!=='delivered'?`<div class="btnbar">${commerceBtn('Registrar entrega real','deliver',o.id)}</div>`:''}</section>`;
}
async function commerceOrdersPage(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();
 const path='/api/payments41/projects/'+encodeURIComponent(p.id);const rows=await api(path+'/orders');cache.commerceOrders=rows;
 return heading('VENTAS Y PAGOS',p.name+' · Pedidos','El análisis documental no confirma depósitos. Aprobación y entrega requieren credencial individual.',`<button class="btn ghost small" data-project-action="paymentConfig" data-id="${h(p.id)}">Configurar QR</button>`+btn('Operadores','nav','commerceConfig'))+`<section class="panel"><label for="commerce-filter">Filtrar estado</label><select id="commerce-filter"><option value="">Todos</option>${['awaiting_payment','pending_verification','approved','rejected'].map(s=>`<option value="${s}">${h(commerceState(s))}</option>`).join('')}</select></section><div id="commerce-orders">${rows.map(o=>`<div data-payment-state="${h(o.status)}">${orderHTML(o)}</div>`).join('')||empty('Sin pedidos registrados')}</div>`;
}
async function commerceConfigPage(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();
 const operators=await api('/api/commerce50/projects/'+encodeURIComponent(p.id)+'/operators');
 return heading('SEGURIDAD INTERNA',p.name+' · Operadores','La clave administrativa global permite acceder a la consola. Las operaciones financieras exigen además una credencial individual del proyecto.')+`<section class="panel"><h2>Operadores registrados</h2>${operators.map(o=>`<div class="kpi-inline"><span>${h(o.name)} · ${h(o.role)}</span>${pill(o.active?'activo':'revocado')}</div>`).join('')||empty('Sin operadores','Crea uno mediante la CLI local después de instalar la versión.') }<p class="mini">Roles: finance (aprobar/rechazar), delivery (registrar entrega), supervisor (ambas). No compartas las credenciales.</p><pre style="white-space:pre-wrap">docker compose exec api python -m app.operator50 create --project ${h(p.id)} --name "Operador CORIVA" --role supervisor</pre></section>`;
}
async function commerceAIPage(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();
 return heading('AI STUDIO',p.name+' · Agentes','Configura el motor de ventas y prueba respuestas sin enviar WhatsApp.',btn('Model Hub','nav','modelHub'))+`<section class="panel"><h2>Agente comercial</h2><div class="btnbar"><button class="btn primary small" data-project-action="agent41" data-id="${h(p.id)}">Configurar agente</button><button class="btn ghost small" data-project-action="simulate41" data-id="${h(p.id)}">Playground</button></div><h2 style="margin-top:16px">Agente documental</h2><p>OCR local Tesseract. OpenAI visual opcional configurado en pagos del proyecto. Validaciones financieras mediante reglas.</p><button class="btn ghost small" data-project-action="paymentConfig" data-id="${h(p.id)}">Configuración documental y QR</button></section>`;
}
async function commerceAutomationPage(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();const d=await api('/api/commerce50/projects/'+encodeURIComponent(p.id)+'/director');
 return heading('AUTOMATIZACIONES',p.name+' · Eventos y tareas','Los comprobantes se procesan en el Worker; las decisiones financieras son humanas.',btn('Director','nav','director50')+btn('Ciclos recurrentes','nav','autonomous52','primary'))+`<section class="panel"><h2>Eventos recientes</h2>${d.events.map(e=>`<div class="kpi-inline"><span>${h(e.kind)} · ${h(e.created_at)}</span>${pill(commerceState(e.state))}</div>`).join('')||empty('Sin eventos')}</section>`;
}
async function commerceMarketingPage(){
 const p=await selectedProject();if(!p)return commerceProjectNotice();const d=await api('/api/commerce50/projects/'+encodeURIComponent(p.id)+'/director');
 return heading('MARKETING Y ANALÍTICA',p.name+' · Rendimiento','Indicadores comerciales reales. Las herramientas de marketing antiguas aún no tienen aislamiento integral y permanecen en la vista global.',btn('Director','nav','director50'))+`<div class="grid cols2"><section class="panel stat"><div class="stat-label">Prospectos</div><div class="stat-value">${h(d.leads)}</div></section><section class="panel stat"><div class="stat-label">Ingresos aprobados</div><div class="stat-value">${h(commerceMoney(d.approved_total))}</div></section></div>`;
}
const legacyGlobalPages=new Set(['copilot','approvals','knowledge','autopilot','growthStudio','overview','agents','campaigns','creatives','video','meetings','analytics','settings','audit']);
function commerceLegacyNotice(){return heading('HERRAMIENTAS HEREDADAS','Vista global necesaria','Este módulo antiguo no garantiza aislamiento por proyecto. Cambia explícitamente a vista global para conservar los datos y evitar mezclarlos.',commerceBtn('Ir a vista global','global'));}
document.addEventListener('change',e=>{if(e.target.id==='commerce-filter'){for(const row of document.querySelectorAll('[data-payment-state]'))row.hidden=!!e.target.value&&row.dataset.paymentState!==e.target.value;}});
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-commerce]');if(!b)return;const act=b.dataset.commerce,id=b.dataset.id;
 try{
 if(act==='global'){sessionStorage.removeItem(PROJECT_KEY);return render()}
 const p=await selectedProject();if(!p)throw Error('Selecciona un proyecto');const root='/api/payments41/projects/'+encodeURIComponent(p.id),croot='/api/commerce50/projects/'+encodeURIComponent(p.id);
 if(act==='directorRun'){
   modal('Ejecutar Director por proyecto',simpleForm(area('objective','Objetivo','Revisar prioridades comerciales')+`<label><input type="checkbox" name="use_ai"> Generar recomendación con modelo configurado (solo indicadores agregados, sin comprobantes ni datos de clientes)</label>`,'Ejecutar revisión'),async(v,f)=>{const r=await api(croot+'/director/run',{method:'POST',json:{objective:v.objective,use_ai:f.elements.use_ai.checked}});toast(r.provider_error?'Revisión por reglas; IA no disponible':'Revisión registrada');});return;
 }
 if(act==='lead'){
   const lead=await api(croot+'/leads/'+encodeURIComponent(id));
   const host=document.querySelector('#modal-body');host.innerHTML=`<h2>${h(lead.name||'Lead')}</h2><p>Etapa: ${h(lead.status)} · ${h(commerceState(lead.payment_status))}</p><p>${h(lead.email||'Sin correo')} · ${h(lead.phone||'Sin teléfono')}</p><p>Total aprobado: ${h(commerceMoney(lead.paid_total))}</p><h3>Historial de pedidos</h3>${lead.orders.map(o=>orderHTML(o,false)).join('')||empty('Sin pedidos')}<h3 style="margin-top:12px">Últimos mensajes del proyecto</h3>${lead.messages.map(m=>`<div class="v3-card" style="padding:8px"><b>${m.direction==='in'?'Cliente':'CORIVA'}</b> ${pill(m.state)} <span class="mini">${h(m.created_at)}</span><p>${h(m.body)}</p></div>`).join('')||empty('Sin conversaciones')}`;if(!document.querySelector('#modal').open)document.querySelector('#modal').showModal();return;
 }
 if(act==='receipt'){
   const res=await api(root+'/receipts/'+encodeURIComponent(id));const blob=await res.blob();const url=URL.createObjectURL(blob);const host=document.querySelector('#modal-body');host.replaceChildren();const img=document.createElement('img');img.alt='Comprobante original';img.style.maxWidth='100%';img.style.maxHeight='70vh';img.src=url;img.onload=()=>URL.revokeObjectURL(url);img.onerror=()=>URL.revokeObjectURL(url);host.append(img);if(!document.querySelector('#modal').open)document.querySelector('#modal').showModal();return;
 }
 if(['approve','reject','deliver'].includes(act)){
   const order=cache.commerceOrders?.find(o=>o.id===id);if(!order)throw Error('Actualiza la bandeja de pedidos');
   let fields=`<div class="field span2"><label>Credencial individual de operador</label><input name="operator" type="password" autocomplete="off" required></div>`;
   if(act==='approve')fields+=`<div class="field span2"><label><input type="checkbox" name="checked" required> He verificado el abono REAL en la cuenta bancaria de CORIVA.</label></div>`+field('amount','Importe real abonado',order.amount,'text')+field('reference','Referencia bancaria real')+area('note','Justificación (obligatoria si hay discrepancias)');
   if(act==='reject')fields+=area('note','Motivo de rechazo');if(act==='deliver')fields+=area('evidence','Evidencia de entrega efectivamente realizada (sin claves)');
   modal(act==='approve'?'Aprobar depósito real':act==='reject'?'Rechazar pedido':'Registrar entrega manual',simpleForm(fields,'Confirmar decisión'),async(v,f)=>{
      const headers={'X-Operator-Token':v.operator};if(act==='deliver')await api(croot+'/orders/'+encodeURIComponent(id)+'/deliver',{method:'POST',headers,json:{evidence:v.evidence}});
      else await api(root+'/orders/'+encodeURIComponent(id)+'/decision',{method:'POST',headers,json:{decision:act,bank_checked:!!f.elements.checked?.checked,amount:v.amount||'',bank_reference:v.reference||'',note:v.note||''}});
      toast('Decisión registrada.');
   });return;
 }
 }catch(err){toast(err.message)}
});
