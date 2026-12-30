/* Only manual slots. The Google CMP uses the paused AdSense tag; never
   invent a TC string, infer ad consent from audience consent, or request
   ads before receiving an affirmative TCF response. */
(() => {
    'use strict';
    const box=document.querySelector('[data-network-ad]');
    if(!box)return;
    const placement=box.dataset.networkAd, start=box.querySelector('.network-ad-start'),
        status=box.querySelector('.network-ad-status'), space=box.querySelector('.network-ad-space');
    const sessionKey='fuellytics_adsense_cmp_requested';
    let config=null, loading=false, scriptLoaded=false, requested=false, servedOnce=false, listenerReady=false,
        permitted=false, generation=0, deadline=0, listenerId;
    function remember(value){
        try{if(value)sessionStorage.setItem(sessionKey,'1');else sessionStorage.removeItem(sessionKey);}catch{}
    }
    function previouslyRequested(){try{return sessionStorage.getItem(sessionKey)==='1';}catch{return false;}}
    function paused(){
        if(window.adsbygoogle)window.adsbygoogle.pauseAdRequests=1;
    }
    function suppress(message=''){
        permitted=false;generation++;paused();
        space.replaceChildren();requested=false;
        status.textContent=message;
    }
    function privacySignal(){return navigator.globalPrivacyControl===true||navigator.doNotTrack==='1';}
    function consent(data, success){
        // TCF event values and Google vendor ID 755. NPA does not eliminate
        // the need for consent to device storage. Require all applicable
        // basic-ad legal bases (consent or legitimate interest where allowed).
        if(!success||!data||data.cmpStatus!=='loaded'||data.gdprApplies!==true||
            !['tcloaded','useractioncomplete'].includes(data.eventStatus)||!data.tcString)return false;
        const p=data.purpose||{},v=data.vendor||{};
        if(p.consents?.[1]!==true||v.consents?.[755]!==true)return false;
        return [2,7,9,10].every(id => {
            const restriction=data.publisher?.restrictions?.[id]?.[755];
            if(restriction===0)return false;
            const viaConsent=p.consents?.[id]===true&&v.consents?.[755]===true;
            const viaInterest=p.legitimateInterests?.[id]===true&&v.legitimateInterests?.[755]===true;
            return restriction===1?viaConsent:restriction===2?viaInterest:viaConsent||viaInterest;
        });
    }
    async function eligibility(){
        if(privacySignal())return null;
        try{
            const r=await fetch('/ads/adsense/'+encodeURIComponent(placement),{cache:'no-store',credentials:'same-origin'});
            if(!r.ok)return null;
            const c=(await r.json()).configuration;
            return c&&/^ca-pub-[0-9]{16}$/.test(c.publisher)&&/^[0-9]{1,20}$/.test(c.slot)?c:null;
        }catch{return null;}
    }
    function same(c){return c&&config&&c.publisher===config.publisher&&c.slot===config.slot;}
    async function showAd(){
        if(!permitted||requested||space.clientWidth<250)return;
        if(servedOnce){status.textContent='Votre choix est enregistré. Il sera appliqué à la page suivante.';return;}
        const token=++generation;
        const current=await eligibility();
        if(token!==generation||!permitted)return;
        if(!same(current)){suppress();box.hidden=true;return;}
        if(!scriptLoaded||requested||!window.adsbygoogle)return;
        const unit=document.createElement('ins');
        unit.className='adsbygoogle';
        unit.style.display='block';
        unit.style.width='100%';
        unit.style.height='90px';
        unit.dataset.adClient=config.publisher;
        unit.dataset.adSlot=config.slot;
        // Fixed-height responsive horizontal unit; no expanding full-width.
        unit.dataset.adFormat='horizontal';
        unit.dataset.fullWidthResponsive='false';
        space.append(unit);
        requested=true;servedOnce=true;
        try{
            window.adsbygoogle.requestNonPersonalizedAds=1;
            window.adsbygoogle.pauseAdRequests=0;
            window.adsbygoogle.push({});
            status.textContent='Annonce contextuelle · vous pouvez modifier votre choix.';
            remember(true);
        }catch{suppress('Publicité indisponible.');}
    }
    function receive(data, success){
        if(data?.listenerId!==undefined)listenerId=data.listenerId;
        if(data?.eventStatus==='cmpuishown'){
            suppress('Le choix publicitaire est ouvert.');return;
        }
        if(!consent(data,success)||privacySignal()){
            suppress('Aucune annonce demandée sans consentement.');
            remember(false);return;
        }
        permitted=true;remember(true);start.textContent='Modifier mon choix publicitaire';
        showAd();
    }
    function connectTCF(){
        if(listenerReady)return;
        if(typeof window.__tcfapi==='function'){
            try{
                window.__tcfapi('addEventListener',2,receive);
                listenerReady=true;
                start.textContent='Modifier mon choix publicitaire';
                return;
            }catch{}
        }
        if(Date.now()<deadline)setTimeout(connectTCF,200);
        else{status.textContent='Consentement indisponible. Aucune annonce ne sera demandée.';start.disabled=false;}
    }
    async function begin(){
        if(loading)return;
        if(scriptLoaded){
            // The provider exposes its certified revocation UI after ready.
            suppress('Ouverture du choix publicitaire…');
            if(typeof window.googlefc?.showRevocationMessage==='function'){
                remember(false);window.googlefc.showRevocationMessage();
            }else{
                status.textContent='Le module de consentement est indisponible. Rechargez la page pour réessayer.';
            }
            return;
        }
        loading=true;start.disabled=true;status.textContent='Chargement du choix publicitaire…';
        config=await eligibility();
        if(!config){box.hidden=true;loading=false;return;}
        window.adsbygoogle=window.adsbygoogle||[];
        window.adsbygoogle.pauseAdRequests=1;
        window.adsbygoogle.requestNonPersonalizedAds=1;
        // The script is needed to show Google's certified consent UI.
        // Paused before insertion, no <ins>, no push and Auto ads off.
        const script=document.createElement('script');
        script.async=true;
        script.crossOrigin='anonymous';
        script.setAttribute('data-privacy-treatments','disablePersonalization');
        script.src='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='+config.publisher;
        script.onload=()=>{
            scriptLoaded=true;loading=false;start.disabled=false;
            deadline=Date.now()+15000;connectTCF();
        };
        script.onerror=()=>{
            script.remove();loading=false;start.disabled=false;
            suppress('Publicité indisponible. Les prix restent accessibles.');
        };
        document.head.append(script);
    }
    start.addEventListener('click',begin);
    if(privacySignal()){box.hidden=true;return;}
    // Only resume a previous affirmative consent in the same tab; a fresh
    // certified TCF result is still mandatory on every navigation.
    if(previouslyRequested())begin();
    addEventListener('pageshow',e=>{
        if(e.persisted){paused();remember(false);location.reload();}
    });
    document.addEventListener('visibilitychange',async()=>{
        if(document.visibilityState!=='visible'||!config)return;
        if(!same(await eligibility())){suppress();box.hidden=true;remember(false);}
    });
    addEventListener('pagehide',()=>{
        paused();
        if(listenerId!==undefined&&typeof window.__tcfapi==='function'){
            try{window.__tcfapi('removeEventListener',2,()=>{},listenerId);}catch{}
        }
    });
})();
