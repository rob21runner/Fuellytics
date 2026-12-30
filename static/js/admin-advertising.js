(function(){
    'use strict';
    const $=id=>document.getElementById(id);
    const number=new Intl.NumberFormat('fr-FR');
    const formatDate=new Intl.DateTimeFormat('fr-FR',{dateStyle:'medium',timeStyle:'short'});
    let original=null,action='keep',imagePath='',imageData='',previewUrl='',busy=false;
    const validLocal=value=>/^\/static\/ads\/[A-Za-z0-9][A-Za-z0-9_.-]*(?:\/[A-Za-z0-9][A-Za-z0-9_.-]*)*\.(png|jpe?g|webp|gif)$/i.test(value)&&!value.includes('..');
    function previewSafe(value){
        return validLocal(value)||/^\/api\/admin\/advertising\/creative\/[0-9a-f-]{36}$/.test(value);
    }
    function status(message,error=false){
        $('adStatus').textContent=message;
        $('adStatus').dataset.error=String(error);
    }
    function setBusy(value){
        busy=value;
        $('adFields').disabled=value;
        $('adReset').disabled=value;
        $('adForm').setAttribute('aria-busy',String(value));
    }
    function preview(){
        $('previewTitle').textContent=$('adTitle').value.trim()||'Nom du partenaire';
        $('previewText').textContent=$('adText').value.trim()||'Votre message apparaîtra ici.';
        $('adTitleCount').textContent=$('adTitle').value.length+'/100';
        $('adTextCount').textContent=$('adText').value.length+'/180';
        $('previewStatus').textContent=$('adEnabled').checked?'Diffusion prévue':'Non diffusée';
        $('previewStatus').dataset.state=$('adEnabled').checked?'ok':'';
        const img=$('previewImage');
        const src=action==='upload'?'data:image/png;base64,'+imageData:action==='remove'?'':action==='local'?imagePath:previewUrl;
        if(src&&(action==='upload'||previewSafe(src))){if(img.getAttribute('src')!==src){img.src=src;img.hidden=false;}}else{img.removeAttribute('src');img.hidden=true;}
    }
    $('previewImage').addEventListener('error',()=>{$('previewImage').hidden=true;});
    for(const id of ['adTitle','adText','adEnabled'])$(id).addEventListener('input',preview);
    function fill(data){
        original=data.campaign;action='keep';imageData='';imagePath=original.image_path||'';
        previewUrl=original.image_preview||'';
        $('adTitle').value=original.title||'';$('adText').value=original.text||'';$('adUrl').value=original.url||'';
        $('adEnabled').checked=!!original.enabled;$('adFile').value='';$('adImagePath').value=imagePath;
        $('adFileName').textContent=original.uploaded?'Visuel enregistré':imagePath?'Fichier local':'Aucun visuel';
        $('adSource').textContent=original.source==='dashboard'?'Tableau de bord'+(original.updated_at?' · '+formatDate.format(new Date(original.updated_at)):''):'Variables du serveur (.env)';
        $('adPublished').textContent=original.enabled?'Diffusée':'Non diffusée';
        $('adPublished').dataset.state=original.enabled?'ok':'';
        $('adReset').hidden=original.source!=='dashboard';
        const m=data.metrics;
        $('adImpressions').textContent=number.format(m.impressions.splash+m.impressions.station);
        $('adImpressionDetail').textContent=number.format(m.impressions.splash)+' démarrage (historique) · '+number.format(m.impressions.station)+' fiches';
        $('adClicks').textContent=number.format(m.clicks.splash+m.clicks.station);
        $('adClickDetail').textContent=number.format(m.clicks.splash)+' démarrage (historique) · '+number.format(m.clicks.station)+' fiches';
        $('adPeriod').textContent='30 derniers jours · jusqu’au '+new Date(m.to_date+'T12:00:00').toLocaleDateString('fr-FR');
        preview();status('');
        $('adContent').hidden=false;
        $('adLoading').hidden=true;$('adLoadError').hidden=true;
        return data;
    }
    async function request(method='GET',body){
        const response=await fetch('/api/admin/advertising',{method,cache:'no-store',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});
        if(!response.ok){
            let error='Enregistrement momentanément indisponible.';
            try{const data=await response.json();if(typeof data.detail==='string')error=data.detail;}catch{}
            throw new Error(error);
        }
        return response.json();
    }
    let snapshot=null;
    async function load(){
        $('adLoading').hidden=false;$('adLoadError').hidden=true;
        try{snapshot=fill(await request());}catch{$('adLoading').hidden=true;$('adLoadError').hidden=false;}
    }
    $('adRetry').onclick=load;
    $('adDiscard').onclick=()=>{if(snapshot)fill(snapshot);};
    $('adRemove').onclick=()=>{action='remove';imageData='';imagePath='';$('adFile').value='';$('adImagePath').value='';$('adFileName').textContent='Aucun visuel';preview();status('Visuel retiré de l’aperçu. Enregistrez pour appliquer.');};
    $('adLocalApply').onclick=()=>{
        const value=$('adImagePath').value.trim();
        if(!validLocal(value)){status('Ce chemin doit désigner une image sous /static/ads/.',true);return;}
        imagePath=value;action='local';imageData='';$('adFile').value='';$('adFileName').textContent='Fichier local';preview();status('Visuel local sélectionné. Enregistrez pour appliquer.');
    };
    $('adFile').onchange=async()=>{
        const file=$('adFile').files[0];
        if(!file||busy)return;
        if(!['image/png','image/jpeg','image/webp'].includes(file.type)||file.size>8_000_000){$('adFile').value='';status('Choisissez un PNG, JPEG ou WebP inférieur à 8 Mo.',true);return;}
        setBusy(true);
        const object=URL.createObjectURL(file),img=new Image();
        try{
            await new Promise((resolve,reject)=>{img.onload=resolve;img.onerror=reject;img.src=object;});
            let scale=Math.min(1,700/img.naturalWidth,400/img.naturalHeight);
            let value='';
            for(let attempt=0;attempt<6;attempt++){
                const canvas=document.createElement('canvas');
                canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
                canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
                const ctx=canvas.getContext('2d');ctx.drawImage(img,0,0,canvas.width,canvas.height);
                value=canvas.toDataURL('image/png').split(',')[1]||'';
                if(value&&value.length<=466664)break;
                scale*=.72;
            }
            if(!value||value.length>466664)throw new Error();
            action='upload';imageData=value;imagePath='';$('adImagePath').value='';$('adFileName').textContent=file.name;preview();status('Visuel préparé. Enregistrez pour le publier avec la campagne.');
        }catch{$('adFile').value='';status('Impossible de préparer cette image.',true);}
        finally{URL.revokeObjectURL(object);setBusy(false);}
    };
    $('adForm').onsubmit=async event=>{
        event.preventDefault();if(busy)return;
        if($('adEnabled').checked&&!$('adTitle').value.trim()){status('Ajoutez un titre.',true);$('adTitle').focus();return;}
        const url=$('adUrl').value.trim();
        if(($('adEnabled').checked||url)&&!url.startsWith('https://')){status('Le lien doit commencer par https://.',true);$('adUrl').focus();return;}
        setBusy(true);status('Enregistrement…');
        try{
            snapshot=fill(await request('PUT',{enabled:$('adEnabled').checked,title:$('adTitle').value,text:$('adText').value,url,image_action:action,image_path:imagePath,image_base64:imageData}));
            status('Campagne enregistrée. '+(original.enabled?'Diffusion activée.':'Diffusion désactivée.'));
        }catch(e){status(e.message,true);}
        finally{setBusy(false);}
    };
    $('adReset').onclick=async()=>{
        if(busy||!confirm(original.environment_active?'Revenir aux variables .env et réactiver la campagne configurée sur le serveur ?':'Effacer les réglages de cette campagne et revenir aux variables .env ?'))return;
        setBusy(true);
        try{snapshot=fill(await request('DELETE'));status('Configuration du serveur restaurée.');}catch(e){status(e.message,true);}finally{setBusy(false);}
    };
    load();
})();
