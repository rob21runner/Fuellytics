from fastapi import FastAPI, Depends, Request, Response, BackgroundTasks
from contextlib import asynccontextmanager
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse
from starlette.middleware.gzip import GZipMiddleware
import os
import re
from html import unescape
from public_pages import metadata, indexing_enabled, map_config, apply_public_chrome

from dotenv import load_dotenv
load_dotenv(dotenv_path="./.env")

from routes import stations, track, admin, recap, trips, account, cities, reports, push, sharing, admin_setup, advertising
from db import engine, get_db
from audience_counts import schedule as count_page
from routes import audience, station_pages, adsense as adsense_routes, legal_pages
from sqlalchemy.orm import Session
from logger import log_status, log_info_start, log_error


@asynccontextmanager
async def lifespan(app: FastAPI):
    await log_status(True)
    yield
    await log_status(False)

app = FastAPI(lifespan=lifespan)
from starlette.exceptions import HTTPException as StarletteHTTPException
from public_errors import public_http_error
app.add_exception_handler(StarletteHTTPException, public_http_error)
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)


@app.middleware('http')
async def private_account_responses(request,call_next):
    path = request.url.path
    sitemap_path = path == "/sitemap.xml" or bool(re.fullmatch(
        r"/sitemap-(?:pages|villes|stations)(?:-[1-9][0-9]{0,5})?[.]xml", path
    )) or bool(re.fullmatch(r"/sitemaps/places/[1-9][0-9]*[.]xml", path))
    # After an approved cutover, redirect only public GET/HEAD pages from
    # specifically configured former domains, preserving link/query semantics.
    # Never redirect payment webhooks, account or administrative endpoints.
    from monetization import public_url
    aliases = {host.strip().lower() for host in os.getenv("PUBLIC_LEGACY_HOSTS", "").split(",") if host.strip()}
    if (request.method in ("GET", "HEAD") and request.url.hostname in aliases
            and (sitemap_path or path in ("/", "/overview", "/about", "/mentions-legales", "/confidentialite", "/cgu", "/cgv", "/retractation", "/privacy", "/sitemap.xml", "/robots.txt")
                 or path.startswith(("/station/", "/station-service/", "/prix-carburant", "/sitemaps/")))):
        from urllib.parse import urlsplit
        canonical = public_url()
        if urlsplit(canonical).hostname not in (None, request.url.hostname):
            destination = canonical + path + ("?" + request.url.query if request.url.query else "")
            return RedirectResponse(destination, status_code=308, headers={"Cache-Control": "public, max-age=300"})
    response=await call_next(request)
    if (path.startswith(('/account','/billing','/monetization','/privacy','/ads','/track',
                         '/admin','/api/admin/','/price-notifications/')) or
            (path.startswith('/stations/') and path.endswith('/reports'))):
        account.private(response)
    if not indexing_enabled() or (not sitemap_path and path not in ("/","/overview","/about","/mentions-legales","/confidentialite","/cgu","/cgv") and not path.startswith(("/prix-carburant", "/station-service/"))):
        response.headers["X-Robots-Tag"]="noindex, nofollow"
    return response

def render_public_template(name,path):
    with open(f"templates/{name}",encoding="utf-8") as f:
        html=f.read()
    title=unescape(re.search(r"<title>(.*?)</title>",html).group(1))
    description=unescape(re.search(r'<meta name="description" content="([^"]*)"',html).group(1))
    html=html.replace("</body>",'<script src="/static/js/daily-audience.js?v=1" defer></script></body>')
    html=html.replace("</head>",'<link rel="stylesheet" href="/static/css/audience-choice.css?v=4"></head>').replace("</body>",'<script src="/static/js/audience-choice.js?v=2"></script></body>')
    return apply_public_chrome(html,path).replace("<!-- PUBLIC_METADATA -->",metadata(title,description,cities.canonical_origin(),path)).replace("<!-- PUBLIC_MAP_CONFIG -->",map_config())

app.include_router(cities.router)
app.mount("/static", StaticFiles(directory="static"), name="static")
app.include_router(stations.router)
app.include_router(track.router)
app.include_router(admin.router)
app.include_router(admin.page_router)
app.include_router(admin_setup.router)
app.include_router(audience.router)
app.include_router(advertising.router)
app.include_router(adsense_routes.router)
app.include_router(recap.router)
app.include_router(trips.router)
app.include_router(account.router)
app.include_router(legal_pages.router)
app.include_router(reports.router)
app.include_router(push.router)
app.include_router(sharing.router)
app.include_router(station_pages.router)

favicon_path = 'favicon.ico'

@app.get("/price-notification-worker.js", include_in_schema=False)
def price_notification_worker():
    return FileResponse("static/js/price-notification-worker.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})

@app.get('/favicon.ico', include_in_schema=False)
async def favicon():
    return FileResponse(favicon_path)

@app.get("/", response_class=HTMLResponse)
def root(request:Request,response:Response,background:BackgroundTasks,db:Session=Depends(get_db)):
    import json
    import billing
    from monetization import DEVICE_COOKIE, purchase_offer_enabled
    from advertising import campaign
    free=billing.is_ad_free(db,request)
    value=dict(purchase_offer_enabled=purchase_offer_enabled(),ad_free=free,campaign=None if free else campaign(db))
    bootstrap='<script id="monetizationBootstrap" type="application/json">'+json.dumps(value).replace('<','\\u003c')+'</script>'
    account.private(response)
    count_page(background,db,"map")
    return render_public_template("index.html","/").replace("<!-- MONETIZATION_BOOTSTRAP -->",bootstrap)

@app.get("/overview", response_class=HTMLResponse)
def overview(background:BackgroundTasks, db:Session=Depends(get_db)):
    count_page(background,db,"overview")
    return render_public_template("overview.html","/overview")

@app.get("/about", response_class=HTMLResponse)
def about(background:BackgroundTasks, db:Session=Depends(get_db)):
    count_page(background,db,"about")
    from monetization import purchase_offer_enabled
    html=render_public_template("about.html","/about")
    if not purchase_offer_enabled():html=html.replace("L’achat Sans Pub est un paiement unique de 2 €.", "Les nouveaux achats Sans Pub ne sont pas proposés actuellement. Les accès déjà achetés restent restaurables.").replace("Paramètres et Sans Pub","Paramètres")
    return html

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(
    _: str = Depends(admin.check_admin)
):
    with open("templates/admin.html", encoding="utf-8") as f:
        return f.read()

@app.get("/health")
def health():
    from health import database_health
    return database_health(engine)


if __name__ == "__main__":

    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8010)
