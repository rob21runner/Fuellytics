/* Explicit trip comparison; vehicle settings stay local, coordinates never go to analytics. */
(function () {
    const U=FuelMap, R=FuelTripRouting, KEY='fuellytics.vehicle.v1';
    let pending=null;
    function node(tag,cls,text) {const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
    function preferences() {
        let p={};try {p=JSON.parse(localStorage.getItem(KEY)||'{}')||{};}catch{}
        return {consumption:Number.isFinite(p.consumption)&&p.consumption>0&&p.consumption<=50?p.consumption:6.5,
            liters:Number.isFinite(p.liters)&&p.liters>0&&p.liters<=200?p.liters:30,
            radius:[5,10,20,30].includes(p.radius)?p.radius:10};
    }
    async function json(url,options={},signal) {
        const controller=new AbortController(),cancel=()=>controller.abort();
        if(signal?.aborted)controller.abort();else signal?.addEventListener('abort',cancel,{once:true});
        const timer=setTimeout(cancel,20000);
        try {
            const r=await fetch(url,{...options,signal:controller.signal});
            if(!r.ok) {let message='Calcul momentanément indisponible.';try {const d=await r.json();if(typeof d.detail==='string')message=d.detail;}catch{}throw new Error(message);}
            return {data:await r.json(),truncated:r.headers.get('X-Results-Truncated')==='true'};
        } finally {clearTimeout(timer);signal?.removeEventListener('abort',cancel);}
    }
    function money(n) {return n.toLocaleString('fr-FR',{minimumFractionDigits:2,maximumFractionDigits:2})+' €';}
    function km(n) {return n.toLocaleString('fr-FR',{maximumFractionDigits:1})+' km';}
    function gps(detail) {
        const [lat,lon]=[detail.location.lat,detail.location.lon];
        return [['Google Maps',`https://www.google.com/maps/dir/?${new URLSearchParams({api:'1',destination:`${lat},${lon}`,travelmode:'driving'})}`],
            ['Waze',`https://www.waze.com/ul?${new URLSearchParams({ll:`${lat},${lon}`,navigate:'yes'})}`],
            ['Apple Plans',`https://maps.apple.com/?${new URLSearchParams({daddr:`${lat},${lon}`,dirflg:'d'})}`]];
    }
    function create(detail,fuel,{onStation,onNavigation,getCenter}) {
        pending?.abort();
        const selected=detail.fuels.find(row=>row.fuel===fuel),prefs=preferences();
        const comparisonPrice=R.priceForComparison(selected,{allowStalePrices:true});
        const closedSelected=detail.opening_state==='closed';
        const canCompareSelected=!!comparisonPrice&&!closedSelected;
        const section=node('details','station-section trip-section');section.id='tripCalculator';
        section.append(node('summary','',canCompareSelected?'Calculer si ça vaut le détour':'Comparer les stations autour'));
        if(!canCompareSelected)section.append(node('p','trip-notice trip-exclusion',closedSelected?'Cette station est fermée selon les horaires. La comparaison recherche des alternatives ouvertes.':'Cette station n’a pas de prix actuel exploitable. Elle sera exclue du classement ; vous pouvez comparer les stations voisines.'));
        if(comparisonPrice?.comparison_price_is_old)section.append(node('p','trip-notice trip-price-warning',`Calcul basé sur le dernier prix connu : ${U.price(comparisonPrice.price)} €/L · ${U.date(comparisonPrice.comparison_price_updated_at)}. Le tarif à la pompe peut avoir changé.`));
        const form=node('form','trip-form');
        const grid=node('div','trip-inputs');
        function number(label,value,min,max,step) {
            const field=node('label','trip-field',label),input=node('input');input.type='number';input.inputMode='decimal';
            input.value=value;input.min=min;input.max=max;input.step=step;input.required=true;field.append(input);grid.append(field);return input;
        }
        const consumption=number('Conso. (L/100 km)',prefs.consumption,.1,50,.1),liters=number('Litres à acheter',prefs.liters,1,200,1);
        function choice(label,options,value) {
            const field=node('div','trip-field'),title=node('span','',label),select=node('select');
            field.append(title);
            for(const [v,text] of options){const option=node('option','',text);option.value=v;select.append(option);}
            select.value=value;field.append(select);grid.append(field);window.FuelPicker.enhance(select,label);return select;
        }
        const radius=choice('Rayon',[5,10,20,30].map(v=>[v,v+' km']),prefs.radius);
        const origin=choice('Point de départ',[['gps','Ma position'],['map','Centre de la carte']],'gps');
        const privacy=node('p','trip-notice trip-privacy');
        const submit=node('button','trip-submit','Comparer');submit.type='submit';
        privacy.textContent='Départ transmis à OSRM/FOSSGIS au clic. ';
        const privacyLink=node('a','','Confidentialité');privacyLink.href='/about#routing';privacyLink.target='_blank';privacyLink.rel='noopener noreferrer';privacy.append(privacyLink);
        const output=node('div','trip-output');output.setAttribute('aria-live','polite');
        form.append(grid,privacy,submit);section.append(form,output);
        function save() {
            if(consumption.checkValidity()&&liters.checkValidity())try {localStorage.setItem(KEY,JSON.stringify({consumption:Number(consumption.value),liters:Number(liters.value),radius:Number(radius.value),fuel}));}catch{}
        }
        form.addEventListener('input',save);
        function showClosedReference(station){
            if(!station)return;
            const card=node('button','trip-closed-reference');card.type='button';
            card.append(node('small','','Moins chère à la pompe · Fermée'),node('strong','',station.brand),
                node('span','',`${U.price(station.price)} €/L · ${km(station.direct_km)} à vol d’oiseau`),
                node('small','opening-status closed',station.opening_label||'Fermée selon les horaires'));
            if(station.comparison_price_is_old)card.append(node('small','trip-price-age',`Dernier prix connu · ${U.date(station.comparison_price_updated_at)}`));
            card.addEventListener('click',()=>onStation(station));output.append(card);
        }
        form.addEventListener('submit',async event=>{
            event.preventDefault();if(!form.reportValidity())return;save();
            trackEvent('comparisonStart');
            pending?.abort();pending=new AbortController();const controller=pending;
            const fields=[...form.querySelectorAll('input,select')];fields.forEach(field=>field.disabled=true);
            submit.disabled=true;output.replaceChildren(node('p','trip-notice','Calcul en cours…'));
            try {
                let point;
                if(origin.value==='map')point=getCenter();
                else point=await new Promise((resolve,reject)=>{
                    if(!navigator.geolocation)return reject(new Error('Localisation indisponible. Choisissez le centre de la carte comme départ.'));
                    navigator.geolocation.getCurrentPosition(p=>resolve({lat:p.coords.latitude,lng:p.coords.longitude}),
                        ()=>reject(new Error('Localisation refusée ou indisponible. Choisissez le centre de la carte comme départ.')),{timeout:8000,maximumAge:60000});
                });
                if(controller.signal.aborted||!section.isConnected)return;
                const departure={lat:point.lat,lon:point.lng},settings={radius:Number(radius.value),liters:Number(liters.value),consumption:Number(consumption.value),stationId:detail.id,provider:'osrm',allowMissingSelected:!canCompareSelected,allowStalePrices:true};
                const nearby=await json(`/stations?${new URLSearchParams({...R.bounds(departure,settings.radius),fuel,hide_ruptures:'true',limit:'2000',include_address:'true'})}`,{},controller.signal);
                const rows=nearby.data;
                const selectedIndex=rows.findIndex(row=>row.id===detail.id);
                const selectedRow={id:detail.id,brand:detail.brand,address:detail.address,city:detail.city,lat:detail.location.lat,lon:detail.location.lon,...selected,opening_state:detail.opening_state,opening_label:detail.opening_label};
                // Detail includes the historical observation when current price is absent.
                if(selectedIndex<0)rows.push(selectedRow);else rows[selectedIndex]={...selectedRow,...rows[selectedIndex]};
                const selection=R.shortlist(rows,departure,settings);
                const progress=node('p','trip-notice','Calcul en cours…');output.replaceChildren(progress);
                const result=await R.compare(selection,departure,settings,controller.signal,done=>{if(!controller.signal.aborted)progress.textContent=`Calcul · ${done} trajet${done>1?'s':''}`;});
                result.truncated=nearby.truncated;
                if(controller.signal.aborted||!section.isConnected)return;
                trackEvent('comparisonResult', {result: result.mode});
                if(!result.stations.length){
                    output.replaceChildren(node('strong','trip-saving','Aucune alternative ouverte ou aux horaires inconnus dans ce rayon.'));
                    showClosedReference(result.closed_reference);return;
                }
                const selectedExcluded=!selection.stations.some(row=>row.id===detail.id);
                const s=selectedExcluded?result.rankings.total:result.selected,estimate=result.mode!=='road';
                const oldPrices=result.stations.some(row=>row.comparison_price_is_old),financialEstimate=estimate||oldPrices;
                output.replaceChildren(node('p','trip-mode',estimate?'Estimation à vol d’oiseau · aller-retour':'Itinéraires routiers · aller-retour'));
                if(oldPrices)output.append(node('p','trip-notice trip-price-warning','Coûts estimés à partir des derniers prix connus : les tarifs anciens peuvent avoir changé.'));
                if(estimate)output.append(node('p','trip-notice','Les distances routières peuvent être plus longues. Durée de trajet indisponible.'));
                if(result.warning)output.append(node('p','trip-notice',`${R.warningText(result)} ${estimate?'Comparaison estimée à vol d’oiseau.':'Les trajets en échec sont exclus du classement routier.'}`));
                if(result.data_stale)output.append(node('p','trip-notice','Disponibilités au dernier relevé.'));
                const better=result.selected_dominated_by;
                const summary=better?`${better.brand} est ouverte, ${better.price<s.price?'moins chère':'au même prix'} et ${better.round_trip_km<s.round_trip_km?'plus proche':'à la même distance'}.`:selectedExcluded?`Meilleur coût ${financialEstimate?'estimé':'réel'} autour de vous : ${s.brand} · ${money(s.total_cost)}`:!s?'Trajet indisponible pour cette station.':s.id===result.reference.id?'Cette station sert de référence pour la comparaison.':
                    s.net_saving>0?`Économie ${financialEstimate?'estimée':'nette'} : ${money(s.net_saving)}`:`Ce détour ${financialEstimate?'coûterait environ':'coûte'} ${money(Math.abs(s.net_saving))} de plus.`;
                output.append(node('strong','trip-saving',summary));
                output.append(node('p','trip-notice',`Référence : ${result.reference.brand} · ${U.price(result.reference.price)} €/L · ${km(result.reference.round_trip_km)} A/R.`));
                if(s){const metrics=node('dl','trip-metrics');
                for(const [label,value] of [['Trajet A/R',km(s.round_trip_km)+(s.duration_minutes!==null?' · '+Math.round(s.duration_minutes)+' min':'')],
                    ['Coût du trajet',money(s.trip_cost)],['Gain à la pompe',money(s.pump_saving)],['Coût du détour',money(s.detour_cost)],
                    ...(s.break_even_liters!==null?[['Rentable à partir de',s.break_even_liters.toLocaleString('fr-FR',{maximumFractionDigits:1})+' L']]:[])]) {
                    metrics.append(node('dt','',label),node('dd','',value));
                }
                output.append(metrics);}
                output.append(node('h4','',estimate?'Stations sélectionnées · estimation':'Stations comparées'));
                const groups=new Map();
                for(const [key,label] of [['pump',result.closed_reference?'Meilleur prix hors fermées':'Moins cher à la pompe'],['total',financialEstimate?'Meilleur coût estimé':'Meilleur coût réel'],['nearest','Plus proche (A/R)']]) {
                    const row=result.rankings[key];if(!groups.has(row.id))groups.set(row.id,{row,labels:[]});groups.get(row.id).labels.push(label);
                }
                for(const row of [...result.stations].sort((a,b)=>a.total_cost-b.total_cost||a.round_trip_km-b.round_trip_km||a.id-b.id)) {
                    const card=node('button','trip-ranking');card.type='button';
                    const labels=groups.get(row.id)?.labels;
                    if(labels)card.append(node('small','',labels.join(' · ')));
                    card.append(node('strong','',row.brand),node('span','',`${row.address||''}${row.address&&row.city?' · ':''}${row.city||''}`),node('span','',`${U.price(row.price)} €/L · ${km(row.round_trip_km)} A/R${row.duration_minutes!==null?' · '+Math.round(row.duration_minutes)+' min':''} · total ${money(row.total_cost)}`));
                    card.append(node('small',`opening-status ${row.opening_state||'unknown'}`,row.opening_label||'Horaires inconnus'));
                    if(row.comparison_price_is_old)card.append(node('small','trip-price-age',`Dernier prix connu · ${U.date(row.comparison_price_updated_at)}`));
                    card.disabled=row.id===detail.id;card.addEventListener('click',()=>onStation(row));output.append(card);
                }
                showClosedReference(result.closed_reference);
                if(result.truncated)output.append(node('p','trip-notice','Zone dense : recherche limitée aux 2 000 stations renvoyées dans ce secteur.'));
            } catch(error) {
                if(!controller.signal.aborted&&section.isConnected) {
                    trackEvent('comparisonResult', {result:'error'});
                    output.replaceChildren(node('p','trip-error',error.name==='AbortError'?'Calcul trop long. Réessayez.':error.message));
                }
            } finally {if(section.isConnected){submit.disabled=false;fields.forEach(field=>field.disabled=false);}}
        });
        const button=node('button','trip-open','Comparer');button.type='button';button.setAttribute('aria-controls',section.id);button.setAttribute('aria-expanded','false');
        button.title=canCompareSelected?'Calculer si ça vaut le détour':'Comparer les stations voisines avec un prix connu';
        button.addEventListener('click',()=>{
            section.open=!section.open;
            if(section.open){
                if(matchMedia('(max-width:640px)').matches&&!document.getElementById('historyBox').classList.contains('expanded'))document.getElementById('panelHandle').click();
                requestAnimationFrame(()=>section.scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'}));
            }
        });
        section.addEventListener('toggle',()=>button.setAttribute('aria-expanded',String(section.open)));
        const nav=node('details','gps-choice'),summary=node('summary','navigation-button');
        const arrow=node('i','fa-solid fa-location-arrow');arrow.setAttribute('aria-hidden','true');
        summary.append(arrow,node('span','','Y aller'));nav.append(summary);
        if(!selected?.is_sold||selected.rupture_type){summary.setAttribute('aria-disabled','true');summary.tabIndex=-1;summary.addEventListener('click',event=>event.preventDefault());}
        const links=node('div','gps-links');
        nav.addEventListener('keydown',event=>{if(event.key==='Escape'&&nav.open){event.stopPropagation();nav.open=false;summary.focus();}});
        for(const [name,url] of gps(detail)){
            const a=node('a','',name);a.href=url;a.target='_blank';a.rel='noopener noreferrer';
            a.addEventListener('click',()=>onNavigation?.());
            links.append(a);
        }
        nav.append(links);
        return {section,button,nav};
    }
    window.FuelTrip={create,abort:()=>pending?.abort()};
})();
