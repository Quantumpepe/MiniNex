import test from 'node:test';
import assert from 'node:assert/strict';
import {summarizeVerifiedWalletPortfolio} from '../src/walletPortfolio.js';
import {appendLiveEquity} from '../src/livePortfolioHistory.js';

function core(balance='0',status='verified') {
  return {mode:'VERIFIED_READ_ONLY',wallet_ownership_verified:true,
    real_trading_enabled:false,automatic_signing_enabled:false,
    wallet_funds_used_for_paper:false,pricing:'NATIVE_UNITS_ONLY',wallets:{},
    balances:Object.fromEntries(['BTC','ETH','USDC','USDT'].map(asset=>[asset,{
      network:asset==='BTC'?'bitcoin-mainnet':'ethereum-mainnet',
      status,balance:status==='verified'?balance:null,
    }]))};
}

test('verified empty subset can display zero without fabricating a total or history',()=>{
  const r=summarizeVerifiedWalletPortfolio({core:core()}, {}, Date.now());
  assert.equal(r.displayZeroSubtotal,true);
  assert.equal(r.incomplete,true);
  assert.equal(r.valuationAvailable,false);
  assert.equal(r.equity,null);
  assert.equal(r.observedEquityUsd,null);
  assert.deepEqual(appendLiveEquity([],r,Date.now()),[]);
});

for(const status of ['unavailable','wallet_missing'])
  test(`${status} sources are not proof of verified zero balances`,()=>{
    const r=summarizeVerifiedWalletPortfolio({core:core(null,status)}, {}, Date.now());
    assert.equal(r.displayZeroSubtotal,false);
    assert.equal(r.valuationAvailable,false);
  });

test('a known positive but unpriced holding prevents the zero display',()=>{
  const c=core();c.balances.BTC.balance='0.01';
  const r=summarizeVerifiedWalletPortfolio({core:c},{},Date.now());
  assert.equal(r.displayZeroSubtotal,false);
  assert.equal(r.positiveUnpriced,1);
  assert.equal(r.equity,null);
});

test('a valued holding continues to show its actual subtotal',()=>{
  const c=core();c.balances.USDC.balance='25';
  const r=summarizeVerifiedWalletPortfolio({core:c},{},Date.now());
  assert.equal(r.displayZeroSubtotal,false);
  assert.equal(r.equity,25);
  assert.equal(r.valuationAvailable,true);
});
