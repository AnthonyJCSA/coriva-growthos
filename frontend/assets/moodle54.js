const campusStatusLabels={
  collecting:'Datos pendientes',consent:'Consentimiento',quoted:'Cotización',
  awaiting_payment:'Pendiente de pago',awaiting_registration:'Registro por cliente',
  registration_reported:'Registro reportado · revisar',enrolled:'Matriculado',
  failed:'Revisión manual',cancelled:'Cancelado',queued:'Revisión pendiente',running:'Revisión pendiente'
};
const campusPaymentLabels={approved:'Aprobado',pending_verification:'Verificar en banco',awaiting_payment:'Pendiente',rejected:'No aprobado',no_order:'Sin pedido',not_required:'No requerido'};
const campusNoticeLabels={done:'Enviado',queued:'Por enviar',blocked:'Requiere atención',uncertain:'Entrega incierta',running:'En envío',not_queued:'Sin envío programado'};
async function moodle54Page(){
  const p=await selectedProject();
  if(!p)return commerceProjectNotice();
  if(!/microlab/i.test(p.product?.name||p.name))return heading('CAMPUS','Selecciona MicroLab','Reservado al proyecto MicroLab.');
  const path='/api/moodle54/projects/'+encodeURIComponent(p.id);
  const [d,work]=await Promise.all([api(path),api(path+'/followups')]);
  return heading('CAMPUS','Matrículas asistidas · '+p.name,'S/42, pago único. El alumno crea su cuenta y CORIVA verifica el pago y realiza la matrícula.')+
    `<section class="panel"><h2>Operación comercial</h2>
    <p>Curso 7 · Modo: <strong>${h(d.mode)}</strong> · Agente: ${h(d.enabled?'habilitado':'pausado')} · Sin API de Moodle</p>
    <p>QR: ${h(d.qr_ready?'listo':'pendiente')} · Interbank y pagos móviles: ${h(d.bank_ready?'configurados':'pendientes')} · Piloto: ${h(d.pilot_configured?'configurado':'pendiente')}</p>
    ${d.missing_config?.length?`<p class="mini">Variables pendientes: ${h(d.missing_config.join(', '))}</p>`:''}
    <button class="btn ghost" data-campus="health">Revisar configuración</button>
    <button class="btn primary" data-campus="toggle" data-enabled="${d.enabled?'0':'1'}">${d.enabled?'Pausar':'Confirmar y habilitar'}</button>
    <p class="mini">Comprueba primero el registro, correo y acceso con un alumno de ensayo; desactiva autoinscripción e invitados para este curso. Pausa las respuestas de WhatsApp antes de habilitar el flujo.</p>
    <p><a href="${h(d.signup)}" target="_blank" rel="noopener noreferrer">Registro Moodle</a> · <a href="${h(d.campus+'/user/index.php?id=7')}" target="_blank" rel="noopener noreferrer">Participantes del curso 7</a></p></section>
    <section class="panel"><h2>Solicitudes y entregas</h2>
    <p class="mini">Verifica el abono en Ventas y pagos. Después de comprobar la cuenta y matricular al usuario como estudiante en Moodle, registra la entrega aquí.</p>
    ${d.rows.length?`<div class="tbl-wrap"><table><thead><tr><th>Cliente / correo del pedido</th><th>Pago</th><th>Etapa</th><th>Avisos registro / acceso</th><th>Moodle</th><th>Acción</th></tr></thead><tbody>${d.rows.map(r=>`<tr><td>${h(r.customer||r.lead_id)}<br><small>${h(r.email||'—')}</small></td><td>${pill(campusPaymentLabels[r.payment_status]||r.payment_status)}<br><small>${h(r.bank_verified?'Abono comprobado':r.order_id?'Revisar pedido':'')}</small></td><td>${pill(campusStatusLabels[r.status]||r.status)}<br><small>${h(r.error||'')}</small></td><td>${h(campusNoticeLabels[r.signup_notice]||'—')} / ${h(campusNoticeLabels[r.completion_notice]||'—')}</td><td>${h(r.moodle_user_id||'—')} / ${h(r.course_id||'—')}</td><td>${r.manual_complete?`<button class="btn ghost small" data-campus="complete" data-id="${h(r.id)}">Confirmar matrícula</button>`:''}</td></tr>`).join('')}</tbody></table></div>`:empty('Sin solicitudes registradas')}</section>
    <section class="panel"><h2>Seguimiento y soporte</h2>
    <p class="mini">Borradores para revisión humana; no se envían automáticamente. Los contactos sin permiso comercial no reciben propuestas promocionales. Fuera de la ventana de 24 horas, comprueba el permiso y el canal autorizado antes de contactar.</p>
    ${work.rows.length?`<div class="tbl-wrap"><table><thead><tr><th>Cliente</th><th>Etapa</th><th>Acción sugerida</th></tr></thead><tbody>${work.rows.map(r=>`<tr><td>${h(r.customer||r.chat_id)}</td><td>${h(campusStatusLabels[r.stage]||r.stage)}<br><small>${h(r.kind==='operator'?'Atención humana':r.kind==='marketing'?'Borrador comercial':'Seguimiento de registro')}</small></td><td>${h(r.text)}${r.outside_24h?'<br><small>Fuera de ventana: revisar canal/permiso</small>':''}${r.kind!=='operator'?`<br><button class="btn ghost small" data-campus="copy-followup" data-text="${h(r.text)}">Copiar borrador</button>`:''}</td></tr>`).join('')}</tbody></table></div>`:empty('Sin seguimientos elegibles') }</section>
    <dialog id="manual-campus-dialog"><form id="manual-campus-form" class="panel" style="max-width:560px;text-align:left"><h2>Confirmar matrícula manual</h2>
    <p>Realiza primero la matrícula en Moodle. Esta acción solo registra la entrega y prepara el aviso al alumno.</p>
    <input type="hidden" name="eid">
    <label>ID de usuario Moodle <input name="moodle_user_id" required inputmode="numeric" pattern="[1-9][0-9]*" maxlength="18"></label>
    <label>Correo de la cuenta comprobada <input name="email" type="email" required maxlength="240"></label>
    <label><input type="checkbox" name="account_confirmed" required> Cuenta y correo confirmados por el cliente</label>
    <label><input type="checkbox" name="first_login_verified" required> Primer ingreso comprobado</label>
    <label><input type="checkbox" name="student_enrolled" required> Matrícula activa, rol Estudiante, curso 7 comprobados</label>
    <label>Credencial individual de entrega o supervisor <input name="token" type="password" required autocomplete="off"></label>
    <p><button type="button" class="btn ghost" data-campus="close">Cancelar</button> <button type="submit" class="btn primary">Registrar entrega</button></p>
    </form></dialog>`;
}
document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-campus]');if(!b)return;
  try{
    if(b.dataset.campus==='copy-followup'){await navigator.clipboard.writeText(b.dataset.text);toast('Borrador copiado. No se ha enviado.');return}
    if(b.dataset.campus==='close'){const d=document.getElementById('manual-campus-dialog');d.querySelector('form').reset();d.close();return}
    const p=await selectedProject(),path='/api/moodle54/projects/'+encodeURIComponent(p.id);
    if(b.dataset.campus==='toggle'){
      const enabled=b.dataset.enabled==='1';
      if(enabled&&!confirm('Confirmo catálogo y privacidad, QR sin monto fijo, beneficiarios y medios de pago comprobados, registro de alumno con correo y primer ingreso probado, curso 7 visible sin acceso de invitados ni autoinscripción y matrícula manual habilitada.'))return;
      await api(path,{method:'PUT',json:{enabled,confirmed:enabled}});
    }else if(b.dataset.campus==='health'){
      const r=await api(path+'/health');
      toast(r.ready?'Configuración local lista. Registro, correo y matrícula se comprueban manualmente.':'Configuración local pendiente. '+(r.missing_config||[]).join(', '));return;
    }else if(b.dataset.campus==='complete'){
      const d=document.getElementById('manual-campus-dialog'),f=d.querySelector('form');f.reset();f.elements.eid.value=b.dataset.id;d.showModal();return;
    }else return;
    toast('Acción registrada');await render();
  }catch(err){toast(err.message)}
});
document.addEventListener('submit',async e=>{
  if(e.target.id!=='manual-campus-form')return;
  e.preventDefault();const f=e.target,submit=f.querySelector('[type=submit]');submit.disabled=true;
  try{
    const p=await selectedProject(),path='/api/moodle54/projects/'+encodeURIComponent(p.id),v=f.elements;
    await api(path+'/manual/'+encodeURIComponent(v.eid.value)+'/complete',{method:'POST',headers:{'X-Operator-Token':v.token.value},json:{moodle_user_id:v.moodle_user_id.value.trim(),email:v.email.value.trim(),course_id:7,account_confirmed:v.account_confirmed.checked,first_login_verified:v.first_login_verified.checked,student_enrolled:v.student_enrolled.checked}});
    f.reset();f.closest('dialog').close();toast('Matrícula manual confirmada');await render();
  }catch(err){f.elements.token.value='';toast(err.message)}finally{submit.disabled=false}
});
