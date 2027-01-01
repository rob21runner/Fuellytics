(function(){
    const query=new URLSearchParams(location.search),hash=new URLSearchParams(location.hash.slice(1));
    let magic=hash.get('magic'),session=query.get('session_id'),requestKey=crypto.randomUUID();
    const pendingKey='fuellytics_pending_checkout';
    try{if(!session)session=sessionStorage.getItem(pendingKey);else if(/^cs_[A-Za-z0-9_]+$/.test(session))sessionStorage.setItem(pendingKey,session);}catch{}
    if(session&&!/^cs_[A-Za-z0-9_]+$/.test(session))session=null;
    function clearPending(){session=null;try{sessionStorage.removeItem(pendingKey);}catch{}}
    let paymentMode=null,checkoutReady=false,supportExpanded=false;
    history.replaceState(null,'','/account');
    const $=id=>document.getElementById(id);
    async function readApiResponse(response,fallback='Demande momentanément indisponible. Réessayez.'){
        const type=(response.headers.get('content-type')||'').split(';')[0].trim().toLowerCase();
        if(type!=='application/json'&&!type.endsWith('+json'))throw new Error(fallback);
        let data;try{data=await response.json();}catch{throw new Error(fallback);}
        if(!data||typeof data!=='object'||Array.isArray(data))throw new Error(fallback);
        if(!response.ok){const error=new Error(typeof data.detail==='string'?data.detail:typeof data.detail?.message==='string'?data.detail.message:fallback);error.detail=data.detail;throw error;}
        return data;
    }
    async function api(path,body){
        const response=await fetch(path,{method:body===undefined?'GET':'POST',cache:'no-store',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
        return readApiResponse(response);
    }
    function row(device,current=false){
        const box=document.createElement('div');box.className='device-row';const copy=document.createElement('div');
        const name=document.createElement('strong');name.textContent=device.label+(current?' · cet appareil':'');
        const date=document.createElement('small');date.textContent='Dernière utilisation : '+new Date(device.last_seen_at).toLocaleDateString('fr-FR');copy.append(name,date);box.append(copy);return box;
    }
    $('manageExistingPurchase').onclick=()=>{supportExpanded=true;$('purchaseSupportControls').hidden=false;$('restorePrompt').hidden=true;$('manageExistingPurchase').setAttribute?.('aria-expanded','true');$('autoRecoveryEmail').focus?.();};
    $('createProfile').onclick=async()=>{const btn=$('createProfile');btn.disabled=true;try{await api('/account/profile',{});await load();}catch(e){$('profileStatus').textContent=e.message;}finally{btn.disabled=false;}};
    $('copyProfileReference').onclick=async()=>{try{await navigator.clipboard.writeText($('profileReference').textContent);$('profileStatus').textContent='Référence copiée.';}catch{$('profileStatus').textContent='Copiez la référence affichée.';}};
    async function load(){
        const state=await api('/monetization/status');
        paymentMode=state.payment_mode;const offer=state.purchase_offer_enabled!==false;checkoutReady=offer&&state.checkout_ready;
        $('purchaseCard').hidden=!offer&&!state.account&&!session;
        $('profileIdentity').hidden=!state.profile_reference;$('profileReference').textContent=state.profile_reference||'';
        $('createProfile').hidden=Boolean(state.profile_reference);
        $('profileStatus').textContent=state.gift_ad_free?'Sans Pub offert et actif sur ce profil.':state.profile_reference?'Référence prête.':' ';
        $('purchasePrice').hidden=!offer;$('purchaseDescription').hidden=!offer;
        const showSupport=offer||supportExpanded||Boolean(state.account)||Boolean(magic)||Boolean(session);
        $('purchaseSupportControls').hidden=!showSupport;$('restorePrompt').hidden=showSupport;
        $('accessBadge').textContent=state.gift_ad_free?'Sans Pub offert':state.ad_free?'Sans Pub actif':'Version gratuite';$('accessBadge').dataset.active=String(state.ad_free);
        $('supportIdentity').hidden=!state.account?.support_reference;
        $('supportId').textContent=state.account?.support_reference||'';
        $('acceptSalesTerms').closest?.('.legal-consent')?.toggleAttribute('hidden',!offer||state.ad_free||Boolean(session));$('buyAdFree').hidden=!offer||state.ad_free||Boolean(session);$('buyAdFree').disabled=!checkoutReady||Boolean(session)||!$('acceptSalesTerms').checked;
        $('paymentMode').hidden=!offer||state.payment_mode!=='test'||!state.checkout_ready;
        $('purchaseStatus').textContent=state.ad_free?'Sans publicité activé sur cet appareil.':state.checkout_ready?'Paiement sécurisé · achat unique, sans abonnement.':'L’achat n’est pas encore disponible.';
        $('sendRecovery').disabled=!state.recovery_ready;
        $('sendEmailRecovery').disabled=!state.automatic_recovery_ready;
        if(!state.automatic_recovery_ready)$('emailRecoveryStatus').textContent='La récupération automatique n’est pas encore disponible. Utilisez l’assistance ci-dessous.';
        if(!state.recovery_ready)$('recoveryStatus').textContent='L’assistance n’est pas encore configurée.';
        $('devicesSection').hidden=!state.account;$('devicesList').replaceChildren();
        if(state.account){
            $('accountEmail').textContent='Achat associé à ce navigateur.'; $('autoRecoveryEmail').value=state.account.email; $('recoveryEmail').value=state.account.email; $('recoveryReference').value=state.account.support_reference;
            $('verifyEmailNote').hidden=!state.account.legacy;
            for(const device of state.account.devices){
                const box=row(device,device.id===state.account.current_device_id),button=document.createElement('button');button.type='button';button.textContent='Révoquer';
                button.onclick=async()=>{if(!confirm('Désactiver Sans Pub sur cet appareil ? Vous pourrez récupérer votre achat par e-mail.'))return;try{await api('/account/devices/'+encodeURIComponent(device.id)+'/revoke',{});await load();}catch(e){$('purchaseStatus').textContent=e.message;}};box.append(button);$('devicesList').append(box);
            }
        }
        return state;
    }
    $('copySupportId').onclick=async()=>{try{await navigator.clipboard.writeText($('supportId').textContent);$('purchaseStatus').textContent='Référence copiée.';}catch{$('purchaseStatus').textContent='Copiez la référence affichée.';}};
    $('acceptSalesTerms').onchange=()=>{$('buyAdFree').disabled=!checkoutReady||Boolean(session)||!$('acceptSalesTerms').checked;};
    $('buyAdFree').onclick=async()=>{
        if(!$('acceptSalesTerms').checked)return;
        $('buyAdFree').disabled=true;
        try{
            const response=await fetch('/billing/checkout',{method:'POST',headers:{'Idempotency-Key':requestKey,'X-Legal-Terms-Version':'2027-01-01'}});
            const data=await readApiResponse(response,'Le paiement est momentanément indisponible. Réessayez.');
            if(data.activation_session_id){session=data.activation_session_id;try{sessionStorage.setItem(pendingKey,session);}catch{}await confirmPayment();return;}
            const url=new URL(data.url);if(url.protocol!=='https:'||url.hostname!=='checkout.stripe.com')throw new Error('Adresse de paiement invalide.');
            if(paymentMode==='test'||paymentMode==='live')window.trackEvent?.('checkoutStart',{mode:paymentMode});
            location.assign(url.href);
        }catch(e){$('purchaseStatus').textContent=e.message;$('buyAdFree').disabled=!checkoutReady||!$('acceptSalesTerms').checked;}
    };
    $('emailRecoveryForm').onsubmit=async event=>{
        event.preventDefault();$('sendEmailRecovery').disabled=true;
        $('emailRecoveryStatus').textContent='Envoi en cours…';
        try{const result=await api('/account/recovery',{email:$('autoRecoveryEmail').value.trim()});$('emailRecoveryStatus').textContent=result.message;}
        catch(e){$('emailRecoveryStatus').textContent=e.message;}
        finally{$('sendEmailRecovery').disabled=false;}
    };
    $('recoveryForm').onsubmit=async event=>{
        event.preventDefault();$('sendRecovery').disabled=true;
        try{const reference=$('recoveryReference').value.trim();const result=await api('/account/support',{email:$('recoveryEmail').value,details:$('recoveryDetails').value,reference:reference||null});$('recoveryStatus').textContent=result.message;$('ticketId').textContent=result.ticket_reference;$('ticketIdentity').hidden=false;}
        catch(e){$('recoveryStatus').textContent=e.message;}
        finally{$('sendRecovery').disabled=false;}
    };
    $('copyTicketId').onclick=async()=>{try{await navigator.clipboard.writeText($('ticketId').textContent);$('recoveryStatus').textContent='Référence copiée.';}catch{$('recoveryStatus').textContent='Copiez la référence affichée.';}};
    $('transferForm').onsubmit=async event=>{
        event.preventDefault();$('transferSubmit').disabled=true;
        try{await api('/account/transfer',{code:$('transferCode').value.trim()});clearPending();$('transferCode').value='';$('transferStatus').textContent='Sans Pub réactivé.';await load();}
        catch(e){$('transferStatus').textContent=e.message;}finally{$('transferSubmit').disabled=false;}
    };
    let recoveryBusy=false;
    function recoveryChoice(label,subtitle,action){
        const box=document.createElement('div');box.className='device-row recovery-choice';
        const copy=document.createElement('div'),name=document.createElement('strong'),info=document.createElement('small');
        name.textContent=label;info.textContent=subtitle;copy.append(name,info);
        const button=document.createElement('button');button.type='button';button.textContent='Restaurer ici';
        button.onclick=action;box.append(copy,button);$('replaceDevices').append(box);
    }
    function busy(value){
        recoveryBusy=value;$('activateMagic').disabled=value;
        for(const button of $('replaceDevices').querySelectorAll('button'))button.disabled=value;
    }
    async function showRecovery(){
        if(recoveryBusy)return;busy(true);$('magicStatus').textContent='Recherche de vos achats…';
        try{
            const data=await api('/account/recovery/options',{token:magic});
            $('replaceDevices').replaceChildren();
            for(const purchase of data.purchases){
                const date=new Date(purchase.paid_at).toLocaleDateString('fr-FR',{dateStyle:'medium'});
                recoveryChoice('Achat du '+date, (purchase.device||'Aucun appareil actif')+' · Réf. '+purchase.id.slice(0,8),
                    ()=>activate({purchase_id:purchase.id}));
            }
            if(data.legacy)recoveryChoice('Achat historique','Votre accès existant',()=>activate({legacy:true}));
            $('magicStatus').textContent=data.purchases.length||data.legacy?'Choisissez votre achat. L’ancien navigateur lié à cet achat perdra Sans Pub.':'Aucun achat actif. Contactez l’assistance si nécessaire.';
        }catch(e){$('magicStatus').textContent=e.message;}
        finally{busy(false);}
    }
    async function activate(choice){
        if(recoveryBusy)return;busy(true);$('magicStatus').textContent='Restauration en cours…';
        try{
            await api('/account/activate',{token:magic,...choice});magic=null;clearPending();
            $('magicActivation').hidden=true;await load();$('purchaseStatus').textContent='Sans Pub réactivé sur cet appareil.';
        }catch(e){
            if(e.detail?.code==='device_limit'){
                $('replaceDevices').replaceChildren();
                for(const device of e.detail.devices)recoveryChoice(device.label,'Dernière utilisation : '+new Date(device.last_seen_at).toLocaleDateString('fr-FR'),()=>activate({legacy:true,replace_device_id:device.id}));
            }
            $('magicStatus').textContent=e.message;
        }finally{busy(false);}
    }
    $('activateMagic').onclick=showRecovery;
    if(magic)$('magicActivation').hidden=false;
    async function confirmPayment(){
        $('buyAdFree').hidden=true;$('buyAdFree').disabled=true;
        const message='Si vous avez été débité, ne payez pas une seconde fois. Conservez votre preuve de paiement et ouvrez un ticket ci-dessous, même sans référence d’achat.';
        try{
            for(let attempt=0;attempt<15;attempt++){
                const result=await api('/billing/activate',{session_id:session});
                if(!result.pending){clearPending();await load();return;}
                $('purchaseStatus').textContent='Confirmation du paiement en cours.';
                await new Promise(resolve=>setTimeout(resolve,1000));
            }
            $('purchaseStatus').textContent='La confirmation prend plus de temps. '+message;
        }catch(e){$('purchaseStatus').textContent=e.message+' '+message;}
    }
    load().then(()=>session?confirmPayment():null).catch(e=>{$('purchaseStatus').textContent=session?'Activation indisponible. Si vous avez payé, ne payez pas à nouveau ; ouvrez un ticket avec votre adresse de paiement.':e.message;});
})();
