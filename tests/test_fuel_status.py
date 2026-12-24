from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fuel_data import fuel_status, price_alert_eligible


NOW = datetime(2026, 10, 25, 15, tzinfo=timezone.utc)  # Sunday after Friday's price update.


def row(**overrides):
    return SimpleNamespace(**{
        'fuel_type': 'E10', 'price': 1.799, 'is_sold': True, 'is_available': True,
        'rupture_type': None, 'rupture_started_at': None,
        'source_seen_at': NOW-timedelta(minutes=10),
        'price_updated_at': NOW-timedelta(days=2, hours=4), **overrides,
    })


def test_weekend_price_is_not_old_when_source_still_seen(monkeypatch):
    monkeypatch.delenv('PRICE_STALE_SECONDS', raising=False)
    monkeypatch.delenv('SYNC_STALE_SECONDS', raising=False)
    result = fuel_status(row(), now=NOW)
    assert result['available']
    assert not result['price_stale']
    assert not result['data_stale']
    assert result['freshness'] == 'fresh'


def test_delayed_import_is_separate_from_recent_price(monkeypatch):
    monkeypatch.delenv('PRICE_STALE_SECONDS', raising=False)
    monkeypatch.delenv('SYNC_STALE_SECONDS', raising=False)
    result = fuel_status(row(source_seen_at=NOW-timedelta(hours=2)), now=NOW)
    assert result['available']  # Last known source state, not invented stock-out.
    assert result['data_stale']
    assert not result['price_stale']


def test_genuinely_old_price_retains_its_warning(monkeypatch):
    monkeypatch.delenv('PRICE_STALE_SECONDS', raising=False)
    result = fuel_status(row(price_updated_at=NOW-timedelta(days=8)), now=NOW)
    assert result['price_stale']


def test_missing_price_is_unknown_not_rupture_or_old_information():
    result = fuel_status(row(price=None, price_updated_at=None, is_available=False), now=NOW)
    assert result['availability_state'] == 'unknown'
    assert result['freshness'] == 'fresh'
    assert not result['available'] and result['price'] is None


def test_thirty_minute_schedule_has_refresh_margin(monkeypatch):
    monkeypatch.delenv('SYNC_STALE_SECONDS', raising=False)
    assert not fuel_status(row(source_seen_at=NOW-timedelta(minutes=35)), now=NOW)['data_stale']
    monkeypatch.setenv('SYNC_STALE_SECONDS', '1800')
    assert fuel_status(row(source_seen_at=NOW-timedelta(minutes=35)), now=NOW)['data_stale']


def test_price_alert_requires_available_and_recent_source_and_price(monkeypatch):
    monkeypatch.delenv('PRICE_STALE_SECONDS', raising=False)
    monkeypatch.delenv('SYNC_STALE_SECONDS', raising=False)
    assert price_alert_eligible(fuel_status(row(),now=NOW))  # Weekend price remains valid.
    for values in [dict(price=None),dict(price=0),dict(price=float('nan')),
                   dict(price=float('inf')),dict(is_available=False),dict(is_sold=False),
                   dict(rupture_type='temporaire'),dict(rupture_type='definitive'),
                   dict(source_seen_at=NOW-timedelta(hours=2)),
                   dict(price_updated_at=NOW-timedelta(days=8)),dict(price_updated_at=None)]:
        assert not price_alert_eligible(fuel_status(row(**values),now=NOW)),values
    assert not price_alert_eligible({})
