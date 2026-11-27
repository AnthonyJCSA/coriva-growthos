(async()=>{
 const slug=new URLSearchParams(location.search).get('slug')||'';
 const status=document.querySelector('#status'),button=document.querySelector('#send');
 if(!/^[a-z0-9-]{1,100}$/.test(slug)){status.textContent='Enlace inválido';return}
 try{
  const r=await fetch('/api/copilot/public/landing/'+encodeURIComponent(slug));if(!r.ok)throw Error('Esta landing no está publicada o la captación está deshabilitada');
  const d=await r.json();document.querySelector('#headline').textContent=d.headline;document.querySelector('#subtitle').textContent=d.subtitle;button.disabled=false;
 }catch(e){status.textContent=e.message;return}
 document.querySelector('#form').onsubmit=async e=>{
  e.preventDefault();button.disabled=true;status.textContent='Registrando solicitud...';
  const obj=Object.fromEntries(new FormData(e.target).entries());obj.privacy_accepted=obj.privacy_accepted==='on';obj.consent_marketing=obj.consent_marketing==='on';obj.campaign=(new URLSearchParams(location.search).get('utm_campaign')||'').slice(0,120);
  try{const r=await fetch('/api/copilot/public/landing/'+encodeURIComponent(slug)+'/leads',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});if(!r.ok){const x=await r.json();throw Error(x.detail||'No registrado')};e.target.reset();status.textContent='Solicitud registrada. CORIVA se comunicará para revisar tu caso.'}
  catch(err){status.textContent='No se pudo registrar: '+err.message}finally{button.disabled=false}
 }
})();
