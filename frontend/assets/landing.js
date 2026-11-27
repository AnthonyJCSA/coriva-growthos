(async()=>{
 let enabled=false;
 try{const r=await fetch('/api/public/offer');if(r.ok){const d=await r.json();enabled=true;document.querySelector('#offer-title').textContent=d.offer||'Tecnología para empresas que buscan avanzar';document.querySelector('#offer-description').textContent=d.positioning||'Solicita una reunión inicial con CORIVA.'}}
 catch(e){console.warn('Landing no conectada',e)}
 if(!enabled){document.querySelector('#landing-warn').style.display='block';document.querySelector('button[type=submit]').disabled=true}
 document.querySelector('#leadform').addEventListener('submit',async ev=>{ev.preventDefault();const f=ev.currentTarget;const info=Object.fromEntries(new FormData(f).entries());info.consent_marketing=info.consent_marketing==='on';info.privacy_accepted=info.privacy_accepted==='on';const status=document.querySelector('#landing-status');status.textContent='Enviando solicitud...';try{const r=await fetch('/api/public/leads',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(info)});if(!r.ok)throw Error((await r.json()).detail||'No se pudo enviar');f.reset();status.textContent='Solicitud recibida. Un responsable de CORIVA revisará tu información.'}catch(e){status.textContent='No pudimos registrar la solicitud: '+e.message}})
})();
