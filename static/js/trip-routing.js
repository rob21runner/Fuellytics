/* Device-only routing, shortlist and economics. No coordinates in persistent storage. */
(function(root,factory){
    const api=factory();
    if(typeof module==='object'&&module.exports)module.exports=api;else root.FuelTripRouting=api;
})(globalThis,function(){
    const BASE='https://data.geopf.fr/navigation',OSRM=(typeof document!=='undefined'&&document.getElementById('mapProviderConfig')?JSON.parse(document.getElementById('mapProviderConfig').textContent).osrm:null)||'https://routing.openstreetmap.de/routed-car',TTL=300000,cache=new Map();
    const blockedByProvider=new Map();
    let nextStart=0,resourcePromise=null,resourceExpiry=0;
    class IGNError extends Error{
        constructor(code,status=null){super(code);this.name='IGNRoutingError';this.code=code;this.status=status;}
    }
    const aborted=()=>new DOMException('Calcul annulé','AbortError');
    function check(signal){if(signal?.aborted)throw aborted();}
    function delay(ms,signal){return new Promise((resolve,reject)=>{
        check(signal);
        const cancel=()=>{clearTimeout(timer);reject(aborted());};
        const timer=setTimeout(()=>{signal?.removeEventListener('abort',cancel);resolve();},Math.max(0,ms));
        signal?.addEventListener('abort',cancel,{once:true});
    });}
    function directKm(a,b){
        const r=Math.PI/180,x=a.lat*r,y=b.lat*r;
        return 12742*Math.asin(Math.min(1,Math.sqrt(Math.sin((y-x)/2)**2+Math.cos(x)*Math.cos(y)*Math.sin((b.lon-a.lon)*r/2)**2)));
    }
    function bounds(origin,radius){
        const dy=radius/110.5,dx=radius/(110.5*Math.max(.01,Math.cos(origin.lat*Math.PI/180)));
        return {x_min:Math.max(-180,origin.lon-dx),x_max:Math.min(180,origin.lon+dx),y_min:Math.max(-90,origin.lat-dy),y_max:Math.min(90,origin.lat+dy)};
    }
    function priceForComparison(row,{allowStalePrices=false}={}){
        if(!row?.is_sold||row.rupture_type)return null;
        const historical=row.price==null&&Number.isFinite(row.last_known_price);
        const price=historical?row.last_known_price:row.price;
        if(!Number.isFinite(price)||price<=0||(!row.available&&!historical))return null;
        if((historical||row.price_stale)&&!allowStalePrices)return null;
        return {...row,price,comparison_price_is_old:!!(historical||row.price_stale),
            comparison_price_updated_at:historical?row.last_known_price_updated_at:row.price_updated_at};
    }
    function shortlist(rows,origin,{radius,liters,consumption,stationId,allowMissingSelected=false,allowStalePrices=false}){
        if(![origin.lat,origin.lon,radius,liters,consumption].every(Number.isFinite)||Math.abs(origin.lat)>85||Math.abs(origin.lon)>180||radius<1||radius>30||liters<=0||liters>200||consumption<=0||consumption>50)throw new Error('Paramètres du calcul invalides.');
        const unique=new Map();
        for(const original of rows){
            const row=priceForComparison(original,{allowStalePrices});
            if(!row||!Number.isSafeInteger(row.id)||![row.lat,row.lon].every(Number.isFinite)||Math.abs(row.lat)>90||Math.abs(row.lon)>180)continue;
            const km=directKm(origin,row);
            if(km<=radius)unique.set(row.id,{...row,brand:row.brand||'Station-service',direct_km:km});
        }
        const closed=[...unique.values()].filter(s=>s.opening_state==='closed');
        const candidates=[...unique.values()].filter(s=>s.opening_state!=='closed');
        const byDistance=(a,b)=>a.direct_km-b.direct_km||a.id-b.id;
        const cheapestOverall=[...unique.values()].sort((a,b)=>a.price-b.price||byDistance(a,b))[0];
        const closedReference=cheapestOverall?.opening_state==='closed'?cheapestOverall:null;
        const selected=candidates.find(s=>s.id===stationId);
        if(!selected&&!allowMissingSelected&&!closed.some(s=>s.id===stationId))throw new Error('Station hors du rayon choisi, carburant indisponible ou prix trop ancien pour comparer.');
        if(!candidates.length){
            if(closedReference)return {stations:[],pool:[],candidate_count:0,closed_stations:closed,closed_reference:closedReference};
            throw new Error('Aucune station avec un prix exploitable dans ce rayon. Élargissez la recherche.');
        }
        const nearest=[...candidates].sort(byDistance)[0];
        const nearestOpen=candidates.filter(s=>s.opening_state==='open').sort(byDistance)[0];
        const cheapest=[...candidates].sort((a,b)=>a.price-b.price||byDistance(a,b))[0];
        // The estimate orders work only; elimination requires an actual accepted route.
        const estimated=s=>liters*s.price+2.6*s.direct_km/100*consumption*nearest.price;
        const byCost=(a,b)=>estimated(a)-estimated(b)||byDistance(a,b);
        const frontier=candidates.filter(s=>!candidates.some(t=>t.id!==s.id&&t.price<=s.price&&t.direct_km<=s.direct_km&&(t.price<s.price||t.direct_km<s.direct_km)));
        const chosen=new Map();
        for(const s of [...(selected?[selected]:[]),nearest,...(nearestOpen?[nearestOpen]:[]),cheapest,...frontier.sort(byCost),...candidates.sort(byCost)]){
            chosen.set(s.id,s);
        }
        const pool=[...chosen.values()];
        return {stations:pool.slice(0,5),pool,candidate_count:candidates.length,closed_stations:closed,closed_reference:closedReference};
    }

    function routeLowerBound(station){
        // Accepted road geometry may snap each endpoint by 300 m. Include both
        // legs' offsets and 1% spherical-distance margin; never double one road leg.
        return Math.max(0,2*station.direct_km*.99-1.2);
    }
    function dominatedBy(station,accepted,trips){
        const lower=routeLowerBound(station);
        return accepted.find(other=>{
            if(other.price>station.price||!trips.has(other.id))return false;
            // Unknown hours and historical prices cannot eliminate a better-informed alternative.
            if(station.opening_state==='open'&&other.opening_state!=='open')return false;
            if(!station.comparison_price_is_old&&other.comparison_price_is_old)return false;
            return trips.get(other.id).round_trip_km<=lower;
        });
    }
    // Rational decimal arithmetic keeps HALF_UP monetary results consistent with Python Decimal.
    function decimal(value){
        if(!Number.isFinite(value))throw new Error('Valeur non finie.');
        const [base,exp='0']=String(value).toLowerCase().split('e'),parts=base.split('.');
        const scale=(parts[1]?.length||0)-Number(exp),n=BigInt(parts.join(''));
        return scale>=0?{n,d:10n**BigInt(scale)}:{n:n*10n**BigInt(-scale),d:1n};
    }
    const add=(a,b)=>({n:a.n*b.d+b.n*a.d,d:a.d*b.d});
    const neg=a=>({n:-a.n,d:a.d}),sub=(a,b)=>add(a,neg(b));
    const mul=(a,b)=>({n:a.n*b.n,d:a.d*b.d});
    function div(a,b){if(b.n===0n)throw new Error('Division par zéro.');return {n:a.n*b.d,d:a.d*b.n};}
    function rounded(a,places){
        const sign=a.n<0n?-1:1,n=(a.n<0n?-a.n:a.n)*10n**BigInt(places);
        let q=n/a.d;if((n%a.d)*2n>=a.d)q++;
        return sign*Number(q)/10**places;
    }
    function calculateCost(liters,consumption,price,reference,km,referenceKm=0){
        if([liters,consumption,price,reference].some(v=>!Number.isFinite(v)||v<=0)||[km,referenceKm].some(v=>!Number.isFinite(v)||v<0))throw new Error('Valeurs du calcul invalides.');
        const [l,c,p,r,k,rk]=[liters,consumption,price,reference,km,referenceKm].map(decimal),hundred=decimal(100);
        const trip=div(mul(k,c),hundred),difference=sub(r,p),extra=sub(k,rk),positiveExtra=extra.n<0n?decimal(0):extra;
        const detour=div(mul(mul(positiveExtra,c),r),hundred),saving=mul(l,difference);
        return {pump_cost:rounded(mul(l,p),2),trip_fuel_liters:rounded(trip,4),trip_cost:rounded(mul(trip,r),2),extra_route_distance_km:rounded(positiveExtra,3),detour_cost:rounded(detour,2),pump_saving:rounded(saving,2),net_saving:rounded(sub(saving,detour),2),break_even_liters:difference.n>0n?rounded(div(detour,difference),2):null,total_cost:rounded(add(mul(l,p),mul(trip,r)),2)};
    }
    async function pace(signal,provider='ign'){
        const interval=provider==='osrm'?1100:350,key=`fuellytics.${provider}.last-start`;
        const reserve=async()=>{
            check(signal);
            // Share only a timestamp between tabs, never a departure or station coordinate.
            let shared=0;try{shared=Number(localStorage.getItem(key))||0;}catch{}
            const now=Date.now(),start=Math.max(now,nextStart,Math.min(now+interval,shared+interval));nextStart=start+interval;
            await delay(start-now,signal);check(signal);
            try{localStorage.setItem(key,String(Date.now()));}catch{}
        };
        if(globalThis.navigator?.locks?.request)return navigator.locks.request(`fuellytics-${provider}-rate`,reserve);
        return reserve();
    }
    async function ignJSON(path,params,signal,budget=()=>Infinity,provider='ign'){
        for(let attempt=0;attempt<2;attempt++){
            budget();
            if(Date.now()<(blockedByProvider.get(provider)||0))throw new IGNError('quota',429);
            await pace(signal,provider);check(signal);
            const remaining=budget();
            if(Date.now()<(blockedByProvider.get(provider)||0))throw new IGNError('quota',429);
            const controller=new AbortController(),cancel=()=>controller.abort();
            signal?.addEventListener('abort',cancel,{once:true});
            const timeout=setTimeout(cancel,Math.min(8000,remaining));
            try{
                const response=await fetch(`${provider==='osrm'?OSRM:BASE}/${path}?${new URLSearchParams(params)}`,{signal:controller.signal,mode:'cors',credentials:'omit',cache:'no-store',referrerPolicy:provider==='osrm'?'origin':'no-referrer',redirect:'error'});
                if(response.status===429){
                    const header=response.headers.get('Retry-After'),seconds=Number(header);
                    let wait=header&&Number.isFinite(seconds)?seconds*1000:Date.parse(header)-Date.now();
                    if(!Number.isFinite(wait)||wait<0)wait=1200;
                    blockedByProvider.set(provider,Date.now()+wait);
                    if(attempt===0&&wait<=5000&&wait<budget()){await delay(wait,signal);continue;}
                    throw new IGNError('quota',429);
                }
                if(!response.ok){
                    let body=null;try{body=await response.json();}catch{}
                    if(response.status===404&&body?.error==='Not found')throw new IGNError('endpoint_unavailable',404);
                    const message=typeof body?.error==='string'?body.error:body?.error?.message||body?.message||body?.code||'';
                    if(/no path found|no route found|noroute|nosegment/i.test(message))throw new IGNError('station_unreachable',response.status);
                    if([502,503,504].includes(response.status))throw new IGNError('provider_unavailable',response.status);
                    throw new IGNError('request_failed',response.status);
                }
                return await response.json();
            }catch(error){
                check(signal);
                if(error instanceof IGNError)throw error;
                throw new IGNError(controller.signal.aborted?'timeout':error instanceof SyntaxError?'invalid_response':'network');
            }finally{clearTimeout(timeout);signal?.removeEventListener('abort',cancel);}
        }
        throw new IGNError('quota',429);
    }
    async function resource(signal){
        check(signal);
        if(!resourcePromise||Date.now()>resourceExpiry){
            resourceExpiry=Date.now()+3600000;
            // Capability discovery contains no user position and can be shared by calculations.
            resourcePromise=ignJSON('getcapabilities',{},undefined).then(data=>{
                const ids=(data.resources||[]).filter(r=>r.availableOperations?.some(o=>o.id==='route')).map(r=>r.id);
                const chosen=['bdtopo-osrm','bdtopo-valhalla'].find(id=>ids.includes(id));
                if(!chosen)throw new IGNError('resource_unavailable');return chosen;
            }).catch(error=>{resourcePromise=null;throw error;});
        }
        const value=await resourcePromise;check(signal);return value;
    }
    function pointSegmentKm(point,a,b){
        const factor=Math.cos(point.lat*Math.PI/180),x=(a[0]-point.lon)*factor,y=a[1]-point.lat,dx=(b[0]-a[0])*factor,dy=b[1]-a[1];
        const t=dx*dx+dy*dy?Math.max(0,Math.min(1,-(x*dx+y*dy)/(dx*dx+dy*dy))):0;
        return Math.hypot(x+t*dx,y+t*dy)*111.32;
    }
    function decodeRoute(data,origin,station){
        if(!Number.isFinite(data.distance)||data.distance<0||!Number.isFinite(data.duration)||data.duration<0||(data.distanceUnit&&data.distanceUnit!=='meter')||(data.timeUnit&&data.timeUnit!=='second'))throw new Error('Itinéraire IGN invalide');
        const geometry=typeof data.geometry==='string'?JSON.parse(data.geometry):data.geometry,points=geometry?.coordinates;
        if(geometry?.type!=='LineString'||!Array.isArray(points)||points.length<2||points.length>100000||points.some(p=>!Array.isArray(p)||!Number.isFinite(p[0])||!Number.isFinite(p[1])))throw new Error('Géométrie IGN invalide');
        if(directKm(origin,{lat:points[0][1],lon:points[0][0]})>.3||directKm(origin,{lat:points.at(-1)[1],lon:points.at(-1)[0]})>.3||!points.some((p,i)=>i&&pointSegmentKm(station,points[i-1],p)<=.3))throw new Error('Position trop éloignée du réseau routier');
        if(!Array.isArray(data.portions)||data.portions.length!==2)throw new Error('Aller-retour IGN incomplet');
        const km=data.distance/1000;
        if(directKm(origin,station)>.03&&(km===0||data.duration===0))throw new Error('Trajet IGN nul pour une station distincte');
        if(km+.6<2*directKm(origin,station))throw new Error('Distance IGN incohérente');
        return {round_trip_km:km,duration_minutes:data.duration/60};
    }
    async function roadTrip(origin,station,chosen,signal,budget){
        const point=p=>`${p.lon.toFixed(5)},${p.lat.toFixed(5)}`,key=`${chosen}:${point(origin)}:${point(station)}`;
        const saved=cache.get(key);if(saved&&saved.until>Date.now())return {...saved.value};
        cache.delete(key);
        let data;
        if(chosen==='osrm'){
            const response=await ignJSON(`route/v1/driving/${point(origin)};${point(station)};${point(origin)}`,{overview:'full',geometries:'geojson',steps:'false',alternatives:'false'},signal,budget,'osrm');
            if(response.code!=='Ok')throw new IGNError(['NoRoute','NoSegment'].includes(response.code)?'station_unreachable':'invalid_response');
            const route=response.routes?.[0];
            if(!route)throw new IGNError('invalid_route');
            data={...route,portions:route.legs,distanceUnit:'meter',timeUnit:'second'};
        }else data=await ignJSON('itineraire',{resource:chosen,start:point(origin),end:point(origin),intermediates:point(station),profile:'car',optimization:'fastest',geometryFormat:'geojson',getSteps:'false',getBbox:'false',distanceUnit:'meter',timeUnit:'second'},signal,budget);
        check(signal);let value;try{value=decodeRoute(data,origin,station);}catch{throw new IGNError('invalid_route');}
        const entry={value,until:Date.now()+TTL};cache.set(key,entry);
        while(cache.size>64)cache.delete(cache.keys().next().value);
        const timer=setTimeout(()=>{if(cache.get(key)===entry)cache.delete(key);},TTL);timer.unref?.();
        return {...value};
    }
    async function routeThrough(points,signal,budget){
        const path=points.map(point=>`${point.lon.toFixed(5)},${point.lat.toFixed(5)}`).join(';');
        const data=await ignJSON(`route/v1/driving/${path}`,{
            overview:points.length===2?'full':'false',geometries:'geojson',steps:'false',
            alternatives:'false',radiuses:points.map(()=>300).join(';')
        },signal,budget,'osrm');
        const route=data.routes?.[0],waypoints=data.waypoints;
        if(data.code!=='Ok'||!route||!Number.isFinite(route.distance)||route.distance<=0||
            !Number.isFinite(route.duration)||route.duration<=0||route.legs?.length!==points.length-1||
            !Array.isArray(waypoints)||waypoints.length!==points.length||
            !points.every((point,i)=>{
                const location=waypoints[i]?.location;
                return Array.isArray(location)&&location.length===2&&location.every(Number.isFinite)&&
                    directKm(point,{lat:location[1],lon:location[0]})<=.3;
            }))throw new IGNError('invalid_route');
        const geometry=route.geometry?.coordinates;
        if(points.length===2&&(route.geometry?.type!=='LineString'||!Array.isArray(geometry)||
            geometry.length<2||geometry.length>100000||geometry.some(pair=>!Array.isArray(pair)||
                pair.length!==2||!pair.every(Number.isFinite)||Math.abs(pair[0])>180||Math.abs(pair[1])>90)))
            throw new IGNError('invalid_route');
        return {distanceKm:route.distance/1000,durationMinutes:route.duration/60,geometry};
    }
    function summarize(selection,trips,options,failures=[]){
        const failed=failures.length,priority=['endpoint_unavailable','provider_unavailable','resource_unavailable','quota','timeout','network','invalid_response','invalid_route','station_unreachable','request_failed'];
        const warningCode=priority.find(code=>failures.some(error=>error.code===code))||null;
        const {stations,candidate_count}=selection,valid=stations.filter(s=>trips.has(s.id));
        const road=valid.length>0,compared=road?valid:stations;
        const metric=s=>road?trips.get(s.id):{round_trip_km:2*s.direct_km,duration_minutes:null};
        const reference=[...compared].sort((a,b)=>metric(a).round_trip_km-metric(b).round_trip_km||a.price-b.price||a.id-b.id)[0];
        const results=compared.map(s=>({...s,...metric(s),...calculateCost(options.liters,options.consumption,s.price,reference.price,metric(s).round_trip_km,metric(reference).round_trip_km)}));
        const byId=new Map(results.map(s=>[s.id,s])),byPrice=(a,b)=>a.price-b.price||a.round_trip_km-b.round_trip_km||a.id-b.id;
        const dominates=(a,b)=>a.id!==b.id&&a.opening_state==='open'&&a.price<=b.price&&a.round_trip_km<=b.round_trip_km&&(a.price<b.price||a.round_trip_km<b.round_trip_km);
        const shown=road?results.filter(s=>!results.some(other=>dominates(other,s))):results;
        const selected=byId.get(options.stationId)||null;
        return {mode:road?'road':'straight_line',warning:failed?'routing_unavailable':null,warning_code:warningCode,failures,round_trip:true,liters:options.liters,consumption:options.consumption,candidate_count,requested_count:stations.length,compared_count:results.length,ranked_count:shown.length,hidden_dominated_count:results.length-shown.length,selected_dominated_by:selected&&road?shown.find(other=>dominates(other,selected))||null:null,closed_reference:selection.closed_reference||null,failed_count:failed,data_stale:results.some(s=>s.data_stale),stations:shown,selected,reference:byId.get(reference.id),rankings:{pump:[...shown].sort(byPrice)[0],nearest:byId.get(reference.id),total:[...shown].sort((a,b)=>a.total_cost-b.total_cost||a.round_trip_km-b.round_trip_km||a.id-b.id)[0]}};
    }
    async function compare(selection,origin,options,signal,onProgress=()=>{}){
        check(signal);
        const provider=options.provider||'ign';
        if(!['ign','osrm'].includes(provider))throw new Error('Moteur routier non reconnu.');
        if(!selection.stations.length&&selection.closed_reference)return {mode:'unavailable',provider,stations:[],selected:null,reference:null,rankings:{pump:null,nearest:null,total:null},closed_reference:selection.closed_reference,closed_stations:selection.closed_stations,closed_count:selection.closed_stations.length,requested_count:0,compared_count:0,failed_count:0,failures:[]};
        if(!selection.stations.length||selection.stations.length>5)throw new Error('Entre une et cinq stations sont nécessaires.');
        let chosen,providerFailure=null;const deadline=Date.now()+20000;
        const detail=(station,error)=>({station_id:station.id,code:error.code||'request_failed',status:error.status||null});
        try{chosen=provider==='osrm'?'osrm':await resource(signal);}catch(error){check(signal);return {...summarize(selection,new Map(),options,selection.stations.map(s=>detail(s,error))),provider};}
        const trips=new Map(),failures=[],attempted=[],skipped=[];
        const pool=selection.pool||selection.stations;
        const budget=()=>{
            if(providerFailure)throw providerFailure;
            const remaining=deadline-Date.now();if(remaining<=0)throw new IGNError('timeout');return remaining;
        };
        for(const station of pool){
            check(signal);
            if(attempted.length===5)break;
            if(station.opening_state==='closed')continue;
            const better=station.id===options.stationId?null:dominatedBy(station,attempted,trips);
            if(better){skipped.push({station_id:station.id,dominated_by:better.id});continue;}
            attempted.push(station);
            try{trips.set(station.id,await roadTrip(origin,station,chosen,signal,budget));}catch(error){
                check(signal);failures.push(detail(station,error));
                if(['endpoint_unavailable','provider_unavailable'].includes(error.code))providerFailure=error;
                if(error.code==='endpoint_unavailable'){resourcePromise=null;resourceExpiry=0;}
            }
            onProgress(attempted.length,Math.min(5,pool.length));
        }
        check(signal);
        if(!attempted.length)throw new Error('Aucune station ouverte ou aux horaires inconnus à comparer.');
        return {...summarize({...selection,stations:attempted},trips,options,failures),provider,
            skipped_count:skipped.length,skipped_stations:skipped,
            closed_stations:selection.closed_stations||[],closed_count:(selection.closed_stations||[]).length};
    }
    function warningText(result){
        if(result.provider==='osrm'){
            const messages={quota:'Limite d’appels du secours routier atteinte. Réessayez plus tard.',timeout:'Le calcul OSRM a dépassé le délai prévu.',network:'Connexion au secours routier impossible.',invalid_route:'Un trajet OSRM incohérent a été écarté.',station_unreachable:`Aucun trajet trouvé pour ${result.failed_count} station(s).`};
            return messages[result.warning_code]||'Le service routier OSRM est indisponible.';
        }
        const messages={endpoint_unavailable:'L’adresse du service de calcul IGN est indisponible (404).',provider_unavailable:'Le service de calcul IGN est indisponible.',resource_unavailable:'Aucun moteur routier compatible n’est actuellement annoncé par l’IGN.',quota:'Limite d’appels IGN atteinte. Réessayez plus tard.',timeout:'Le calcul IGN a dépassé le délai prévu.',network:'Connexion à l’IGN impossible. Vérifiez votre connexion.',invalid_response:'La réponse de l’IGN est inexploitable.',invalid_route:'Un itinéraire reçu de l’IGN est incohérent et a été écarté.',station_unreachable:`Aucun itinéraire trouvé pour ${result.failed_count} station${result.failed_count>1?'s':''}.`,request_failed:'Un ou plusieurs calculs IGN ont échoué.'};
        return messages[result.warning_code]||'Le calcul routier IGN est indisponible.';
    }
    return {directKm,bounds,shortlist,priceForComparison,routeLowerBound,dominatedBy,calculateCost,decodeRoute,compare,warningText,routeThrough};
});
