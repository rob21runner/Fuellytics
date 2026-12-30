(() => {
    'use strict';
    const $ = id => document.getElementById(id);
    const fields = {publisher:'networkPublisher', station_slot:'networkStation', city_slot:'networkCity',
        approved:'networkApproved', cmp_ready:'networkCMP', manual_only:'networkManual', enabled:'networkEnabled'};
    function feedback(text, error=false) {
        $('networkFeedback').textContent=text;
        $('networkFeedback').dataset.error=String(error);
    }
    function display(r) {
        for(const [key,id] of Object.entries(fields)){
            const field=$(id); if(field.type==='checkbox')field.checked=r.settings[key]===true;else field.value=r.settings[key]||'';
        }
        $('networkState').textContent=r.ready?'Autorisé':r.environment_ready?'En attente / désactivé':'Verrou serveur actif';
        $('networkState').dataset.state=r.ready?'ok':'';
    }
    async function request(method='GET', value) {
        const response=await fetch('/api/admin/adsense',{method,cache:'no-store',
            headers:value?{'Content-Type':'application/json'}:{},body:value?JSON.stringify(value):undefined});
        if(!response.ok){let msg='Configuration inaccessible.';try{msg=(await response.json()).detail||msg;}catch{}throw Error(msg);}
        return response.json();
    }
    let busy=false;
    async function load() {
        if(busy)return;busy=true;$('networkFields').disabled=true;feedback('Chargement…');
        try{display(await request());feedback('Configurez les blocs dans Google AdSense puis renseignez leurs identifiants.');}
        catch(e){feedback(e.message,true);}
        finally{$('networkFields').disabled=false;busy=false;}
    }
    $('networkRetry').addEventListener('click',load);
    $('networkForm').addEventListener('submit',async e=>{
        e.preventDefault();if(busy)return;busy=true;
        const value={};for(const [key,id] of Object.entries(fields)){const f=$(id);value[key]=f.type==='checkbox'?f.checked:f.value.trim();}
        $('networkFields').disabled=true;feedback('Enregistrement…');
        try{display(await request('PUT',value));feedback('Configuration enregistrée.');}catch(e){feedback(e.message,true);}
        finally{$('networkFields').disabled=false;busy=false;}
    });
    load();
})();
