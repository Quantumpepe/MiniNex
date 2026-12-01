"""Direct LINK/QNT/UNI live economics: prospective, never a signer."""
from decimal import Decimal

import pytest

from backend.live_direct_token_exit_review import review_direct_token_quote
from backend.shared_evm_policy_reference_rates import _IDS

NOW=1000000
WALLET="0x"+"ab"*20


def inputs(asset="LINK",mode="SPOT_SHORT",price="9.95",output="98",decline=-0.25):
    atomic=int(Decimal(output)*10**6)
    words=[0,0,0,0,10*10**18,atomic,0]
    report={
        "mode":"RECONCILED_EVM_FIFO_NET_READ_ONLY","asset":asset,
        "wallet_address":WALLET,"fee_assessed":False,
        "remaining_fifo_units":"10","remaining_fifo_acquisition_usd":"100",
        "remaining_fifo_total_cost_usd":"101.5",
        "asset_transfer_audit":{
            "external_inventory_reconciled":True,
            "all_asset_movements_match_verified_orders":True,
            "no_other_execution_costs_verified":True,
        },
    }
    prepared={"asset":asset,"side":"SELL","stable":"USDC","input_amount":"10",
        "chain_id":1,"exact_swap_abi_and_amount_verified":True,
        "wallet_identity_verified":True,"transaction_expires_at":NOW+30,
        "wallet_address":WALLET,"unsigned_transaction":{
            "data":"0x04e45aaf"+"".join(f"{w:064x}" for w in words)}}
    rates={_IDS[a]:{"usd":v,"last_updated_at":NOW} for a,v in
           [(asset,price),("ETH","2000"),("USDC","1")]}
    return dict(report=report,prepared=prepared,asset=asset,stable="USDC",amount="10",
                rates=rates,now=NOW,gas_units=100000,gas_price_wei=6_000_000_000,
                mode=mode,decision={"m60":decline,"m180":decline},
                rebuy_input_atomic=100_000_000,rebuy_gas_units=150000)


@pytest.mark.parametrize("asset",["LINK","QNT","UNI"])
def test_small_spot_decline_cannot_pay_both_transactions(asset):
    result=review_direct_token_quote(**inputs(asset))
    assert result["allow_ordinary_sell"] is False
    assert result["reason"]=="SPOT_DOWNTREND_COST_NOT_COVERED"


def test_spot_large_enough_decline_allows_hypothetical_cycle():
    result=review_direct_token_quote(**inputs(price="9.95",output="98",decline=-7))
    assert result["allow_ordinary_sell"] is True


@pytest.mark.parametrize("mode",["LONG","AUTO","SPOT_SHORT"])
def test_true_protective_exit_does_not_require_reverse_quote(mode):
    args=inputs(mode=mode,price="9.3",output="93")
    args["rebuy_input_atomic"]=None
    args["rebuy_gas_units"]=None
    result=review_direct_token_quote(**args)
    assert result["allow_ordinary_sell"] is True
    assert result["reason"]=="LIVE_RISK_EMERGENCY_EXIT"


@pytest.mark.parametrize("mode",["LONG","AUTO"])
def test_net_loss_despite_higher_market_price_holds(mode):
    result=review_direct_token_quote(**inputs(mode=mode,price="10.2",output="102"))
    assert result["allow_ordinary_sell"] is False
    assert result["reason"]=="NET_EXIT_NOT_PROFITABLE"


def test_missing_reverse_route_cannot_authorize_ordinary_exit():
    args=inputs()
    args["rebuy_input_atomic"]=None
    with pytest.raises(ValueError):
        review_direct_token_quote(**args)


def test_reentry_uses_only_previous_sale_not_other_wallet_cash(monkeypatch):
    import asyncio
    import backend.live_direct_token_exit_review as mod
    monkeypatch.setattr(mod.time,"time",lambda:NOW)
    async def rpc(client,*,method,params,req_id):
        return hex(100000 if method=="eth_estimateGas" else 6_000_000_000)
    monkeypatch.setattr(mod,"_rpc",rpc)
    args=inputs()
    report=args["report"]
    report["remaining_fifo_units"]="0"
    report["closed_trades"]=[{
        "stable":"USDC","sold_quantity":"10",
        "sale_stable_quantity":"98","sale_proceeds_after_sell_costs_usd":"96.5",
    }]
    tx=args["prepared"]["unsigned_transaction"]
    tx.update({"from":WALLET,"to":"0x"+"cd"*20,"value":"0x0"})
    args["prepared"]["side"]="BUY"
    def quote(amount,output):
        args["prepared"]["input_amount"]=amount
        words=[0,0,0,0,int(Decimal(amount)*10**6),
               int(Decimal(output)*10**18),0]
        tx["data"]="0x04e45aaf"+"".join(f"{w:064x}" for w in words)
        return asyncio.run(mod.review_direct_token_rebuy(
            report=report,prepared=args["prepared"],asset="LINK",stable="USDC",
            amount=amount,rates=args["rates"],client=None))
    assert quote("100","10.1")["resize"]=="95.000000"
    assert quote("95","9.9")["allowed"] is False
    assert quote("95","10.1")["allowed"] is True
    report["remaining_fifo_units"]="1"
    assert quote("95","10.1")["reason"]=="SPOT_POSITION_ALREADY_OPEN"


@pytest.mark.parametrize("mode",["LONG","AUTO","SPOT_SHORT"])
def test_live_buy_budget_includes_exact_network_estimate(monkeypatch,mode):
    import asyncio
    import backend.live_direct_token_exit_review as mod
    monkeypatch.setattr(mod.time,"time",lambda:NOW)
    async def rpc(client,*,method,params,req_id):
        return hex(100000 if method=="eth_estimateGas" else 6_000_000_000)
    monkeypatch.setattr(mod,"_rpc",rpc)
    args=inputs()
    args["report"].update(closed_trades=[],remaining_fifo_units="0")
    prepared=args["prepared"]
    prepared["side"]="BUY"
    prepared["unsigned_transaction"].update({"from":WALLET,"to":"0x"+"cd"*20,"value":"0x0"})
    def quote(amount):
        prepared["input_amount"]=amount
        words=[0,0,0,0,int(Decimal(amount)*10**6),9*10**18,0]
        prepared["unsigned_transaction"]["data"]="0x04e45aaf"+"".join(f"{w:064x}" for w in words)
        return asyncio.run(mod.review_direct_token_rebuy(
            report=args["report"],prepared=prepared,asset="LINK",stable="USDC",
            amount=amount,rates=args["rates"],client=None,mode=mode,maximum_input_amount="100"))
    assert quote("100")["resize"]=="98.500000"
    assert quote("98.5")["allowed"] is True
