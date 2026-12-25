/* Local station IDs only. Prices and availability always come from the API. */
(function (root) {
    'use strict';
    const KEY='fuellytics.favorites.v1', LIMIT=50;
    function normalize(value) {
        if (!Array.isArray(value)) return [];
        return [...new Set(value.filter(id=>Number.isSafeInteger(id)&&id>0))].slice(0,LIMIT);
    }
    function createStore(storage, changed=()=>{}) {
        let ids=[];
        function reload() {
            try {ids=normalize(JSON.parse(storage.getItem(KEY)||'[]'));} catch {ids=[];}
            return [...ids];
        }
        reload();
        return {
            list:()=>[...ids], has:id=>ids.includes(id), reload,
            toggle(id) {
                if (!Number.isSafeInteger(id)||id<=0) throw new Error('Station invalide.');
                // Preserve saves made by another tab before mutating this list.
                reload();
                const next=ids.includes(id)?ids.filter(value=>value!==id):[...ids,id];
                if (next.length>LIMIT) throw new Error('Vous pouvez conserver jusqu’à 50 favoris.');
                try {storage.setItem(KEY,JSON.stringify(next));}
                catch {throw new Error('Enregistrement impossible sur cet appareil.');}
                ids=next;changed();return ids.includes(id);
            }
        };
    }
    if (typeof module!=='undefined'&&module.exports) module.exports={normalize,createStore,KEY,LIMIT};
    if (!root.document) return;
    let storage;
    try {storage=root.localStorage;} catch {storage={getItem:()=>null,setItem:()=>{throw new Error();}};}
    const store=createStore(storage,()=>root.dispatchEvent(new Event('favoriteschange')));
    const A=root.FuelPriceAlerts,alerts=A.createStore(storage);
    const node=(tag,text,className)=>{
        const el=document.createElement(tag);if(text!==undefined)el.textContent=text;
        if(className)el.className=className;return el;
    };
    const dialog=node('dialog',undefined,'favorites-dialog');
    dialog.setAttribute('aria-labelledby','favoritesTitle');
    const head=node('div',undefined,'favorites-heading'),title=node('h2','Mes favoris');title.id='favoritesTitle';
    const close=node('button','×','favorites-close');close.type='button';close.setAttribute('aria-label','Fermer les favoris');
    close.addEventListener('click',()=>dialog.close());head.append(title,close);
    const info=node('p','Enregistrés sur cet appareil.','favorites-note');
    const feedback=node('p',undefined,'favorites-note');feedback.setAttribute('role','status');
    const alertControls=node('div',undefined,'favorite-notifications');
    const push=root.FuelPriceNotifications?.init(alertControls,()=>alerts.list());
    const list=node('div',undefined,'favorites-list');dialog.append(head,info,alertControls,feedback,list);document.body.append(dialog);
    let config,controller,version=0;
    dialog.addEventListener('close',()=>{version++;controller?.abort();});
    dialog.addEventListener('keydown',event=>{if(event.key==='Escape')event.stopPropagation();});
    function message(error) {feedback.textContent=error.message;}
    function alertEditor(id,fuel,row){
        const editor=node('details',undefined,'price-alert-editor');
        const summary=node('summary','Alerte de prix');
        const form=node('form',undefined,'price-alert-form');
        const label=node('label',`M’avertir sous (€/L) · ${root.FuelMap.names[fuel]}`);
        const input=node('input');input.type='text';input.inputMode='decimal';input.maxLength=5;input.placeholder='1,800';
        input.id=`alert-${id}-${fuel}`;label.htmlFor=input.id;input.setAttribute('aria-describedby',input.id+'-status');
        const save=node('button','Enregistrer'),remove=node('button','Supprimer');save.type='submit';remove.type='button';
        const state=node('p',undefined,'price-alert-state');state.id=input.id+'-status';state.setAttribute('role','status');
        const hit=node('p',undefined,'price-alert-hit');hit.setAttribute('role','status');
        function update(){
            const threshold=alerts.get(id,fuel);
            summary.textContent=threshold===null?'Alerte de prix':`Alerte sous ${A.format(threshold)} €/L`;
            input.value=threshold===null?'':A.format(threshold);remove.hidden=threshold===null;
            const reached=A.reached(row,threshold);hit.hidden=!reached;
            hit.textContent=reached?`Seuil atteint · ${root.FuelMap.price(row.price)} €/L`:'';
            state.textContent=threshold===null?'':!row?.price_alert_eligible?'Alerte enregistrée · en attente d’un prix disponible et récent.':reached?'Le prix est sous votre seuil.':'Alerte enregistrée · seuil non atteint.';
        }
        form.addEventListener('submit',event=>{
            event.preventDefault();
            try{alerts.set(id,fuel,A.parseThreshold(input.value));update();push?.changed();}
            catch(error){state.textContent=error.message;input.focus();}
        });
        remove.addEventListener('click',()=>{try{alerts.remove(id,fuel);update();push?.changed();state.textContent='Alerte supprimée.';}catch(error){state.textContent=error.message;}});
        form.append(label,input,save,remove,state);editor.append(summary,form);update();
        return {editor,hit};
    }
    function button(detail) {
        const el=node('button',undefined,'favorite-toggle');el.type='button';el.dataset.favoriteId=String(detail.id);
        function update() {
            const saved=store.has(detail.id);
            el.textContent=saved?'★':'☆';el.setAttribute('aria-pressed',String(saved));
            el.setAttribute('aria-label',saved?'Retirer des favoris':'Ajouter aux favoris');el.title=el.getAttribute('aria-label');
        }
        el.addEventListener('click',()=>{try {store.toggle(detail.id);} catch(error) {
            if(!dialog.open)dialog.showModal();message(error);
        }});
        update();return el;
    }
    async function refresh() {
        if (!dialog.open||!config) return;
        controller?.abort();controller=new AbortController();const requestController=controller,current=++version;
        const ids=store.list(),fuel=config.getFuel();feedback.textContent='';list.replaceChildren();
        if (!ids.length) {feedback.textContent='Ouvrez une station et touchez l’étoile pour la retrouver ici.';return;}
        feedback.textContent='Actualisation des favoris…';
        const params=new URLSearchParams({fuel});ids.forEach(id=>params.append('ids',id));
        const timer=setTimeout(()=>requestController.abort(),12000);
        try {
            const response=await fetch('/stations/saved?'+params,{signal:requestController.signal,cache:'no-store'});
            if (!response.ok) throw new Error();
            const rows=await response.json();
            if (current!==version||!dialog.open) return;
            feedback.textContent='';info.textContent=`${root.FuelMap.names[fuel]} · Enregistrés sur cet appareil.`;
            const byId=new Map(rows.map(row=>[row.id,row]));
            for (const id of ids) {
                const row=byId.get(id),item=node('div',undefined,'favorite-row');
                const open=node('button',undefined,'favorite-open');open.type='button';
                open.append(node('strong',row?.brand||'Station-service'),node('span',row?[row.address,row.city].filter(Boolean).join(' · '):'Station introuvable'));
                if (row) {
                    const state=row.is_sold===null?'Informations indisponibles pour ce carburant':!row.is_sold?'Carburant non distribué':root.FuelMap.status(row);
                    const price=row.price!=null?`${root.FuelMap.price(row.price)} €/L · `:'';
                    open.append(node('span',price+state,'favorite-status'));
                    if(row.price_updated_at)open.append(node('small',`${row.price_stale?'Prix ancien · ':''}Prix du ${root.FuelMap.date(row.price_updated_at)}`));
                    if(row.opening_label)open.append(node('small',row.opening_label));
                    open.addEventListener('click',()=>{dialog.close();config.onStation(row);});
                } else open.disabled=true;
                const remove=node('button','×','favorite-remove');remove.type='button';
                remove.setAttribute('aria-label',`Retirer ${row?.brand||'cette station'} des favoris`);
                remove.addEventListener('click',()=>{try {store.toggle(id);} catch(error) {message(error);}});
                const alert=alertEditor(id,fuel,row);
                item.append(open,remove,alert.hit,alert.editor);list.append(item);
            }
        } catch(error) {
            if(current===version&&dialog.open) {
                feedback.textContent='Prix momentanément indisponibles. Vos favoris sont conservés.';
                const retry=node('button','Réessayer','favorites-retry');retry.type='button';retry.addEventListener('click',refresh);list.append(retry);
            }
        } finally {clearTimeout(timer);}
    }
    root.addEventListener('favoriteschange',()=>{
        try{if(alerts.prune(store.list()))push?.changed();}catch(error){message(error);}
        document.querySelectorAll('[data-favorite-id]').forEach(el=>{
            const saved=store.has(Number(el.dataset.favoriteId));el.textContent=saved?'★':'☆';
            el.setAttribute('aria-pressed',String(saved));
            el.setAttribute('aria-label',saved?'Retirer des favoris':'Ajouter aux favoris');el.title=el.getAttribute('aria-label');
        });
        const launch=document.getElementById('showFavorites');
        if(launch)(launch.querySelector('span')||launch).textContent=`Favoris${store.list().length?' ('+store.list().length+')':''}`;
        refresh();
    });
    root.addEventListener('storage',event=>{
        if(event.key===KEY||event.key===null){store.reload();root.dispatchEvent(new Event('favoriteschange'));}
        else if(event.key===A.KEY){refresh();push?.changed();}
    });
    root.FuelFavorites={button,init(options){
        config=options;const launch=document.getElementById('showFavorites');
        function openFavorites(){
            if(dialog.open)return;
            dialog.showModal();
            refresh();
            push?.open();
        }
        launch.addEventListener('click',openFavorites);
        navigator.serviceWorker?.addEventListener('message',event=>{
            if(event.data?.type==='fuellytics:open-favorites')openFavorites();
        });
        if(location.hash==='#favoris')openFavorites();
        document.getElementById('fuelSelect').addEventListener('change',()=>queueMicrotask(refresh));
        root.dispatchEvent(new Event('favoriteschange'));
    }};
})(typeof window==='undefined'?globalThis:window);
