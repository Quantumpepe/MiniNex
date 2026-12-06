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
