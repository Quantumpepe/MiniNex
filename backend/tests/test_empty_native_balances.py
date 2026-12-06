"""Confirmed empty accounts are zero; transport and proof failures are unknown."""
import asyncio
import json
import httpx
import pytest
from backend import native_coin_balances as native
from backend.tests.test_native_coin_balances import XRP, TRX


def run(coin, address, replies):
    calls = []
    def respond(request):
        calls.append(json.loads(request.content))
        reply = replies[len(calls)-1]
        if isinstance(reply, Exception):
            raise reply
        return httpx.Response(200, json=reply)
    async def read():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await native._read_one(client, coin, address)
    return asyncio.run(read()), calls


def proof():
    return [
        {"result":{"status":"error","error":"actNotFound"}},
        {"result":{"status":"success","validated":True,"ledger_index":123}},
        {"result":{"status":"error","error":"actNotFound","request":{
            "method":"account_info","params":[{"account":XRP,"ledger_index":123}]}}},
    ]


def test_xrp_absence_is_confirmed_in_a_specific_validated_ledger():
    value,calls=run('XRP',XRP,proof())
    assert value == '0'
    assert calls[-1]['params'] == [{'account':XRP,'ledger_index':123}]
    assert [c['method'] for c in calls] == ['account_info','ledger','account_info']


@pytest.mark.parametrize('damage',['unvalidated','bad_index','wrong_account','wrong_ledger','other_error','missing_echo','http'])
def test_xrp_bad_absence_proof_never_becomes_zero(damage):
    rows=proof()
    if damage=='unvalidated': rows[1]['result']['validated']=False
    if damage=='bad_index': rows[1]['result']['ledger_index']=True
    if damage=='wrong_account': rows[2]['result']['request']['params'][0]['account']='other'
    if damage=='wrong_ledger': rows[2]['result']['request']['params'][0]['ledger_index']=124
    if damage=='other_error': rows[2]['result']['error']='lgrNotFound'
    if damage=='missing_echo': del rows[2]['result']['request']
    if damage=='http': rows[1]=httpx.ReadTimeout('offline')
    with pytest.raises((ValueError,httpx.HTTPError)):
        run('XRP',XRP,rows)


def test_xrp_account_created_between_reads_returns_real_balance():
    rows=proof();rows[2]={'result':{'status':'success','validated':True,
        'account_data':{'Account':XRP,'Balance':'12000000'}}}
    assert run('XRP',XRP,rows)[0]=='12'


@pytest.mark.parametrize('body',[{}, {'address':TRX}, {'address':TRX,'balance':0}])
def test_tron_confirmed_empty_or_default_zero_account(body):
    value,calls=run('TRX',TRX,[body])
    assert value=='0'
    assert calls==[{'address':TRX,'visible':True}]


@pytest.mark.parametrize('body',[{'Error':'bad address'}, {'error':'rate limit'}, {'address':'other'}, [], {'address':TRX,'balance':None}, {'address':TRX,'balance':True}])
def test_tron_malformed_or_error_is_not_zero(body):
    with pytest.raises(ValueError): run('TRX',TRX,[body])


def test_tron_invalid_address_is_rejected_before_empty_response():
    with pytest.raises(ValueError): run('TRX','invalid',[{}])
