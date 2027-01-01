(function(){
 const form=document.getElementById('withdrawalForm'),submit=document.getElementById('withdrawalSubmit'),status=document.getElementById('withdrawalStatus');
 let key=crypto.randomUUID();
 form.addEventListener('submit',async e=>{
   e.preventDefault();submit.disabled=true;status.textContent='Enregistrement de votre déclaration…';
   try{
     const val=id=>document.getElementById(id).value.trim();
     const response=await fetch('/account/withdrawal',{method:'POST',headers:{'Content-Type':'application/json','Idempotency-Key':key},body:JSON.stringify({name:val('withdrawalName'),email:val('withdrawalEmail'),reference:val('withdrawalReference')||null,purchase_date:val('withdrawalDate')||null}),cache:'no-store'});
     const data=await response.json();
     if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Impossible d’enregistrer la demande. Vérifiez les informations.');
     status.textContent='Déclaration enregistrée le '+new Date(data.received_at).toLocaleString('fr-FR')+'. Référence : '+data.ticket_reference+'. '+(data.email_sent?'Accusé de réception envoyé par e-mail.':'L’accusé n’a pas pu être envoyé. Conservez cette référence et réessayez pour recevoir le même accusé.');
     if(data.email_sent){form.querySelectorAll('input').forEach(el=>el.disabled=true);return;}
   }catch(error){status.textContent=error.message||'Réessayez ou contactez le vendeur.';}
   submit.disabled=false;
 });
})();
