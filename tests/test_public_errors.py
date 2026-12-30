from fastapi.testclient import TestClient
from main import app

def test_missing_public_url_has_real_html404_and_preserves_json_api():
    client=TestClient(app)
    response=client.get("/ancienne-page-inconnue",headers={"Accept":"text/html"})
    assert response.status_code==404
    assert "Retour à la carte" in response.text
    assert response.headers["X-Robots-Tag"]=="noindex, nofollow"
    response=client.get("/api/unknown",headers={"Accept":"text/html"})
    assert response.status_code==404
    assert response.json()["detail"]=="Not Found"
    assert client.get("/ancienne-page-inconnue").json()["detail"]=="Not Found"
