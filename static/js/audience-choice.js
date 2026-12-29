/* A visible, optional choice. No identifier or measurement before authorization. */
(() => {
 'use strict';
 function hasChoice(){
  try {
   const raw=document.cookie.split('; ').find(x=>x.startsWith('fuellytics_privacy='))?.split('=').slice(1).join('=');
   const v=JSON.parse(atob(decodeURIComponent(raw||'').replace(/-/g,'+').replace(/_/g,'/')));
   const age=Date.now()/1000-v.at;
   return v.v===1&&typeof v.analytics==='boolean'&&age>=0&&age<=180*86400;
  }catch{return false;}
 }
 if(!window.FuelPrivacy||hasChoice()||document.getElementById('audienceChoice'))return;
 const box=document.createElement('aside');box.id='audienceChoice';box.className='audience-choice';
 box.setAttribute('aria-label','Choix de la mesure d’audience');
 const title=document.createElement('strong');title.textContent='Aidez-nous à améliorer Fuellytics';
 const copy=document.createElement('p');copy.textContent='Autorisez des statistiques d’usage sans position précise ? Ce choix est facultatif.';
 const actions=document.createElement('div');actions.className='audience-choice-actions';
 const error=document.createElement('p');error.className='audience-choice-status';error.setAttribute('role','status');
 const info=document.createElement('a');info.href='/about#privacy';info.textContent='En savoir plus';
 for(const [allow,label] of [[false,'Refuser'],[true,'Autoriser']]){
  const button=document.createElement('button');button.type='button';button.textContent=label;
  button.addEventListener('click',async()=>{
   actions.querySelectorAll('button').forEach(b=>b.disabled=true);
   try{await window.FuelPrivacy.choose(allow);box.remove();}
   catch{error.textContent='Choix non enregistré. Réessayez.';actions.querySelectorAll('button').forEach(b=>b.disabled=false);}
  });actions.append(button);
 }
 box.append(title,copy,actions,info,error);document.body.append(box);
 window.addEventListener('fuel:privacy',()=>{if(hasChoice())box.remove();});
})();
