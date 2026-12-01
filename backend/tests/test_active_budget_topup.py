from copy import deepcopy
from decimal import Decimal
import pytest
from fastapi import HTTPException
from backend import paper_budget_topup as paper, live_budget_topup as live
from backend.user_paper import _restore,_paper_state_with_runtime

ASSETS="BTC ETH BNB SOL XRP TRX POL AVAX LINK QNT UNI ARB".split()
DID="did:privy:owner"
WALLET="0x"+"ab"*20

class Cursor:
    def __init__(self,rows):
        self.rows=iter(rows);self.calls=[]
    def execute(self,sql,args=()):
        self.calls.append((" ".join(sql.split()),args))
    def fetchone(self):
        return next(self.rows)
    def fetchall(self):
        return []

@pytest.mark.parametrize("asset",ASSETS)
@pytest.mark.parametrize("status",["ACTIVE","PAUSED"])
def test_paper_adds_to_existing_baseline_without_touching_position(asset,status):
    initial={"stable_cash":20.0,"coin_quantity":2.0,"cost_basis":75.0,
        "initial_equity":100.0,"realized_profit":-5.0,"trade_count":3,
        "last_sold_quantity":4.0,"last_sale_proceeds":75.0,
        "runtime_started_at":100.0,"runtime_elapsed_seconds":20.0}
    row={"asset":asset,"status":status,"settlement":"USDC","strategy_mode":"SPOT_SHORT",
         "horizon":"15m","budget_percent":2,"initial_demo_cash":Decimal(100),
         "revision":2,"state_json":initial}
    updated={**row,"initial_demo_cash":Decimal(600),"revision":3,
             "state_json":{**initial,"stable_cash":520.0,"initial_equity":600.0}}
    cur=Cursor([row,updated])
    before=deepcopy(row)
    result=paper.topup_locked(cur,did=DID,asset=asset,additional_usd=500,expected_budget_usd=100)
    sql,args=cur.calls[1]
    assert args[0]==Decimal(600)
    state=args[1].obj
    assert state["stable_cash"]==520 and state["initial_equity"]==600
    for key in ("coin_quantity","cost_basis","realized_profit","trade_count","last_sale_proceeds","runtime_started_at"):
        assert state[key]==initial[key]
    assert row==before and result["status"]==status
    assert Decimal(result["demo_start_cash"])==600
    assert "UPDATE" in sql and "INSERT" not in sql
    if asset in ("BTC","ETH"):
        assert state["explicit_paper_budget"] is True
        p=_restore(asset,"USDC",state,Decimal(600))
        assert _paper_state_with_runtime(p,state,123,active=True)["explicit_paper_budget"] is True
    with pytest.raises(HTTPException) as e:
        paper.topup_locked(Cursor([updated]),did=DID,asset=asset,additional_usd=500,expected_budget_usd=100)
    assert e.value.status_code==409

@pytest.mark.parametrize("asset",ASSETS)
def test_live_prepare_only_saves_pending_revision(monkeypatch,asset):
    session={"status":"ACTIVE","stable":"USDC","wallet_address":WALLET,"budget_revision":7}
    monkeypatch.setattr(live,"_locked",lambda *a:({},session))
    monkeypatch.setattr(live,"_view",lambda *a:{"status":"READY","revision":7,"budget_usd":"100"})
    monkeypatch.setattr(live,"_guard_pending",lambda *a:None)
    cur=Cursor([{"revision":8}])
    result=live.prepare_locked(cur,did=DID,asset=asset,additional_usd=500,
                              expected_budget_usd="100",expected_revision=7)
    assert result["status"]=="APPROVAL_REQUIRED"
    assert result["target_budget_usd"]=="600"
    assert result["budget_usd"]=="100"
    assert result["target_revision"]==8
    assert cur.calls[0][1][0]==600
    assert cur.calls[-1][1]==(DID,asset,Decimal(100),Decimal(600),7,8)
    assert not any("UPDATE mininex_live_evm_auto_sessions" in sql for sql,_ in cur.calls)
    monkeypatch.setattr(live,"_view",lambda *a:result)
    with pytest.raises(HTTPException):
        live.prepare_locked(Cursor([]),did=DID,asset=asset,additional_usd=500,
                            expected_budget_usd="100",expected_revision=7)

@pytest.mark.parametrize("asset",ASSETS)
def test_verified_live_revision_updates_only_existing_session(monkeypatch,asset):
    pending={"previous_budget":Decimal(100),"target_budget":Decimal(600),"old_revision":7,"target_revision":8}
    cur=Cursor([pending,{"status":"ACTIVE"}])
    claim={"new_coin":asset,"wallet_address":WALLET,
           "target_revisions_json":{asset:8},"target_scopes_json":{asset:{"stable":"USDC"}}}
    live.finish_locked(cur,did=DID,claim=claim)
    sql,args=cur.calls[1]
    assert "SET budget_revision=%s,updated_at=now()" in sql
    assert "started_by_owner_at" not in sql and "SET status" not in sql
    assert args==(8,DID,asset,7,"USDC",WALLET)
    assert cur.calls[2][0].startswith("DELETE FROM mininex_live_budget_topups")

def test_pending_order_defers_preparation_without_setting_budget(monkeypatch):
    monkeypatch.setattr(live,"pending_bridge_order",lambda *a:True)
    cur=Cursor([])
    with pytest.raises(HTTPException):
        live._guard_pending(cur,DID,"LINK")
    assert cur.calls==[]

def test_live_approval_must_match_pending_target_revision():
    cur=Cursor([{"old_revision":7,"target_revision":8}])
    with pytest.raises(HTTPException):
        live.finish_locked(cur,did=DID,claim={"new_coin":"LINK","target_revisions_json":{"LINK":9}})
    assert len(cur.calls)==1
