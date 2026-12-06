import test from 'node:test';
import assert from 'node:assert/strict';
import {walletValueDisplay} from '../src/walletValueDisplay.js';
test('complete empty and funded wallets display their values',()=>{
  for(const equity of [0,123.45]) assert.deepEqual(walletValueDisplay({valuationAvailable:true,incomplete:false,equity},'ready','de'),{value:equity,message:''});
});
test('incomplete zero and positive balances never masquerade as totals',()=>{
  for(const equity of [0,25,null]) {
    const display=walletValueDisplay({valuationAvailable:true,incomplete:true,equity},'partial','de');
    assert.equal(display.value,null);
    assert.equal(display.message,'Guthaben derzeit nicht vollständig abrufbar');
  }
});
test('initial reads show loading, not zero',()=>{
  assert.deepEqual(walletValueDisplay(null,'loading','de'),{value:null,message:'Guthaben wird geladen'});
});
test('previous complete value is explicitly marked as last known',()=>{
  assert.deepEqual(walletValueDisplay({valuationAvailable:true,incomplete:false,equity:42,cached:true,missingCoverage:'ETH'},'partial','de'),{value:42,message:'Letzter bekannter Stand'});
});

import {summarizeVerifiedWalletPortfolio} from '../src/walletPortfolio.js';
import {EVM_BALANCE_ASSETS,EVM_BALANCE_NETWORKS,EVM_BALANCE_CHAIN_IDS,WRAPPED_EVM_ASSETS} from '../src/multicoinBalanceValidation.js';
import {NATIVE_COINS,NATIVE_NETWORKS} from '../src/nativeBalanceValidation.js';
function emptySources() {
  const flags={wallet_ownership_verified:true,wallet_funds_used_for_paper:false,real_trading_enabled:false,execution_available:false};
  return {
    core:{...flags,mode:'VERIFIED_READ_ONLY',automatic_signing_enabled:false,pricing:'NATIVE_UNITS_ONLY',wallets:{},balances:Object.fromEntries(['BTC','ETH','USDC','USDT'].map(asset=>[asset,{network:asset==='BTC'?'bitcoin-mainnet':'ethereum-mainnet',status:'verified',balance:'0'}]))},
    evm:{...flags,mode:'REAL_MAINNET_BALANCES_READ_ONLY',asset_order:EVM_BALANCE_ASSETS,
      assets:Object.fromEntries(EVM_BALANCE_ASSETS.map(asset=>[asset,{asset,network:EVM_BALANCE_NETWORKS[asset],chain_id:EVM_BALANCE_CHAIN_IDS[asset],decimals:18,native:!['LINK','QNT','UNI','ARB'].includes(asset),wallet_funds_used_for_paper:false,status:'verified',balance:'0'}])),
      wrapped_assets:Object.fromEntries(Object.entries(WRAPPED_EVM_ASSETS).map(([asset,v])=>[asset,{asset,underlying:v.underlying,network:v.network,chain_id:v.chainId,contract:v.contract,decimals:18,native:false,wallet_funds_used_for_paper:false,status:'verified',balance:'0'}]))},
    native:{...flags,mode:'NATIVE_MAINNET_BALANCES_READ_ONLY',asset_order:NATIVE_COINS,assets:Object.fromEntries(NATIVE_COINS.map(asset=>[asset,{asset,network:NATIVE_NETWORKS[asset],native:true,wallet_funds_used_for_paper:false,status:'wallet_missing',balance:null}]))},
  };
}
test('all wallet sources verified empty need no prices to show zero',()=>{
  const summary=summarizeVerifiedWalletPortfolio(emptySources(),{},Date.now());
  assert.equal(summary.incomplete,false);
  assert.equal(walletValueDisplay(summary,'ready').value,0);
});
test('each unavailable native or wrapped EVM read prevents a false empty total',()=>{
  const selectors=[['core','balances','BTC'],['core','balances','ETH'],['core','balances','USDC'],['core','balances','USDT'],...EVM_BALANCE_ASSETS.map(a=>['evm','assets',a]),...Object.keys(WRAPPED_EVM_ASSETS).map(a=>['evm','wrapped_assets',a]),...['SOL','XRP','TRX'].map(a=>['native','assets',a])];
  for(const [source,group,asset] of selectors) {
    const sources=emptySources();Object.assign(sources[source][group][asset],{status:'unavailable',balance:null});
    const summary=summarizeVerifiedWalletPortfolio(sources,{},Date.now());
    assert.equal(summary.incomplete,true,asset);
    assert.equal(walletValueDisplay(summary,'ready').value,null,asset);
  }
});
test('verified funded wallet displays quantities and full valuation',()=>{
  const sources=emptySources();sources.core.balances.USDC.balance='25';sources.evm.wrapped_assets.WPOL.balance='10';
  const now=Date.now();const summary=summarizeVerifiedWalletPortfolio(sources,{POL:{market_data_valid:true,price_usdt:'0.2'}},now,now);
  assert.equal(walletValueDisplay(summary,'ready').value,27);
  assert.deepEqual(summary.holdings.map(h=>[h.asset,h.balance]),[['USDC','25'],['POL','10']]);
});

test('missing market price preserves verified quantity without inventing a value',()=>{
  const sources=emptySources();sources.core.balances.ETH.balance='1.2345';
  const summary=summarizeVerifiedWalletPortfolio(sources,{},Date.now());
  assert.deepEqual(summary.holdings,[{asset:'ETH',balance:'1.2345',value:null}]);
  assert.equal(summary.incomplete,true);
  assert.equal(walletValueDisplay(summary,'ready').value,null);
});
