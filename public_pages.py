"""Public SEO, safe indexation and configuration."""
import json, os
from html import escape
from urllib.parse import urlsplit
def indexing_enabled():
    return os.getenv("PUBLIC_INDEXING_ENABLED","false").strip().lower()=="true"
def metadata(title,description,origin,path):
    url=origin+path
    image=origin+"/static/img/icons/share-banner.png"
    def tag(key,val,prop=False):
        return f'<meta {"property" if prop else "name"}="{key}" content="{escape(val,quote=True)}">'
    data=[f'<link rel="canonical" href="{escape(url,quote=True)}">',tag("og:type","website",True),tag("og:title",title,True),tag("og:description",description,True),tag("og:url",url,True),tag("og:image",image,True),tag("og:site_name","Fuellytics",True),tag("og:locale","fr_FR",True),tag("twitter:card","summary_large_image"),tag("twitter:title",title),tag("twitter:description",description),tag("twitter:image",image)]
    if path=="/":
        data.append('<script type="application/ld+json">'+json.dumps({"@context":"https://schema.org","@type":"WebSite","name":"Fuellytics","url":url,"description":description,"inLanguage":"fr"},ensure_ascii=False).replace("<","\\u003c")+'</script>')
    return "\n".join(data)
DEFAULT_TILE="https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&FORMAT=image/png&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}"
def map_config():
    url=os.getenv("MAP_TILE_URL","").strip() or DEFAULT_TILE
    credit=os.getenv("MAP_TILE_ATTRIBUTION","").strip() or "© IGN – Plan IGN"
    try:
        if not (url.startswith("/") and not url.startswith("//") or urlsplit(url).scheme=="https") or not all(k in url for k in ("{z}","{x}","{y}")):
            url,credit=DEFAULT_TILE,"© IGN – Plan IGN"
    except ValueError:
        url,credit=DEFAULT_TILE,"© IGN – Plan IGN"
    routing=os.getenv("OSRM_PUBLIC_URL","").strip() or "https://routing.openstreetmap.de/routed-car"
    try:
        if not (routing.startswith("/") and not routing.startswith("//") or urlsplit(routing).scheme=="https"):
            routing="https://routing.openstreetmap.de/routed-car"
    except ValueError:
        routing="https://routing.openstreetmap.de/routed-car"
    provider=os.getenv("MAP_BASEMAP_PROVIDER","raster").strip().lower()
    if provider not in {"raster","openfreemap"}:provider="raster"
    style=os.getenv("MAP_OPENFREEMAP_STYLE","liberty").strip().lower()
    if style not in {"liberty","bright"}:style="liberty"
    return '<script id="mapProviderConfig" type="application/json">'+json.dumps({"url":url,"credit":credit,"osrm":routing,"provider":provider,"vectorStyle":style}).replace("<","\\u003c")+'</script>'


# One semantic navigation and brand component for every public page. The map
# places the two components independently on desktop; the compact mobile grid
# and the editorial header share the same visual rules.
PUBLIC_NAV=(("/","Carte"),("/overview","Stats"),("/about","À propos"))
def public_brand(map_layout=False):
    classes="brandmark fuel-brand" if map_layout else "public-brand fuel-brand"
    return f'<a href="/" class="{classes}" aria-label="Fuellytics - carte"><img src="/static/img/fuellytics_name.svg" alt="Fuellytics" width="130" height="38"></a>'

def public_nav(path, map_layout=False):
    identifier=' id="floatingHeader"' if map_layout else ''
    classes="fuel-nav" if map_layout else "public-nav fuel-nav"
    links=[]
    for url,label in PUBLIC_NAV:
        active=url==path
        links.append('<a href="'+url+'" class="nav-link'+(' current' if active else '')+'"'+(' aria-current="page"' if active else '')+'>'+label+'</a>')
    return f'<nav{identifier} class="{classes}" aria-label="Navigation principale">'+''.join(links)+'</nav>'

def public_header(path):
    return '<header class="public-header fuel-mobile-header">'+public_brand()+public_nav(path)+'</header>'

def apply_public_chrome(html,path):
    from legal import footer
    if '<footer' in html and path != '/':
        html = html.replace('</footer>', footer() + '</footer>', 1)
    return html.replace('<!-- FUEL_PUBLIC_HEADER -->',public_header(path)).replace('<!-- FUEL_MAP_NAV -->',public_nav(path,True)).replace('<!-- FUEL_MAP_BRAND -->',public_brand(True))
