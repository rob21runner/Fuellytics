(() => {
 'use strict';
 const $=id=>document.getElementById(id);
 const form=$('vehicleSettings'),key='fuellytics.vehicle.v1';
 const fuels={E10:'E10',SP95:'SP95',SP98:'SP98',GAZOLE:'Gazole',E85:'E85',GPLC:'GPLc'};
 function selected(name,value){const input=[...form.querySelectorAll('input[name="'+name+'"]')].find(x=>x.value===String(value));if(input)input.checked=true;}
 function get(){try{const p=JSON.parse(localStorage.getItem(key)||'{}')||{};selected('preferredFuel',String(localStorage.getItem('preferredFuel')||'E10').toUpperCase() in fuels?String(localStorage.getItem('preferredFuel')||'E10').toUpperCase():'E10');
 $('vehicleConsumption').value=Number.isFinite(p.consumption)&&p.consumption>=.1&&p.consumption<=50?p.consumption:6.5;
 $('vehicleLiters').value=Number.isInteger(p.liters)&&p.liters>=1&&p.liters<=200?p.liters:30;selected('radius',[5,10,20,30].includes(p.radius)?p.radius:10);
 $('hideRupturesSetting').checked=localStorage.getItem('hideRuptures')!=='false';$('openNowSetting').checked=localStorage.getItem('stationsOpenNow')==='true';
 }catch{$('vehicleStatus').textContent='Préférences locales indisponibles.';}}
 form.addEventListener('submit',e=>{e.preventDefault();if(!form.reportValidity())return;
 try{const values=new FormData(form),fuel=values.get('preferredFuel'),radius=Number(values.get('radius'));
 if(!Object.hasOwn(fuels,fuel)||![5,10,20,30].includes(radius))throw new Error();
 const consumption=Number($('vehicleConsumption').value),liters=Number($('vehicleLiters').value);
 localStorage.setItem('preferredFuel',fuels[fuel]);localStorage.setItem(key,JSON.stringify({consumption,liters,radius,fuel}));
 localStorage.setItem('hideRuptures',String($('hideRupturesSetting').checked));localStorage.setItem('stationsOpenNow',String($('openNowSetting').checked));$('vehicleStatus').textContent='Préférences enregistrées sur cet appareil.';
 }catch{$('vehicleStatus').textContent='Impossible d’enregistrer les préférences.';}});
 get();
 const toggle=$('analyticsSetting'),basic=$('basicAudienceSetting');toggle.checked=window.FuelPrivacy.analytics();basic.checked=window.FuelPrivacy.basic();
 basic.addEventListener('change',async()=>{basic.disabled=true;
 try{await window.FuelPrivacy.choose(window.FuelPrivacy.analytics(),basic.checked);$('analyticsStatus').textContent=basic.checked?'Comptage quotidien activé.':'Comptage quotidien désactivé.';}
 catch{$('analyticsStatus').textContent='Impossible d’enregistrer ce choix. Réessayez.';}
 finally{basic.checked=window.FuelPrivacy.basic();basic.disabled=false;}});
 toggle.addEventListener('change',async()=>{toggle.disabled=true;
 try{await window.FuelPrivacy.choose(toggle.checked);$('analyticsStatus').textContent=toggle.checked?'Mesure autorisée.':'Mesure désactivée.';}
 catch{$('analyticsStatus').textContent='Impossible d’enregistrer ce choix. Réessayez.';}
 finally{toggle.checked=window.FuelPrivacy.analytics();toggle.disabled=false;}});
 window.addEventListener('fuel:privacy',()=>{toggle.checked=window.FuelPrivacy.analytics();basic.checked=window.FuelPrivacy.basic();});
})();
