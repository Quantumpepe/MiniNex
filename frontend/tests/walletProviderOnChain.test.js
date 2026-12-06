import test from 'node:test';
import assert from 'node:assert/strict';
import {walletProviderOnChain} from '../src/walletProviderOnChain.js';

function fixture(initial,afterSwitch){
  let chain=initial,gets=0,switches=0,reads=0;
  const provider={request:async({method})=>{
    assert.equal(method,'eth_chainId'); // No signing or sending during network preparation.
    reads++;
    return switches?afterSwitch({chain,reads,switches}):chain;
  }};
  const wallet={getEthereumProvider:async()=>{gets++;return provider;},switchChain:async id=>{switches++;chain=id;}};
  return {provider,wallet,counts:()=>({gets,switches,reads})};
}
const fast={timeoutMs:25,pollMs:1};
for(const chain of [1,56,137,43114]){
  test('waits for delayed chain '+chain+' on the original provider',async()=>{
    const f=fixture('0x999',({reads})=>reads<4?'0x999':'0x'+chain.toString(16));
    assert.equal(await walletProviderOnChain(f.wallet,chain,()=>true,fast),f.provider);
    assert.deepEqual(f.counts(),{gets:1,switches:1,reads:4});
  });
}
test('already correct network requires no switch or delay',async()=>{
  const f=fixture('0x89');
  assert.equal(await walletProviderOnChain(f.wallet,137),f.provider);
  assert.deepEqual(f.counts(),{gets:1,switches:0,reads:1});
});
test('wrong network fails closed after bounded wait',async()=>{
  const f=fixture('0x1',()=> '0x1');
  await assert.rejects(walletProviderOnChain(f.wallet,137,()=>true,fast),/WRONG_NETWORK/);
  assert.equal(f.counts().switches,1);
});
test('a hung chain read after switching also times out',async()=>{
  const f=fixture('0x1',()=>new Promise(()=>{}));
  await assert.rejects(walletProviderOnChain(f.wallet,137,()=>true,fast),/WRONG_NETWORK/);
});
test('user rejection propagates without retry',async()=>{
  const f=fixture('0x1');let calls=0;
  f.wallet.switchChain=async()=>{calls++;throw Object.assign(Error('Rejected'),{code:4001});};
  await assert.rejects(walletProviderOnChain(f.wallet,137),{code:4001});
  assert.equal(calls,1);
});
test('leaving the screen while switching prevents provider use',async()=>{
  const f=fixture('0x1',()=> '0x89');let current=true;
  f.wallet.switchChain=async()=>{current=false;};
  await assert.rejects(walletProviderOnChain(f.wallet,137,()=>current),/WRONG_WALLET/);
  assert.equal(f.counts().reads,1);
});
test('RPC failures are not hidden or retried',async()=>{
  const f=fixture('0x1',()=>{throw Error('RPC offline');});
  await assert.rejects(walletProviderOnChain(f.wallet,137,()=>true,fast),/RPC offline/);
  assert.equal(f.counts().reads,2);
});
