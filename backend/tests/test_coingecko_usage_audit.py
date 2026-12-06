import asyncio
import io
import json
import logging
from types import SimpleNamespace

import httpx
import pytest

from backend import coingecko_usage as usage
from backend.coingecko_usage_audit import parse_usage,read_account_usage


def payload():
    return dict(rate_limit_request_per_minute=100,monthly_call_credit=100000,
                current_total_monthly_calls=1200,current_remaining_monthly_calls=98800,
                api_key_current_total_monthly_calls=800)


def test_usage_separates_account_key_and_unknown_nexus_and_drops_unrequested_data():
    data=parse_usage({**payload(),"api_key":"secret","plan":"secret","nexus_calls":400})
    assert data["counts"]["current_total_monthly_calls"]==1200
    assert data["counts"]["api_key_current_total_monthly_calls"]==800
    assert data["nexus_attribution"]=="UNVERIFIED"
    assert data["subscription_price_usd"] is None
    assert "secret" not in json.dumps(data)


@pytest.mark.parametrize("value",[True,-1,"123",None,float("nan"),10**16])
def test_malformed_account_counts_fail_closed(value):
    with pytest.raises(ValueError):parse_usage({**payload(),"current_total_monthly_calls":value})


def test_operator_read_uses_header_only_and_no_redirect_following():
    calls=[]
    def transport(request):
        calls.append(request)
        assert request.url=="https://pro-api.coingecko.com/api/v3/key"
        assert request.headers["x-cg-pro-api-key"]=="private-key"
        return httpx.Response(200,json={**payload(),"secret":"private-key"})
    data=asyncio.run(read_account_usage(environ={"MININEX_COINGECKO_PRO_API_KEY":"private-key"},
                                      transport=httpx.MockTransport(transport)))
    assert data["status"]=="VERIFIED" and len(calls)==1
    assert "private-key" not in json.dumps(data)


@pytest.mark.parametrize("status",[301,401,403,429,503])
def test_errors_never_expose_provider_body_or_follow_redirect(status):
    calls=[]
    def transport(request):
        calls.append(request)
        return httpx.Response(status,headers={"Location":"https://example.invalid/secret"},text="secret")
    data=asyncio.run(read_account_usage(environ={"MININEX_COINGECKO_PRO_API_KEY":"secret"},
                                      transport=httpx.MockTransport(transport)))
    assert data=={"status":"UNAVAILABLE","http_status":status}
    assert len(calls)==1


def test_no_paid_key_makes_no_request():
    def forbidden(request):pytest.fail("No network without configured paid key")
    result=asyncio.run(read_account_usage(environ={},transport=httpx.MockTransport(forbidden)))
    assert result["reason"]=="PAID_KEY_NOT_CONFIGURED"


def test_telemetry_emits_without_enabling_global_info_or_exposing_secrets(monkeypatch):
    stream=io.StringIO();handler=logging.StreamHandler(stream)
    monkeypatch.setattr(usage.LOG,"handlers",[handler])
    monkeypatch.setattr(usage,"_last_log",None)
    monkeypatch.setattr(usage,"time",SimpleNamespace(monotonic=lambda:3.0))
    monkeypatch.setattr(usage,"_started",1.0)
    root=logging.getLogger();previous=root.level
    root.setLevel(logging.WARNING)
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(429))) as client:
            await usage.tracked_get(client,"https://example.invalid/secret",category="spot",
                                    headers={"x-cg-pro-api-key":"private-key"})
    try:asyncio.run(check())
    finally:root.setLevel(previous)
    output=stream.getvalue()
    assert "spot.http_429" in output and "uptime_seconds" in output and "process" in output
    assert "secret" not in output and "private-key" not in output


def test_cold_boot_first_log_and_sixty_second_spacing(monkeypatch):
    stream=io.StringIO();handler=logging.StreamHandler(stream)
    monkeypatch.setattr(usage.LOG,"handlers",[handler])
    monkeypatch.setattr(usage,"_last_log",None)
    monkeypatch.setattr(usage,"_started",1.0)
    now=[3.0]
    monkeypatch.setattr(usage,"time",SimpleNamespace(monotonic=lambda:now[0]))
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200))) as client:
            for at,expected in [(3.0,1),(3.0,1),(62.99,1),(63.0,2)]:
                now[0]=at
                await usage.tracked_get(client,"https://example.invalid",category="spot")
                assert len(stream.getvalue().splitlines())==expected
    asyncio.run(check())
