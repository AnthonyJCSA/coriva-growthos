/* CORIVA GrowthOS 3.2 - private WhatsApp inbox + sales intelligence. */
let waSelectedChat=null;
function waTag(text){return `<span class="pill">${h(text)}</span>`}
function waName(c){const name=String(c.display_name||'').trim();return /[A-Za-zÁ-ú]{3}/.test(name)?name:(c.phone||'Contacto sin nombre verificado')}
function waBool(v){return v?'<span class="pill good">Sí</span>':'<span class="pill">No</span>'}
function waSalesView(s,calendarAutomatic=false){
 if(!s)return '';
 const lead=s.lead||{},facts=s.facts||{},ops=s.opportunities||[],pending=s.reviews||[];
 if(/microlab/i.test(s.product_name||'')||s.financial){const f=s.financial;return `<div class="panel" style="margin:10px 0 16px;border:1px solid #564b90"><h3>${h(s.product_name||'Proyecto')} · Ficha comercial</h3><p>Prospecto: ${h(lead.name||'Sin nombre')} · ${h(lead.status||'nuevo')}</p><p>Precio de catálogo: ${h(s.catalog_price||'Por confirmar')}</p><div class="notice"><b>Pago:</b> ${h(f?commerceState(f.status):'Sin pedido')} · <b>Pedido:</b> ${h(f?commerceMoney(f.amount):'—')} · <b>Entrega:</b> ${h(f?commerceState(f.delivery_status):'No iniciada')}<p class="mini">Comprobantes: ${h(f?.receipt_count||0)}. La aprobación bancaria es humana.</p></div><button type="button" class="btn ghost small" data-project-action="paymentOrders" data-id="${h(s.project_id)}">Ver pedidos del proyecto</button>${pending.length?`<p class="notice">${pending.length} respuesta(s) requieren revisión humana.</p>`:''}</div>`;}

 const known=(value,ok)=>ok?`<span class="pill good">${h(String(value))}</span>`:'<span class="pill">Pendiente</span>';
 const explicitlyKnown=Boolean(facts.contact_name);
 const excelStatus=facts.excel_conflict?'Por confirmar':facts.uses_excel?'Sí':facts.does_not_use_excel?'No':'No indicado';
 const requestedDemo=ops.some(o=>o.kind==='demo'&&o.status==='requested')||!!facts.demo_requested;
 const infoRequested=ops.some(o=>o.kind==='information')||!!facts.info_requested;
 return `<div class="panel" style="margin:10px 0 16px;border:1px solid #344360">
   <div class="section-row"><h3>Ficha comercial automática</h3>${waTag(lead.status||'Sin lead')}</div>
   <p class="mini">Se completa con datos que el cliente comparte explícitamente. Un campo vacío es <b>Pendiente</b>, no una respuesta negativa.</p>
   <div class="grid cols2" style="gap:8px"><div><b>Contacto</b>
   <p class="mini">Nombre confirmado: ${known(facts.contact_name,explicitlyKnown)}</p>
   <p class="mini">Nombre del perfil: ${h(lead.name||'Sin dato')} (sin verificar)</p>
   <p class="mini">Empresa: ${known(lead.company,!!lead.company)}</p>
   <p class="mini">Correo: ${known('Registrado',!!lead.email)}</p>
   <p class="mini">Canal WhatsApp: ${lead.phone?'Registrado':'Pendiente'}</p></div>
   <div><b>Seguimiento</b>
   <p class="mini">Solicitó información: ${known('Sí',infoRequested)}</p>
   <p class="mini">Solicitó demostración: ${known('Sí',requestedDemo)}</p>
   <p class="mini">Usa Excel: ${h(excelStatus)}</p>
   <p class="mini">Horario preferido: ${known(facts.availability_preference,!!facts.availability_preference)}</p>
   <p class="mini">Oportunidad: ${ops.length?h(ops.map(o=>`${o.kind}: ${o.status}`).join(' · ')):'Sin solicitud registrada'}</p>
   <p class="mini">Cita: Pendiente de confirmación</p></div></div>
   <div class="notice" style="margin-top:10px"><b>Siguiente acción:</b> ${h(s.next_action||'Revisar conversación y necesidades')}</div>
   ${(()=>{const demo=ops.find(o=>o.kind==='demo');if(!demo)return '';const ready=!!(facts.contact_name&&lead.company&&lead.email&&facts.availability_preference);if(demo.status==='scheduled')return `<div class="notice" style="margin-top:10px"><b>Agenda confirmada:</b> ${h(demo.notes||'Registrada por CORIVA')}</div>`;if(calendarAutomatic)return `<div class="notice" style="margin-top:10px">Agenda Google automática activa. El agente solicitará los datos pendientes, consultará horarios libres y reservará únicamente después de que el cliente elija una hora.</div>`;if(!ready)return `<p class="mini">Agenda: pendiente de completar datos mediante la conversación. El agente solicitará únicamente el siguiente dato faltante.</p>`;return `<div class="panel" style="margin-top:12px;border:1px solid #4b6380"><h3>Confirmar demostración en la agenda</h3><p class="mini">Preferencia del cliente: ${h(facts.availability_preference)}. <b>Este panel es una alternativa manual; en modo automático GrowthOS ofrece horarios y reserva desde el chat.</b></p><div class="grid cols2"><div class="field"><label>Fecha y hora confirmada (Lima)</label><input id="wa-demo-datetime" type="datetime-local"></div><div class="field"><label>Duración</label><select id="wa-demo-duration"><option value="30">30 minutos</option><option value="45">45 minutos</option><option value="60">60 minutos</option></select></div></div><label style="display:block;margin:8px 0"><input id="wa-demo-sync" type="checkbox"> Sincronizar también con Google Calendar (solo si está configurado)</label><label style="display:block;margin:8px 0"><input id="wa-demo-notify" type="checkbox"> Enviar confirmación al cliente por WhatsApp tras registrar la cita (solo dentro de ventana de atención válida)</label><button type="button" class="btn primary small" data-wa-act="confirm-demo" data-wa-id="${h(demo.id)}">Confirmar en agenda</button><p class="mini">El envío de WhatsApp y la sincronización de Google Calendar requieren tu aprobación explícita; el agente no los ejecuta por su cuenta.</p></div>`})()}
   ${lead.need?`<p class="mini" style="white-space:pre-wrap"><b>Necesidad registrada:</b> ${h(lead.need.slice(0,500))}</p>`:''}
   ${facts.email_conflict||facts.company_conflict||facts.name_conflict||facts.phone_conflict||facts.excel_conflict?'<div class="notice" style="margin-top:8px">Hay datos contradictorios: confirmar con un asesor antes de modificarlos.</div>':''}
   ${pending.length?`<div class="notice" style="margin-top:10px"><b>${pending.length} respuesta(s) necesitan revisión.</b> No se enviaron automáticamente.</div>`:''}
   <p class="mini">No implica consentimiento promocional ni reserva una cita de manera automática.</p></div>`;
}
async function whatsappWebPage(){
 const [state,chats,products,calendar,metrics]=await Promise.all([api('/api/wa-web/connection'),api((typeof projectFilter==='function'&&projectFilter())?'/api/wa-web/chats?project_id='+encodeURIComponent(projectFilter()):'/api/wa-web/chats'),api('/api/v3/products'),api('/api/wa-web/calendar/status'),api('/api/wa-web/agent/metrics?days=7'+(projectFilter()?'&project_id='+encodeURIComponent(projectFilter()):''))]);
 const cfg=state.config||{};
 const qr=(typeof state.qr==='string'&&state.qr.startsWith('data:image/png;base64,'))?`<img src="${h(state.qr)}" alt="QR para vincular WhatsApp" style="max-width:260px;width:100%;border-radius:14px">`:'';
 const selected=chats.find(c=>c.id===waSelectedChat)||chats[0];if(selected)waSelectedChat=selected.id;
 let messages=[],sales=null,decision=null;
 if(selected){[messages,sales,decision]=await Promise.all([api('/api/wa-web/chats/'+encodeURIComponent(selected.id)+'/messages'),api('/api/wa-web/chats/'+encodeURIComponent(selected.id)+'/sales'),api('/api/wa-web/chats/'+encodeURIComponent(selected.id)+'/agent-decision')]);}
 const connected=state.status==='ready';
 const connection=connected?'<div class="notice" style="margin-top:12px">WhatsApp está vinculado. Puedes recibir conversaciones privadas entrantes.</div>':qr||(state.last_error?`<div class="notice">${h(String(state.last_error).slice(0,500))}</div>`:empty(state.enabled?'Escanea el QR cuando aparezca':'Bridge desactivado','Activa WA_WEB_ENABLED y el servicio wa-web en Docker.'));
 return heading('Ventas conversacionales','WhatsApp + Agente Comercial IA','Memoria comercial por conversación, conocimiento aprobado, CRM y revisión de respuestas. Cliente Web no oficial: riesgo de desconexión o restricciones.',btn('Actualizar sesión','wa-refresh','','primary'))+
 `<div class="notice">El agente responde únicamente conversaciones privadas iniciadas por clientes. Las respuestas sin evidencia o con datos contradictorios se retienen para revisión humana. No hace envíos masivos.</div>`+
 `<section class="panel" style="margin-top:14px"><div class="section-row"><h2>Calidad operativa del agente · últimos 7 días</h2>${waTag(projectFilter()?'Por proyecto':'Global')}</div><div class="grid cols3" style="gap:8px"><div class="notice"><b>${Number(metrics.received||0)}</b><p class="mini">Mensajes recibidos</p></div><div class="notice"><b>${Number(metrics.auto_sent||0)}</b><p class="mini">Respuestas IA enviadas</p></div><div class="notice"><b>${Number(metrics.demo_requests||0)}</b><p class="mini">Solicitudes de demostración</p></div></div><p class="mini">Pendientes de revisión: ${Number(metrics.demo_ready_or_pending||0)} · Respuestas retenidas por revisión: ${Number(metrics.review_required||0)} · Errores de modelo: ${Number(metrics.model_errors||0)}</p><p class="mini">Bloqueos: ${h(Object.entries(metrics.suppressed_by_reason||{}).map(([k,v])=>k+': '+v).join(' · ')||'Sin bloqueos registrados')}</p><p class="mini">Son contadores de operación, no métricas de precisión del LLM; la evaluación offline mide decisiones sobre casos de prueba.</p></section>`+
 `<div class="grid cols2" style="margin-top:16px"><section class="panel"><div class="section-row"><h2>Conexión del teléfono</h2>${waTag(state.label||state.status)}</div>`+
 `<p class="muted">${state.phone?'Número vinculado: '+h(state.phone):'Sin dispositivo vinculado'}</p>${connection}`+
 `<p class="mini">WhatsApp → Dispositivos vinculados → Vincular dispositivo. Nunca ingreses claves aquí.</p>${connected?'<button type="button" class="btn ghost small" data-wa-act="logout">Desvincular dispositivo</button>':''}</section>`+
 `<section class="panel"><h2>Respuestas con IA</h2><form id="wa-config"><label class="field"><input name="auto_reply" type="checkbox" style="width:auto" ${cfg.auto_reply?'checked':''}> Responder automáticamente a mensajes entrantes aprobados</label>`+
 `<div class="field"><label>Proveedor de IA</label><select name="model_provider"><option value="inherited" ${cfg.model_provider==='inherited'?'selected':''}>Modelo predeterminado de GrowthOS</option><option value="ollama" ${cfg.model_provider==='ollama'?'selected':''}>Ollama · local</option><option value="openai" ${cfg.model_provider==='openai'?'selected':''}>OpenAI · API</option><option value="compatible" ${cfg.model_provider==='compatible'?'selected':''}>API compatible</option><option value="rules" ${cfg.model_provider==='rules'?'selected':''}>Reglas (sin respuesta automática)</option></select></div>`+
 `<div class="field"><label>Modelo (opcional)</label><input name="model_name" maxlength="130" value="${h(cfg.model_name||'')}" placeholder="Modelo predeterminado"></div>`+
 `<div class="field"><label>Producto o servicio de referencia</label><select name="product_id"><option value="">Sin producto (derivación humana)</option>${products.map(p=>`<option value="${h(p.id)}" ${cfg.product_id===p.id?'selected':''}>${h(p.name)}</option>`).join('')}</select></div>`+
 `<div class="form-grid">${['start_hour','end_hour','min_reply_seconds','daily_limit'].map((k,i)=>`<div class="field"><label>${['Inicio de atención (hora Lima)','Fin de atención (hora Lima)','Pausa mínima por conversación (s)','Respuestas / 24 h'][i]}</label><input type="number" name="${k}" min="0" max="${i<2?24:i===2?3600:500}" value="${Number(cfg[k]??[9,19,30,60][i])}"></div>`).join('')}</div>`+
 `<label class="field" style="margin-top:12px"><input type="checkbox" name="calendar_auto_booking" style="width:auto" ${cfg.calendar_auto_booking?'checked':''} ${!calendar.verified?'disabled':''}> Reservar automáticamente demostraciones en Google Calendar, después de recopilar los datos y confirmar el horario con el cliente</label><p class="mini">${calendar.verified?'Google Calendar autorizado y con disponibilidad comprobada.':'Conecta y verifica Google Calendar antes de activar la reserva automática.'}</p>`+
 `<button type="submit" class="btn primary">Guardar configuración</button></form></section></div>`+
 `<section class="panel" style="margin-top:14px"><div class="section-row"><h2>Google Calendar para demostraciones</h2>${waTag(calendar.verified?'Autorizado':calendar.connected?'Revisar permisos':'Sin conectar')}</div>`+
 `<p class="muted">${calendar.verified?'Se consultará la disponibilidad real, se registrará el evento y solo entonces se enviará la confirmación.':calendar.configured?'Autoriza el calendario desde tu cuenta Google. GrowthOS no recibirá tu contraseña.':'Configura las credenciales OAuth de Google Calendar en el .env del servidor y reinicia api.'}</p>`+
 `<p class="mini">Calendario seleccionado: ${h(calendar.calendar_id||'primary')}. Atención: lunes a viernes, 09:00 a 19:00 (Lima), citas de 30 minutos. La reserva automática se activa por separado.</p>`+
 `<div class="btnbar"><button type="button" class="btn primary small" data-wa-act="calendar-connect" ${calendar.configured?'':'disabled'}>${calendar.verified?'Reconectar Google':'Conectar Google Calendar'}</button><button type="button" class="btn ghost small" data-wa-act="calendar-slots" ${calendar.verified?'':'disabled'}>Probar horarios libres</button>${calendar.connected?'<button type="button" class="btn ghost small" data-wa-act="calendar-disconnect">Desconectar Calendar</button>':''}</div><div id="wa-calendar-result" class="mini" style="margin-top:8px"></div></section>`+
 `<section class="panel" style="margin-top:18px"><div class="section-row"><h2>Conversaciones y oportunidades</h2>${waTag(chats.length+' conversaciones')}</div>`+
 `<div class="grid cols2"><div>${chats.length?chats.map(c=>`<button type="button" class="btn ghost" style="width:100%;text-align:left;display:block;margin:6px 0;white-space:normal" data-wa-act="select" data-wa-id="${h(c.id)}"><b>${h(waName(c))}</b> · ${h(c.mode)}<br><small>${h(c.last_message||'Sin mensajes')}</small></button>`).join(''):empty('Aún no hay conversaciones','Cuando escriban al número vinculado, aparecerán aquí y en el CRM.')}</div>`+
 `<div>${selected?`<h3>${h(waName(selected))} ${waTag(selected.mode)}</h3>${waSalesView(sales,!!cfg.calendar_auto_booking)}${decision?`<div class="notice" style="margin:8px 0 12px"><b>Decisión del agente:</b> ${h(decision.intent)} · <b>Etapa:</b> ${h(decision.funnel_stage)} · <b>Falta:</b> ${h(decision.next_required_field)} <span class="mini">(${h(decision.policy_version)})</span>${decision.last_suppression_reason?`<p class="mini">Último bloqueo de respuesta: ${h(decision.last_suppression_reason)}</p>`:''}</div>`:''}`+
 `<div style="max-height:400px;overflow:auto;display:flex;flex-direction:column;gap:8px;margin:12px 0">${messages.map(m=>`<div class="notice" style="max-width:95%;align-self:${m.direction==='out'?'end':'start'};background:${m.direction==='out'?'#272253':'#182b35'}"><small>${h(m.direction==='out'?'CORIVA':'Cliente')} · ${h(m.state)}</small><p style="white-space:pre-wrap">${h(m.body||'(Sin texto)')}</p>${m.state==='review_required'?'<p class="mini">Retenido por auditoría: no enviado</p>':''}</div>`).join('')}</div>`+
 `${(sales?.reviews||[]).map(r=>{let m=messages.find(x=>x.id===r.message_id);return `<div class="panel" style="margin-bottom:12px"><h3>Revisión de respuesta</h3><p class="mini">Alertas: ${h((JSON.parse(r.reasons_json||'[]')).join(', '))}</p><label class="field">Texto a revisar y corregir<textarea id="wa-review-${h(r.id)}" rows="4">${h(m?.body||'')}</textarea></label><div class="btnbar"><button type="button" class="btn primary small" data-wa-act="review-send" data-wa-id="${h(r.id)}">Enviar texto corregido</button><button type="button" class="btn ghost small" data-wa-act="review-reject" data-wa-id="${h(r.id)}">Descartar</button></div></div>`}).join('')}`+
 `<div class="field"><label>Producto para esta conversación</label><select id="wa-chat-product"><option value="">Contexto general</option>${products.map(p=>`<option value="${h(p.id)}" ${selected.product_id===p.id?'selected':''}>${h(p.name)}</option>`).join('')}</select></div><div class="field"><label>Modo de conversación</label><select id="wa-chat-mode"><option value="bot" ${selected.mode==='bot'?'selected':''}>Agente IA</option><option value="human" ${selected.mode==='human'?'selected':''}>Atención humana</option></select></div><button type="button" class="btn ghost small" data-wa-act="mode" data-wa-id="${h(selected.id)}">Guardar asignación</button>`+
 `<div class="field" style="margin-top:12px"><label>Responder manualmente (solo conversación entrante)</label><textarea id="wa-manual-body" placeholder="Escribe una respuesta validada..."></textarea></div><button type="button" class="btn primary small" data-wa-act="reply" data-wa-id="${h(selected.id)}">Enviar respuesta</button>`:
 empty('Selecciona una conversación','Vincula WhatsApp y espera un mensaje entrante.')}</div></div></section>`;
}
$('#content').addEventListener('submit',async e=>{
 if(e.target.id!=='wa-config')return;
 e.preventDefault();const form=e.target;const b=form.querySelector('button[type=submit]');b.disabled=true;
 try{
   const data=Object.fromEntries(new FormData(form));data.auto_reply=!!form.querySelector('[name=auto_reply]').checked;data.calendar_auto_booking=!!form.querySelector('[name=calendar_auto_booking]').checked;
   for(const k of ['start_hour','end_hour','min_reply_seconds','daily_limit'])data[k]=Number(data[k]);
   if(data.auto_reply&&!confirm('Activar respuestas automáticas por WhatsApp Web NO OFICIAL. Puede haber restricciones. ¿Confirmas?'))return;
   await api('/api/wa-web/settings',{method:'PUT',json:data});toast('Configuración guardada');await render();
 }catch(err){toast(err.message)}finally{b.disabled=false}
});
$('#content').addEventListener('click',async e=>{
 const b=e.target.closest('[data-wa-act]');if(!b)return;
 b.disabled=true;try{
   const act=b.dataset.waAct,id=b.dataset.waId;
   if(act==='calendar-connect'){
     const w=window.open('','_blank');
     try{const result=await api('/api/wa-web/calendar/connect');if(w)w.location.href=result.authorization_url;else window.location.href=result.authorization_url;toast('Completa la autorización con Google y vuelve a actualizar la sesión.');}
     catch(err){if(w)w.close();throw err;}
     return;
   }
   if(act==='calendar-slots'){
     const result=await api('/api/wa-web/calendar/available-slots');
     const display=$('#wa-calendar-result');if(display)display.textContent=result.slots.length?result.slots.map(x=>x.label).join(' · '):'No hay horarios próximos disponibles';return;
   }
   if(act==='calendar-disconnect'){
     if(!confirm('¿Desconectar Google Calendar de GrowthOS y desactivar la reserva automática? Las citas existentes no se eliminan.'))return;
     await api('/api/wa-web/calendar/disconnect',{method:'POST'});toast('Google Calendar desconectado');await render();return;
   }
   if(act==='select')waSelectedChat=id;
   if(act==='mode'){await api('/api/wa-web/chats/'+encodeURIComponent(id),{method:'PUT',json:{mode:$('#wa-chat-mode').value,product_id:$('#wa-chat-product').value}})}
   if(act==='logout'&&confirm('¿Desvincular el dispositivo de GrowthOS?'))await api('/api/wa-web/logout',{method:'POST'});
   if(act==='reply'){
     const body=$('#wa-manual-body').value.trim();if(!body)throw Error('Escribe un mensaje');
     if(!confirm('¿Enviar esta respuesta al contacto que escribió primero?'))return;
     await api('/api/wa-web/chats/'+encodeURIComponent(id)+'/reply',{method:'POST',json:{body}});
   }
   if(act==='confirm-demo'){
     const date=$('#wa-demo-datetime')?.value||'';
     if(!date)throw Error('Selecciona fecha y hora de Lima');
     if(!confirm('¿Comprobaste disponibilidad y confirmas registrar esta demostración en agenda? No se enviará WhatsApp automáticamente.'))return;
     const result=await api('/api/wa-web/demo-requests/'+encodeURIComponent(id)+'/confirm',{method:'POST',json:{start_at:date,duration_minutes:Number($('#wa-demo-duration')?.value||30),sync_calendar:!!$('#wa-demo-sync')?.checked,send_whatsapp_confirmation:!!$('#wa-demo-notify')?.checked}});
     if(result.notification_status==='sent'){toast('Cita registrada y confirmación enviada al WhatsApp del cliente');}
     else if(result.message_for_customer&&confirm('Demostración registrada. ¿Copiar mensaje de confirmación para enviarlo manualmente al cliente?')){
       await navigator.clipboard.writeText(result.message_for_customer);
       toast('Confirmación copiada; revísala antes de enviarla');
     } else toast('Demostración registrada en la agenda de CORIVA');
   }
   if(act==='review-reject' || act==='review-send'){
     let action=act==='review-reject'?'reject':'send',txt='';
     if(action==='send'){txt=$('#wa-review-'+id)?.value.trim()||'';if(!txt)throw Error('Corrige la respuesta antes de enviarla');if(!confirm('¿Enviar esta respuesta REVISADA al cliente?'))return;}
     await api('/api/wa-web/reviews/'+encodeURIComponent(id)+'/decide',{method:'POST',json:{action,revised_text:txt}});
   }
   await render();
 }catch(err){toast('WhatsApp: '+err.message)}finally{b.disabled=false}
});
