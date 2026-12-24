window.FuelMapProvider={add(map){
 const config=JSON.parse(document.getElementById("mapProviderConfig").textContent);
 const credit=document.createElement("span");credit.textContent=config.credit;
 return L.tileLayer(config.url,{attribution:credit.innerHTML,maxNativeZoom:19,maxZoom:21}).addTo(map);
}};
