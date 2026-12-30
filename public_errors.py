"""Real 404 for page navigation, preserve API errors and private endpoints."""
from pathlib import Path
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse
from public_pages import apply_public_chrome

NOT_FOUND = Path(__file__).with_name("templates") / "not-found.html"
PRIVATE_PREFIXES = ("/api/", "/admin", "/account", "/billing", "/monetization",
                    "/privacy", "/track", "/ads", "/stations", "/static",
                    "/price-notifications", "/health")

async def public_http_error(request, exc):
    if (exc.status_code == 404 and request.method == "GET"
            and "text/html" in request.headers.get("accept", "").lower()
            and not request.url.path.startswith(PRIVATE_PREFIXES)):
        html = apply_public_chrome(NOT_FOUND.read_text(encoding="utf-8"), "")
        return HTMLResponse(html, status_code=404, headers={
            "Cache-Control":"no-store", "X-Robots-Tag":"noindex, nofollow"})
    return await http_exception_handler(request, exc)
