/* Local thresholds in thousandths of a euro. Eligibility comes from the API. */
(function(root){
    'use strict';
    const KEY='fuellytics.priceAlerts.v1',FUELS=['E10','GAZOLE','SP95','SP98','E85','GPLC'];
    const validId=id=>Number.isSafeInteger(id)&&id>0;
    const validThreshold=value=>Number.isInteger(value)&&value>=1&&value<=9999;
    function parseThreshold(text){
        const match=String(text).trim().match(/^(\d)(?:[.,](\d{1,3}))?$/);
        if(!match)return null;
        const value=Number(match[1])*1000+Number((match[2]||'').padEnd(3,'0'));
        return validThreshold(value)?value:null;
    }
    const format=value=>(value/1000).toFixed(3).replace('.',',');
    function normalize(value){
        if(!Array.isArray(value))return [];
        const rows=new Map();
        for(const row of value){
            if(row&&validId(row.stationId)&&FUELS.includes(row.fuel)&&validThreshold(row.threshold))
                rows.set(row.stationId+':'+row.fuel,{stationId:row.stationId,fuel:row.fuel,threshold:row.threshold});
            if(rows.size===300)break;
        }
        return [...rows.values()];
    }
    function reached(row,threshold){
        return row?.price_alert_eligible===true&&typeof row.price==='number'&&Number.isFinite(row.price)&&
            row.price>0&&validThreshold(threshold)&&Math.round(row.price*1000)<threshold;
    }
    function createStore(storage){
        function list(){try{return normalize(JSON.parse(storage.getItem(KEY)||'[]'));}catch{return [];}}
        function write(rows){
            try{storage.setItem(KEY,JSON.stringify(rows));}
            catch{throw new Error('Impossible d’enregistrer l’alerte sur cet appareil.');}
        }
        return {list,get:(id,fuel)=>list().find(row=>row.stationId===id&&row.fuel===fuel)?.threshold??null,
            set(id,fuel,threshold){
                if(!validId(id)||!FUELS.includes(fuel)||!validThreshold(threshold))throw new Error('Saisissez un prix entre 0,001 et 9,999 €/L, avec trois décimales au maximum.');
                const rows=list().filter(row=>row.stationId!==id||row.fuel!==fuel);
                if(rows.length>=300)throw new Error('Limite d’alertes atteinte.');
                write([...rows,{stationId:id,fuel,threshold}]);
            },
            remove(id,fuel){write(list().filter(row=>row.stationId!==id||row.fuel!==fuel));},
            prune(ids){
                const rows=list(),next=rows.filter(row=>ids.includes(row.stationId));
                if(next.length===rows.length)return false;
                write(next);return true;
            }
        };
    }
    const api={KEY,FUELS,parseThreshold,format,normalize,reached,createStore};
    if(typeof module!=='undefined'&&module.exports)module.exports=api;
    root.FuelPriceAlerts=api;
})(typeof window==='undefined'?globalThis:window);
