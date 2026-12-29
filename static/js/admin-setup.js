(() => {
 'use strict';
 const $=id=>document.getElementById(id);
 const number=new Intl.NumberFormat('fr-FR');
 const money=new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR'});
 const date=value=>value?new Date(value.endsWith('Z')||/[+-]\d{2}:\d{2}$/.test(value)?value:value+'Z').toLocaleString('fr-FR'):'Aucun événement';
 const set=(id,value)=>{$(id).textContent=value;};
 const checks=[['app_secret','APP_SECRET · clé interne ≥ 32 caractères'],['stripe_key','STRIPE_SECRET_KEY · clé du mode choisi'],['webhook_secret','STRIPE_WEBHOOK_SECRET · signature du webhook'],['smtp','SMTP_HOST + MAIL_FROM · relais de restauration'],['https','PUBLIC_BASE_URL · HTTPS'],['live_enabled','LIVE_PAYMENTS_ENABLED · activation réelle']];
 const api=async(path)=>{const response=await fetch(path,{cache:'no-store'});if(!response.ok)throw new Error(response.status===404?'Référence introuvable.':'Données momentanément indisponibles.');return response.json();};
 let pending=false;
 async function load(){
   if(pending)return;pending=true;$('setupRefresh').disabled=true;$('setupData').setAttribute('aria-busy','true');
   set('setupStatus','Chargement…');
   try{
     const d=await api('/api/admin/setup');
     set('setupMode',d.payment_mode==='live'?'Production':'Test');set('setupCheckout',d.checkout_ready?'Configuré':'À configurer');
     set('setupRecovery',d.recovery_ready?'Configuré':'À configurer');set('setupWebhook',d.webhook_url);
     const list=$('setupChecks');list.replaceChildren();
     for(const [key,label] of checks){
       const row=document.createElement('li'),text=document.createElement('span'),chip=document.createElement('span');
       text.textContent=label;chip.className='status-chip';chip.dataset.state=d.checks[key]?'ok':'warn';
       chip.textContent=d.checks[key]?'OK':(key==='live_enabled'&&d.payment_mode==='test'?'Désactivé (test)':'À faire');
       row.append(text,chip);list.append(row);
     }
     set('setupPaid',number.format(d.purchases.paid));set('setupRevenue',money.format(d.purchases.gross_active_cents/100));set('setupRefunded',number.format(d.purchases.refunded));
     set('setupEntitlements',number.format(d.purchases.active));set('setupDevices',number.format(d.purchases.devices));
     set('setupPending',number.format(d.purchases.pending));set('setupEvent',date(d.purchases.last_event));
     set('setupEvents',number.format(d.audience.events));set('setupFirst',date(d.audience.first));set('setupLast',date(d.audience.last));
     set('setupAudienceNote',d.audience.events?'Ces données ne mesurent que les événements enregistrés, pas tous les visiteurs.':'Aucun événement V2 enregistré. La mesure est facultative, dans Paramètres > Confidentialité.');
     const old=d.audience.legacy;
     set('legacySummary',old?number.format(old.events)+' événements · '+number.format(old.visitors)+' identifiants visiteurs · '+number.format(old.pageviews)+' pages vues · '+number.format(old.station_clicks)+' clics station · '+old.first_day+' au '+old.last_day+'.':'Résumé historique non importé. La V1 et sa base restent séparées.');
     set('setupStatus','Configuration lue sur le serveur. L’envoi SMTP et les paiements doivent encore être testés de bout en bout.');
   }catch(e){set('setupStatus',e.message+' Réessayez.');}
   finally{pending=false;$('setupRefresh').disabled=false;$('setupData').setAttribute('aria-busy','false');}
 }
 $('setupRefresh').onclick=load;
 $('refreshAll').addEventListener('click',load);
 $('copyWebhook').onclick=async()=>{try{await navigator.clipboard.writeText($('setupWebhook').textContent);set('setupStatus','Adresse du webhook copiée.');}catch{set('setupStatus','Copiez manuellement l’adresse affichée.');}};
 $('supportSearch').onsubmit=async e=>{
   e.preventDefault();const button=$('supportSubmit');button.disabled=true;set('supportResult','Recherche…');
   try{
     const ref=$('supportReference').value.trim(),d=await api('/api/admin/setup/customer/'+encodeURIComponent(ref));
     const states={paid:'Payé',pending:'En attente',refunded:'Remboursé'};
     const result=$('supportResult');result.replaceChildren();
     const label=document.createElement('p');label.textContent=d.email_hint+' · '+(d.ad_free?'Sans Pub actif':'Sans Pub inactif')+' · '+d.devices+'/3 appareils · '+(d.purchase_mode==='live'?'Production':'Test');result.append(label);
     for(const purchase of d.purchases){const p=document.createElement('p');p.textContent=purchase.reference+' · '+(states[purchase.status]||purchase.status)+' · '+date(purchase.paid_at);result.append(p);}
   }catch(e){set('supportResult',e.message);}
   finally{button.disabled=false;}
 };
 load();
})();
