from contextlib import nullcontext
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from backend import live_home_history as m
from backend import app as api


@pytest.fixture
def reads(monkeypatch):
    calls=[]
    class Connection:
        def transaction(self):
            return nullcontext()
    conn=Connection()
    monkeypatch.setattr(m,'_db_url',lambda:'test-db')
    monkeypatch.setattr(m,'_ensure_schema',lambda db:calls.append(('schema',db)))
    monkeypatch.setattr(m.psycopg,'connect',lambda *a,**kw:(calls.append(('connect',a)),nullcontext(conn))[1])
    def evm(did,**kw):
        assert kw['_connection'] is conn
        assert kw['include_valuation'] is False
        calls.append(('evm',did,kw['asset'],kw['limit']))
        return {'asset':kw['asset'],'fills':[]}
    def native(did,**kw):
        assert kw['_connection'] is conn
        calls.append(('native',did,kw['asset'],kw['limit']))
        return {'asset':kw['asset'],'orders':[]}
    monkeypatch.setattr(m,'get_owner_evm_fill_history',evm)
    monkeypatch.setattr(m,'get_owner_native_live_order_status',native)
    return calls


def test_all_sources_share_one_connection_and_owner(reads):
    r=m.read_live_home_history('did:privy:alice')
    assert r['status']=='ready' and len(r['sources'])==16
    assert r['includes_simulation'] is False
    assert sum(x[0]=='connect' for x in reads)==1
    assert all(x[1]=='did:privy:alice' for x in reads if x[0] in ('evm','native'))


def test_single_asset_avoids_other_reads_and_has_no_cross_owner_cache(reads):
    m.read_live_home_history('did:privy:alice','ETH')
    m.read_live_home_history('did:privy:bob','LINK')
    assert [x[1:3] for x in reads if x[0]=='evm']==[
        ('did:privy:alice','ETH'),('did:privy:bob','LINK')]
    assert not any(x[0]=='native' for x in reads)


def test_source_failure_remains_partial(reads,monkeypatch):
    def fail(*a,**kw):raise HTTPException(503,'private detail')
    monkeypatch.setattr(m,'get_owner_native_live_order_status',fail)
    r=m.read_live_home_history('did:privy:alice','BTC')
    assert r['status']=='partial'
    assert r['sources'][1]['report'] is None
    assert 'private detail' not in str(r)


def test_bad_scope_rejected_before_database(reads):
    with pytest.raises(HTTPException):m.read_live_home_history('did:privy:alice','PAPER')
    assert not reads


def test_endpoint_requires_auth_and_never_caches_private_response(monkeypatch):
    def reject(auth):raise HTTPException(401,'Login required')
    monkeypatch.setattr(api,'verify_privy_bearer',reject)
    client=TestClient(api.app)
    assert client.get('/api/live/home-history').status_code==401
    monkeypatch.setattr(api,'verify_privy_bearer',lambda auth:{'user_id':'did:privy:alice'})
    monkeypatch.setattr(m,'read_live_home_history',lambda did,scope:{'did':did,'scope':scope})
    r=client.get('/api/live/home-history?scope=ETH')
    assert r.json()=={'did':'did:privy:alice','scope':'ETH'}
    assert r.headers['cache-control']=='private, no-store'


@pytest.mark.parametrize('revision',['','main','secret-not-a-commit','a'*40])
def test_health_exposes_only_a_valid_deployed_commit(monkeypatch,revision):
    monkeypatch.setenv('RENDER_GIT_COMMIT',revision)
    response=TestClient(api.app).get('/health')
    assert response.status_code==200
    assert response.json()==({'status':'ok','build_commit':revision}
                             if revision=='a'*40 else {'status':'ok'})
