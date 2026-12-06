import pytest
from fastapi import HTTPException
from backend import wrapped_conversion_status as m


class Cursor:
    def __init__(self, blocked_at=None, bad=False):
        self.queries = []
        self.blocked_at = blocked_at
        self.bad = bad
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def execute(self, query, args=None): self.queries.append((query, args))
    def fetchone(self): return (None,) if self.bad else (len(self.queries) == self.blocked_at,)


def install(monkeypatch, cursor):
    class Connection:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def cursor(self): return cursor
    monkeypatch.setattr(m, '_db_url', lambda: 'test')
    monkeypatch.setattr(m, '_ensure_schema', lambda _: None)
    monkeypatch.setattr(m.psycopg, 'connect', lambda *a, **kw: Connection())


@pytest.mark.parametrize('asset', ['ETH', 'BNB', 'POL', 'AVAX'])
def test_all_wrappers_read_only_scoped_without_history_limit(monkeypatch, asset):
    cursor = Cursor()
    install(monkeypatch, cursor)
    result = m.get_wrapped_conversion_status('did:privy:owner', asset=asset)
    assert result['asset'] == asset
    assert result['trading_or_orders_active'] is False
    assert result['signing_authorized'] is False
    for query, args in cursor.queries[1:]:
        assert query.startswith('SELECT EXISTS(')
        assert 'privy_did=%s' in query
        assert args[0] == 'did:privy:owner'
        assert 'LIMIT' not in query
        if asset in ('BNB', 'POL'):
            assert 'asset=%s' in query and args[1] == asset


def test_every_pending_category_blocks_conversion(monkeypatch):
    count = len(m.conversion_checks('did:privy:owner', 'ETH'))
    for position in range(2, count + 2):
        install(monkeypatch, Cursor(blocked_at=position))
        assert m.get_wrapped_conversion_status('did:privy:owner', asset='ETH')['trading_or_orders_active'] is True


def test_missing_or_failed_status_fails_closed(monkeypatch):
    install(monkeypatch, Cursor(bad=True))
    with pytest.raises(HTTPException) as error:
        m.get_wrapped_conversion_status('did:privy:owner', asset='POL')
    assert error.value.status_code == 503
    with pytest.raises(HTTPException):
        m.get_wrapped_conversion_status('did:privy:owner', asset='BTC')


@pytest.mark.parametrize('asset', ['ETH', 'BNB', 'POL', 'AVAX'])
def test_conversion_queries_execute_on_isolated_ci_postgres(asset):
    import os
    import uuid
    if os.getenv('CI', '').lower() != 'true' or not os.getenv('DATABASE_URL'):
        pytest.skip('Isolated PostgreSQL CI database required')
    result = m.get_wrapped_conversion_status('did:privy:unwrap_ci_' + uuid.uuid4().hex, asset=asset)
    assert result['trading_or_orders_active'] is False
    assert result['signing_authorized'] is False
