(function(){
 'use strict';
 const assets='/static/vendor/maplibre-5.24.2/';
 const credits='<a href="https://openfreemap.org/">OpenFreeMap</a> | <a href="https://www.openmaptiles.org/">© OpenMapTiles</a> | <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a>';
 const styles={liberty:'https://tiles.openfreemap.org/styles/liberty',bright:'https://tiles.openfreemap.org/styles/bright'};
 let libraryPromise;
 function script(filename){return new Promise((resolve,reject)=>{const s=document.createElement('script');s.src=assets+filename;s.onload=resolve;s.onerror=reject;document.head.append(s);});}
 function loadLibraries(){
   if(!libraryPromise){
      const css=document.createElement('link');css.rel='stylesheet';css.href=assets+'maplibre-gl.css';document.head.append(css);
      libraryPromise=script('maplibre-gl-csp.js').then(()=>{
         maplibregl.setWorkerUrl(assets+'maplibre-gl-csp-worker.js');
         return script('leaflet-maplibre-gl-0.1.4.js');
      });
   }
   return libraryPromise;
 }
 function webglAvailable(){try {const canvas=document.createElement('canvas'),gl=canvas.getContext('webgl2');if(!gl)return false;gl.getExtension('WEBGL_lose_context')?.loseContext();return true;}catch{return false;}}
 function add(map){
   const config=JSON.parse(document.getElementById('mapProviderConfig').textContent),container=map.getContainer();
   let vectorLayer,rasterLayer,timeout,disposed=false,fallbackStarted=false;
   const raster=(reason)=>{
     if(disposed||fallbackStarted)return rasterLayer;
     fallbackStarted=true;clearTimeout(timeout);
     if(vectorLayer){
        try{if(map.hasLayer(vectorLayer))map.removeLayer(vectorLayer);}catch{vectorLayer.getContainer()?.remove();}
        vectorLayer=null;
     }
     const credit=document.createElement('span');credit.textContent=config.credit;
     container.dataset.basemap='raster';container.dataset.basemapReason=reason;
     rasterLayer=L.tileLayer(config.url,{attribution:credit.innerHTML,maxNativeZoom:19,maxZoom:21}).addTo(map);
     return rasterLayer;
   };
   if(config.provider!=='openfreemap')return raster('configured');
   if(!webglAvailable())return raster('webgl-unavailable');
   container.dataset.basemap='loading';
   map.once('unload',()=>{disposed=true;clearTimeout(timeout);});
   // A hung worker, style or tiles must not leave the map blank indefinitely.
   timeout=setTimeout(()=>raster('vector-timeout'),10000);
   const styleUrl=styles[config.vectorStyle]||styles.liberty;
   const controller=new AbortController(),styleTimer=setTimeout(()=>controller.abort(),4000);
   const styleRequest=fetch(styleUrl,{signal:controller.signal,credentials:'omit'}).then(response=>{
     if(!response.ok)throw new Error('Style unavailable');return response.json();
   }).finally(()=>clearTimeout(styleTimer));
   Promise.all([loadLibraries(),styleRequest]).then(([,style])=>{
     if(disposed||fallbackStarted)return;
     vectorLayer=L.maplibreGL({style,pane:'tilePane',interactive:false,
        attributionControl:{customAttribution:credits},
        padding:.1,updateInterval:32,fadeDuration:0,maxZoom:22,renderWorldCopies:false});
     vectorLayer.addTo(map);
     const gl=vectorLayer.getMaplibreMap();vectorLayer.getContainer().style.pointerEvents='none';
     gl.once('load',()=>{
       if(disposed||fallbackStarted)return;
       clearTimeout(timeout);container.dataset.basemap='openfreemap';container.dataset.basemapStyle=config.vectorStyle||'liberty';
     });
     gl.getCanvas().addEventListener('webglcontextlost',()=>raster('webgl-context-lost'),{once:true});
   }).catch(()=>raster('vector-init-failed'));
   return null;
 }
 window.FuelMapProvider={add};
})();
