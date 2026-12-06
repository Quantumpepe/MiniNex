import pytest
from fastapi.testclient import TestClient
from backend import app as api
from backend.system_status import public_system_status
from backend.coingecko_provider import MARKET_ASSETS


@pytest.mark.parametrize('live',['true','false','1',''])
def test_configuration_never_implies_owner_or_market_readiness(monkeypatch,live):
    monkeypatch.setenv('MININEX_LIVE_TRADING_ENABLED',live)
    monkeypatch.setenv('DATABASE_URL','private-database-secret')
    monkeypatch.setenv('MININEX_COINGECKO_PRO_API_KEY','private-price-secret')
    status=public_system_status()
    assert status['live']=='OWNER_SCOPED_VERIFICATION_REQUIRED'
    assert status['market_assets']==list(MARKET_ASSETS)
    assert all(status[key] is False for key in (
        'live_and_paper_funds_shared','wallet_authorization_verified',
        'market_freshness_verified','database_readiness_verified',
        'transaction_submitted_by_this_endpoint'))
    assert 'private-' not in str(status)


def test_public_status_and_health_do_not_contact_dependencies(monkeypatch):
    import httpx,psycopg
    def unexpected(*a,**kw):raise AssertionError('Liveness must not access dependencies')
    monkeypatch.setattr(psycopg,'connect',unexpected)
    monkeypatch.setattr(httpx,'get',unexpected)
    monkeypatch.setenv('RENDER_GIT_COMMIT','a'*40)
    client=TestClient(api.app)
    for path in ('/health','/api/system/status'):
        response=client.get(path)
        assert response.status_code==200
        assert response.headers['cache-control']=='no-store'
        assert response.json()['build_commit']=='a'*40
    root=client.get('/').json()
    assert root['legacy_flags_scope']=='PUBLIC_DEMO_ONLY'
    assert root['system_status_endpoint']=='/api/system/status'
