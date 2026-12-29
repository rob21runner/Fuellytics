/* First-party contextual banners; optional analytics remain off without consent. */
(function(){
    let analyticsOverride=null;
    function preference(){
        try{
            const raw=document.cookie.split('; ').find(v=>v.startsWith('fuellytics_privacy='))?.split('=').slice(1).join('=');
            const data=JSON.parse(atob(decodeURIComponent(raw||'').replace(/-/g,'+').replace(/_/g,'/')));
            const age=Date.now()/1000-data.at;
            return data.v===1&&typeof data.analytics==='boolean'&&age>=0&&age<=180*86400?data.analytics:null;
        }catch{return null;}
    }
    function analytics(){return analyticsOverride!==null?analyticsOverride:preference()===true;}
    function basic(){
        if(navigator.globalPrivacyControl===true||navigator.doNotTrack==='1')return false;
        const value=document.cookie.split('; ').find(v=>v.startsWith('fuellytics_audience_basic='))?.split('=')[1];
        return value==='on'||(value!=='off'&&preference()!==false);
    }
    if(!analytics())try{localStorage.removeItem('userId');}catch{}
    async function choose(allow, basicChoice=basic()){
        if(!allow){analyticsOverride=false;try{localStorage.removeItem('userId');}catch{}}
        const response=await fetch('/privacy/preferences',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({analytics:allow,basic:basicChoice})});
        if(!response.ok)throw new Error('Impossible d’enregistrer ce choix.');
        // After the response the cookie is authoritative, including changes made in other tabs.
        analyticsOverride=null;
        if(!allow)try{localStorage.removeItem('userId');}catch{}
        dispatchEvent(new CustomEvent('fuel:privacy',{detail:{analytics:analytics(),basic:basic()}}));
    }
    function showPrivacy(){
        document.getElementById('privacyDialog')?.remove();
        const dialog=document.createElement('dialog');dialog.id='privacyDialog';dialog.className='privacy-dialog';
        const title=document.createElement('h2');title.textContent='Votre confidentialité';
        const text=document.createElement('p');text.textContent='Le comptage quotidien estime le nombre de navigateurs, sans identifiant individuel ni localisation. Vous pouvez le refuser. Les statistiques détaillées restent facultatives, sans suivi publicitaire personnalisé.';
        const status=document.createElement('p');status.setAttribute('role','status');
        const actions=document.createElement('div');actions.className='privacy-actions';
        for(const [allow,simple,label] of [[false,false,'Tout refuser'],[false,true,'Comptage simple uniquement'],[true,true,'Autoriser les détails']]){
            const button=document.createElement('button');button.type='button';button.textContent=label;
            button.onclick=async()=>{try{await choose(allow,simple);dialog.close();dialog.remove();}catch(e){status.textContent=e.message;}};actions.append(button);
        }
        const close=document.createElement('button');close.type='button';close.textContent='Fermer';close.onclick=()=>{dialog.close();dialog.remove();};
        dialog.append(title,text,actions,status,close);document.body.append(dialog);dialog.showModal();
    }
    document.addEventListener('click',event=>{if(event.target.closest('[data-privacy-settings]')){event.preventDefault();showPrivacy();}});
    window.FuelPrivacy={analytics,basic,choose,show:showPrivacy};
    let config={ad_free:true,campaign:null};
    try{config=JSON.parse(document.getElementById('monetizationBootstrap')?.textContent||'null')||config;}catch{}
    const lastImpression = new Map(), observed = new Map();
    const observer = typeof IntersectionObserver === 'function' ? new IntersectionObserver(entries => {
        for (const entry of entries) {
            const box = entry.target;
            const placement = box.dataset.adPlacement;
            if (observed.get(placement) !== box || !box.isConnected) continue;
            if (placement === 'splash' && box.closest('#splashScreen')?.classList.contains('hidden')) continue;
            const key = box.dataset.adScope;
            if (entry.intersectionRatio < .5 || document.hidden || !analytics() ||
                typeof window.trackEvent !== 'function' || lastImpression.get(placement) === key) continue;
            lastImpression.set(placement, key);
            window.trackEvent('adImpression', {placement});
        }
    }, {threshold: .5}) : null;
    function observeSlot(placement, box, scope) {
        const previous = observed.get(placement);
        if (previous) observer?.unobserve(previous);
        if (!box) {
            observed.delete(placement);
            return;
        }
        box.dataset.adScope = scope;
        observed.set(placement, box);
        observer?.observe(box);
    }
    window.addEventListener('fuel:privacy', event => {
        if (event.detail.analytics) for (const [placement, box] of observed) {
            if (box.isConnected) observeSlot(placement, box, box.dataset.adScope);
        }
    });
    function slot(placement){
        if(config.ad_free||!config.campaign)return null;
        const ad=config.campaign,box=document.createElement('aside');box.className='ad-slot';box.dataset.adPlacement=placement;box.setAttribute('aria-label','Publicité');
        const label=document.createElement('small');label.textContent='Publicité';
        const link=document.createElement('a');link.href=ad.url;link.target='_blank';link.rel='sponsored noopener noreferrer';link.referrerPolicy='no-referrer';
        link.addEventListener('click',()=>{if(analytics())window.trackEvent?.('adClick',{placement});});
        if(ad.image){const img=document.createElement('img');img.src=ad.image;img.alt='';img.width=300;img.height=70;link.append(img);}
        const title=document.createElement('strong');title.textContent=ad.title;link.append(title);
        if(ad.text){const text=document.createElement('span');text.textContent=ad.text;link.append(text);}
        const top=document.createElement('div');top.className='ad-label';
        const remove=document.createElement('a');remove.href='/account';remove.textContent='Sans pub · 2 €';top.append(label,remove);
        box.append(top,link);return box;
    }
    function appendStation(container){
        container.querySelector('[data-ad-placement=station]')?.remove();
        const ad=slot('station');if(ad)container.append(ad);
        observeSlot('station', ad, container.dataset.adScope || '0');
    }
    const splash=document.getElementById('splashScreen');
    if(splash&&!splash.classList.contains('hidden')){
        const ad=slot('splash');if(ad)splash.append(ad);
        observeSlot('splash', ad, 'splash');
    }
    document.addEventListener('visibilitychange',async()=>{
        if(document.hidden||!document.getElementById('map'))return;
        try{
            const response=await fetch('/monetization/status',{cache:'no-store'});if(!response.ok)throw new Error();
            config=await response.json();
            document.querySelectorAll('[data-ad-placement]').forEach(el=>el.remove());
            observeSlot('station', null);
            const panel=document.getElementById('historyBox');if(panel&&!panel.hidden)appendStation(document.getElementById('stationInfo'));
        }catch{document.querySelectorAll('[data-ad-placement]').forEach(el=>el.remove());observeSlot('station', null);}
    });
    window.FuelMonetization={appendStation};
})();
