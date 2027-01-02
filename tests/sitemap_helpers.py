from urllib.parse import urlsplit
from xml.etree import ElementTree as ET


def sitemap_urls(client):
    index = ET.fromstring(client.get("/sitemap.xml").content)
    assert index.tag.endswith("sitemapindex")
    urls = []
    for node in index.findall(".//{*}loc"):
        response = client.get(urlsplit(node.text).path)
        assert response.status_code == 200
        root = ET.fromstring(response.content)
        assert root.tag.endswith("urlset")
        urls.extend(loc.text for loc in root.findall(".//{*}loc"))
    return urls
