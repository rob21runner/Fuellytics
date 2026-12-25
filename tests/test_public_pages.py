"""Release SEO and public provider configuration through actual web entrypoint."""
import json
from fastapi.testclient import TestClient
from main import app
from public_pages import map_config

def test_public_metadata_and_private_indexing_headers(monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL","https://fuel.example")
    monkeypatch.setenv("PUBLIC_INDEXING_ENABLED","false")
    client=TestClient(app)
    overview=client.get("/overview")
    assert overview.status_code==200
    assert 'href="https://fuel.example/overview"' in overview.text
    assert 'content="https://fuel.example/overview"' in overview.text
    assert overview.headers["X-Robots-Tag"]=="noindex, nofollow"
    assert "Disallow: /" in client.get("/robots.txt").text
    about=client.get("/about")
    assert 'href="https://fuel.example/about"' in about.text
    monkeypatch.setenv("PUBLIC_INDEXING_ENABLED","true")
    assert "X-Robots-Tag" not in client.get("/overview").headers
    assert "noindex" in client.get("/not-present").headers["X-Robots-Tag"]
    assert client.get("/not-present").status_code==404

def test_map_configuration_validated_and_public(monkeypatch):
    monkeypatch.setenv("MAP_TILE_URL","javascript:evil/{z}/{x}/{y}")
    monkeypatch.setenv("MAP_TILE_ATTRIBUTION","<script>alert(1)</script>")
    monkeypatch.setenv("OSRM_PUBLIC_URL","https://[")
    data=json.loads(map_config().split(">",1)[1].split("</script>",1)[0])
    assert "PLANIGNV2" in data["url"]
    assert data["osrm"].startswith("https://routing.openstreetmap.de/")
    monkeypatch.setenv("MAP_TILE_URL","/tiles/{z}/{x}/{y}.png")
    monkeypatch.setenv("OSRM_PUBLIC_URL","/routing")
    raw=map_config()
    assert "<script>alert" not in raw
    data=json.loads(raw.split(">",1)[1].split("</script>",1)[0])
    assert data["url"]=="/tiles/{z}/{x}/{y}.png"
    assert data["osrm"]=="/routing"


def test_vector_map_provider_is_opt_in_and_style_allowlisted(monkeypatch):
    monkeypatch.delenv("MAP_BASEMAP_PROVIDER", raising=False)
    monkeypatch.delenv("MAP_OPENFREEMAP_STYLE", raising=False)
    def config():
        return json.loads(map_config().split(">",1)[1].split("</script>",1)[0])
    assert config()["provider"]=="raster"
    monkeypatch.setenv("MAP_BASEMAP_PROVIDER","openfreemap")
    monkeypatch.setenv("MAP_OPENFREEMAP_STYLE","bright")
    data=config()
    assert data["provider"]=="openfreemap" and data["vectorStyle"]=="bright"
    assert "PLANIGNV2" in data["url"]
    monkeypatch.setenv("MAP_OPENFREEMAP_STYLE","https://untrusted.example/style")
    assert config()["vectorStyle"]=="liberty"
    monkeypatch.setenv("MAP_BASEMAP_PROVIDER","invalid")
    assert config()["provider"]=="raster"
