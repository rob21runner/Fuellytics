(() => {
 'use strict';
 const $=id=>document.getElementById(id);
 const number=new Intl.NumberFormat('fr-FR');
 const money=new Intl.NumberFormat('fr-FR',{style:'currency',currency:'EUR'});
 const date=value=>value?new Date(value.endsWith('Z')||/[+-]\d{2}:\d{2}$/.test(value)?value:value+'Z').toLocaleString('fr-FR'):'Aucun événement';
 const set=(id,value)=>{$(id).textContent=value;};
 const checks=[['app_secret','APP_SECRET · clé interne ≥ 32 caractères'],['stripe_key','STRIPE_SECRET_KEY · clé du mode choisi'],['webhook_secret','STRIPE_WEBHOOK_SECRET · signature du webhook'],['https','PUBLIC_BASE_URL · HTTPS'],['live_enabled','LIVE_PAYMENTS_ENABLED · activation réelle'],['legal_ready','Informations légales · configuration validée'],['purchase_offer_enabled','PUBLIC_PURCHASE_OFFER_ENABLED · offre publique']];
 const api=async(path,body)=>{const response=await fetch(path,{cache:'no-store',mode:'same-origin',referrerPolicy:'same-origin',method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});const d=await response.json().catch(()=>null);if(!response.ok||!d)throw new Error(typeof d?.detail==='string'?d.detail:response.status===403?'Accès refusé. Rechargez l’administration depuis le domaine principal.':'Données momentanément indisponibles.');return d;};
 let pending=false;
 async function load(){
   if(pending)return;pending=true;$('setupRefresh').disabled=true;$('setupData').setAttribute('aria-busy','true');
   set('setupStatus','Chargement…');
   try{
     const d=await api('/api/admin/setup');
     set('setupMode',d.payment_mode==='live'?'Production':'Test');set('setupCheckout',d.checkout_ready?'Configuré':'À configurer');
     set('setupRecovery',d.recovery_ready?'Configuré':'À configurer');set('setupEmailRecovery',d.automatic_recovery_ready?'SMTP configuré':'SMTP à configurer');set('setupWebhook',d.webhook_url);
     const list=$('setupChecks');list.replaceChildren();
     for(const [key,label] of checks){
       const row=document.createElement('li'),text=document.createElement('span'),chip=document.createElement('span');
       text.textContent=key==='legal_ready'&&d.legal_missing?.length?label+' ('+d.legal_missing.join(', ')+')':label;chip.className='status-chip';chip.dataset.state=d.checks[key]?'ok':'warn';
       chip.textContent=d.checks[key]?'OK':(key==='live_enabled'&&d.payment_mode==='test'?'Désactivé (test)':'À faire');
       row.append(text,chip);list.append(row);
     }
     set('setupPaid',number.format(d.purchases.paid));set('setupRevenue',money.format(d.purchases.gross_active_cents/100));set('setupRefunded',number.format(d.purchases.refunded));
     set('setupEntitlements',number.format(d.purchases.active));set('setupDevices',number.format(d.purchases.devices));
     set('setupPending',number.format(d.purchases.pending));set('setupEvent',date(d.purchases.last_event));
     set('setupEvents',number.format(d.audience.events));set('setupFirst',date(d.audience.first));set('setupLast',date(d.audience.last));
     set('setupAudienceNote',d.audience.events?'Ces données ne mesurent que les événements enregistrés, pas tous les visiteurs.':'Aucun événement détaillé consenti en V2. Cela ne signifie pas zéro visite (voir les pages publiques servies).');
     const old=d.audience.legacy;
     set('legacySummary',old?number.format(old.events)+' événements · '+number.format(old.visitors)+' identifiants visiteurs · '+number.format(old.pageviews)+' pages vues · '+number.format(old.station_clicks)+' clics station · '+old.first_day+' au '+old.last_day+'.':'Résumé historique non importé. La V1 et sa base restent séparées.');
     set('setupStatus','Configuration lue sur le serveur. Testez le paiement et un transfert assisté de bout en bout.');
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
     const label=document.createElement('p');label.textContent=d.email_hint+' · '+(d.ad_free?'Sans Pub actif':'Sans Pub inactif')+' · '+d.devices+'/'+d.device_limit+' appareils · '+(d.purchase_mode==='live'?'Production':'Test');result.append(label);
     for(const purchase of d.purchases){const p=document.createElement('p');p.textContent=purchase.reference+' · '+(states[purchase.status]||purchase.status)+' · '+date(purchase.paid_at);result.append(p);}
   }catch(e){set('supportResult',e.message);}
   finally{button.disabled=false;}
 };

 function element(tag,text,className){
   const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;
 }
 const giftSearch=$('giftSearch');
 if(giftSearch)giftSearch.onsubmit=async e=>{
   e.preventDefault();const button=$('giftSubmit'),result=$('giftResult'),ref=$('giftReference').value.trim();button.disabled=true;result.replaceChildren();set('giftStatus','Recherche…');
   function render(d){result.replaceChildren(element('p',d.active?'Sans Pub offert actif':d.expired?'Profil expiré':'Aucun avantage offert'));if(d.expired)return;
     const change=element('button',d.active?'Retirer l’avantage offert':'Offrir Sans Pub','button primary-button');change.type='button';result.append(change);
     change.onclick=async()=>{if(!confirm(d.active?'Retirer Sans Pub offert sur ce navigateur ?':'Offrir Sans Pub gratuitement à ce profil ?'))return;change.disabled=true;try{const next=await api('/api/admin/setup/profile/'+encodeURIComponent(ref)+'/gift',{enabled:!d.active,confirmed:true});render(next);set('giftStatus','Modification enregistrée.');}catch(error){set('giftStatus',error.message);change.disabled=false;}};
   }
   try{render(await api('/api/admin/setup/profile/'+encodeURIComponent(ref)));set('giftStatus','Profil trouvé.');}catch(error){set('giftStatus',error.message);}finally{button.disabled=false;}
 };
 function choice(name,value,label){
   const node=element('label'),input=element('input');input.type='radio';input.name=name;input.value=value;node.append(input,document.createTextNode(' '+label));return node;
 }
 const statusLabel={pending:'À examiner',issued:'Code émis',used:'Résolu',superseded:'Remplacé',closed:'Fermé',withdrawal_pending:'Rétractation à traiter',withdrawal_closed:'Rétractation traitée'};
 let ticketsLoading=false;
 async function loadTickets(){
   if(ticketsLoading)return;ticketsLoading=true;$('ticketRefresh').disabled=true;
   try{
     const d=await api('/api/admin/setup/tickets');const list=$('ticketList');list.replaceChildren();
     if(!d.tickets.length){list.append(element('p','Aucun ticket.','muted'));return;}
     for(const ticket of d.tickets){
       const card=element('section',undefined,'ticket-card'),heading=element('strong',statusLabel[ticket.status]||ticket.status);
       const meta=element('p',ticket.email+' · '+date(ticket.created_at),'muted');
       const ref=element('code',ticket.id,'ticket-reference');
       card.append(heading,meta,ref,element('p','Référence fournie : '+(ticket.reference||'Non renseignée'),'muted'));
       if(ticket.details)card.append(element('p',ticket.details,'muted'));
        if(ticket.status==='withdrawal_pending'){
          card.append(element('p','Vérifiez la preuve d’achat, traitez le remboursement via Stripe et confirmez au client avant de clôturer. Aucun code de transfert ne peut être émis.'));
          for(const p of ticket.purchases)card.append(element('p',p.reference+' · '+date(p.paid_at),'muted'));
          const close=element('button','Marquer la rétractation traitée','button'),feedback=element('p',undefined,'ticket-feedback');close.type='button';feedback.setAttribute('role','status');card.append(close,feedback);
          close.onclick=async()=>{if(!confirm('Confirmez-vous avoir traité cette demande et informé le client ?'))return;close.disabled=true;try{await api('/api/admin/setup/tickets/'+ticket.id+'/close',{});heading.textContent='Rétractation traitée';close.remove();feedback.textContent='Demande clôturée.';}catch(e){feedback.textContent=e.message;close.disabled=false;}};
        }
        if(['pending','issued'].includes(ticket.status)){
         const form=element('form',undefined,'ticket-fields'),listPurchases=element('fieldset');
         listPurchases.append(element('legend','Achat vérifié'));
         const selection=element('div');
         if(!ticket.purchases.length)selection.append(element('p','Aucun achat correspondant à l’adresse et à la référence. Vérifiez le dossier avant de fermer.','muted'));
         for(const p of ticket.purchases){
           const label=choice('purchase-'+ticket.id,p.reference,p.reference+' · '+date(p.paid_at)+(p.single_device?' · 1 appareil':' · historique'));
           selection.append(label);
         }
         listPurchases.append(selection);
         const evidence=element('fieldset');evidence.append(element('legend','Preuve vérifiée manuellement'),
           choice('evidence-'+ticket.id,'verified_receipt','Reçu Stripe vérifié'),choice('evidence-'+ticket.id,'verified_email','Maîtrise de l’adresse de paiement vérifiée'));
         const verify=element('label'),box=element('input');box.type='checkbox';verify.append(box,document.createTextNode(' Je confirme avoir vérifié l’identité et le paiement. Le UUID et l’adresse seuls ne suffisent pas.'));
         const legacy=element('fieldset');legacy.hidden=true;legacy.append(element('legend','Appareil historique à remplacer'));
         selection.onchange=()=>{
           const p=ticket.purchases.find(p=>p.reference===form.querySelector('input[name="purchase-'+ticket.id+'"]:checked')?.value);
           legacy.replaceChildren(element('legend','Appareil historique à remplacer'));legacy.hidden=!p||p.single_device;
           if(p&&!p.single_device)for(const d of p.devices)legacy.append(choice('legacy-'+ticket.id,d.id,d.label+' · '+date(d.last_seen_at)));
         };
         const actions=element('div',undefined,'ticket-actions'),issue=element('button',ticket.status==='issued'?'Réémettre un code':'Émettre un code','button primary-button');
         issue.type='submit';issue.disabled=!ticket.purchases.length;
         const close=element('button','Fermer le ticket','button');close.type='button';
         const output=element('div',undefined,'ticket-code');output.hidden=true;
         const feedback=element('p',undefined,'ticket-feedback');feedback.setAttribute('role','status');
         const notify=(message,error=false)=>{feedback.textContent=message;feedback.dataset.error=String(error);};
         const busy=value=>{issue.disabled=value||!ticket.purchases.length;close.disabled=value;form.setAttribute('aria-busy',String(value));};
         actions.append(issue,close);form.append(listPurchases,legacy,evidence,verify,actions,feedback,output);card.append(form);
         form.onsubmit=async e=>{
           e.preventDefault();const p=form.querySelector('input[name="purchase-'+ticket.id+'"]:checked');
           const proof=form.querySelector('input[name="evidence-'+ticket.id+'"]:checked');
           if(!p||!proof||!box.checked){notify('Sélectionnez un achat et confirmez la preuve vérifiée.',true);return;}
           if(!confirm('Émettre un code personnel valable 24 h ? Un ancien code pour cet achat sera invalidé.'))return;
           busy(true);notify('Création du code…');
           try{
             const legacyDevice=form.querySelector('input[name="legacy-'+ticket.id+'"]:checked')?.value;
             const d=await api('/api/admin/setup/tickets/'+ticket.id+'/issue',{purchase_id:p.value,evidence:proof.value,confirmed:true,legacy_device_id:legacyDevice||null});
             const code=element('code',d.code),copy=element('button','Copier','button');copy.type='button';
             copy.onclick=async()=>{try{await navigator.clipboard.writeText(code.textContent);notify('Code copié.');}catch{notify('Copiez le code affiché.',true);}};
             output.replaceChildren(element('strong','À communiquer au client vérifié (24 h)'),code,copy);output.hidden=false;
             heading.textContent='Code émis';issue.textContent='Réémettre un code';notify('Code créé. Communiquez-le manuellement au client, il ne sera plus affiché après actualisation.');
           }catch(e){notify(e.message,true);}finally{busy(false);}
         };
         close.onclick=async()=>{
           if(!confirm('Fermer ce ticket et invalider son code éventuel ?'))return;
           busy(true);notify('Fermeture du ticket…');try{await api('/api/admin/setup/tickets/'+ticket.id+'/close',{});heading.textContent='Fermé';form.remove();set('ticketStatus','Ticket fermé.');}catch(e){notify(e.message,true);busy(false);}
         };
       }
       list.append(card);
     }
   }catch(e){set('ticketStatus',e.message);}finally{ticketsLoading=false;$('ticketRefresh').disabled=false;}
 }
 $('ticketRefresh').onclick=loadTickets;
 loadTickets();
 load();
})();
