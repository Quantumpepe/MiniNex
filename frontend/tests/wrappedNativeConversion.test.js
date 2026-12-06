import test from 'node:test';
import assert from 'node:assert/strict';
import {WRAPPED_EVM_ASSETS} from '../src/multicoinBalanceValidation.js';
import {conversionPair,conversionTransaction,checkConversion,conversionKey,readConversion,writeConversion,
  submitConversion,verifyConversionReceipt,nativeUnitsDisplay,wrappedFor} from '../src/wrappedNativeConversion.js';
const wallet='0x'+'12'.repeat(20),hash='0x'+'34'.repeat(32),blockHash='0x'+'56'.repeat(32);
const unit=10n**18n;
const hex=n=>'0x'+n.toString(16),word=n=>'0x'+n.toString(16).padStart(64,'0');
const context=symbol=>({userId:'did:privy:test',symbol,wallet});
const storage=()=>{const m=new Map();return {getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)};};
function provider(symbol,overrides={}){
  const spec=WRAPPED_EVM_ASSETS[symbol],calls=[];
  return {calls,request:async q=>{calls.push(q);
    if(q.method in overrides)return typeof overrides[q.method]==='function'?overrides[q.method](q):overrides[q.method];
    return {eth_chainId:hex(BigInt(spec.chainId)),eth_accounts:[wallet],eth_call:word(25n*unit),
      eth_getBalance:hex(unit),eth_getTransactionCount:'0x1',eth_estimateGas:'0xc350',eth_gasPrice:'0x3b9aca00',eth_sendTransaction:hash}[q.method];
  }};
}
for(const symbol of Object.keys(WRAPPED_EVM_ASSETS)){
  test(symbol+' unwraps only to its own native coin, with exact units and no router approval',async()=>{
    const spec=WRAPPED_EVM_ASSETS[symbol],p=provider(symbol),s=storage();
    assert.equal(wrappedFor(spec.underlying),symbol);
    assert.equal(conversionPair(symbol,spec.underlying).chainId,spec.chainId);
    assert.equal(conversionPair(symbol,'USDC'),null);
    const preview=await checkConversion(p,{symbol,wallet,amount:'25'});
    assert.equal(p.calls.some(c=>c.method==='eth_sendTransaction'),false);
    assert.equal(preview.tx.to,spec.contract);
    const record=await submitConversion(p,s,context(symbol),'25');
    assert.equal(record.tx.value,'0x0');
    assert.equal(record.tx.data,'0x2e1a7d4d'+(25n*unit).toString(16).padStart(64,'0'));
    assert.equal(readConversion(s,context(symbol)).hash,hash);
    await assert.rejects(submitConversion(p,s,context(symbol),'25'),/PENDING_TRANSACTION/);
    assert.equal(p.calls.filter(c=>c.method==='eth_sendTransaction').length,1);
  });
}
test('amount validation preserves the last decimal and rejects invalid values and unsupported tokens',()=>{
  assert.equal(nativeUnitsDisplay(25000000000000000001n),'25.000000000000000001');
  assert.match(conversionTransaction('WPOL',wallet,'0.000000000000000001').data,/0001$/);
  for(const amount of ['0','-1','NaN','1e2','1.0000000000000000001','1,2'])assert.throws(()=>conversionTransaction('WPOL',wallet,amount));
  assert.throws(()=>conversionTransaction('WBTC',wallet,'1'));
});
test('wrong network, account, insufficient balance/gas and pending nonce never send',async()=>{
  for(const override of [{eth_chainId:'0x1'},{eth_accounts:['0x'+'99'.repeat(20)]},
    {eth_call:word(24n*unit)},{eth_call:'0x0'}, {eth_getBalance:'0x0'},
    {eth_getTransactionCount:q=>q.params[1]==='pending'?'0x2':'0x1'}]){
    const p=provider('WPOL',override);
    await assert.rejects(submitConversion(p,storage(),context('WPOL'),'25'));
    assert.equal(p.calls.some(c=>c.method==='eth_sendTransaction'),false);
  }
});
test('storage failure prevents signing; unknown send survives restart and never retries',async()=>{
  const p=provider('WPOL'),bad={getItem:()=>null,setItem:()=>{throw Error('disk full')}};
  await assert.rejects(submitConversion(p,bad,context('WPOL'),'25'),/disk full/);
  assert.equal(p.calls.some(c=>c.method==='eth_sendTransaction'),false);
  const s=storage(),unknown=provider('WPOL',{eth_sendTransaction:()=>{throw Error('connection lost')}});
  await assert.rejects(submitConversion(unknown,s,context('WPOL'),'25'),/connection lost/);
  assert.equal(readConversion(s,context('WPOL')).state,'submitting');
  await assert.rejects(submitConversion(unknown,s,context('WPOL'),'25'),/PENDING_TRANSACTION/);
  assert.equal(unknown.calls.filter(c=>c.method==='eth_sendTransaction').length,1);
});
test('leaving the form while checks run never opens a signing request',async()=>{
  const p=provider('WPOL');
  await assert.rejects(submitConversion(p,storage(),context('WPOL'),'25',()=>false),/CONTEXT_CHANGED/);
  assert.equal(p.calls.some(c=>c.method==='eth_sendTransaction'),false);
});
test('explicit rejection unlocks; corrupted and foreign records cannot silently reset a send lock',async()=>{
  const s=storage(),p=provider('WPOL',{eth_sendTransaction:()=>{throw Object.assign(Error('no'),{code:4001})}});
  await assert.rejects(submitConversion(p,s,context('WPOL'),'25'));
  assert.equal(readConversion(s,context('WPOL')),null);
  s.setItem(conversionKey(context('WPOL')),'broken');
  assert.throws(()=>readConversion(s,context('WPOL')));
  assert.equal(readConversion(s,{...context('WPOL'),userId:'did:privy:other'}),null);
});
function mined(symbol){
  const c=context(symbol),tx=conversionTransaction(symbol,wallet,'25'),spec=WRAPPED_EVM_ASSETS[symbol];
  const record={...c,amount:'25',tx,state:'submitted',hash};
  const receipt={transactionHash:hash,from:wallet,to:spec.contract,blockHash,blockNumber:'0x100',status:'0x1',
    logs:[{address:spec.contract,topics:['0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65','0x'+wallet.slice(2).padStart(64,'0')],data:word(25n*unit)}]};
  const onchain={...tx,input:tx.data,chainId:hex(BigInt(spec.chainId)),hash};
  return {record,receipt,onchain};
}
for(const symbol of Object.keys(WRAPPED_EVM_ASSETS))test(symbol+' confirms exact canonical withdrawal and rejects changed transaction/event',async()=>{
  const {record,receipt,onchain}=mined(symbol);
  const make=(r=receipt,t=onchain,b={hash:blockHash})=>provider(symbol,{eth_getTransactionReceipt:r,eth_getTransactionByHash:t,eth_getBlockByNumber:b});
  assert.deepEqual(await verifyConversionReceipt(make(),record),{reverted:false});
  assert.deepEqual(await verifyConversionReceipt(make({...receipt,status:'0x0',logs:[]}),record),{reverted:true});
  assert.equal(await verifyConversionReceipt(make(null),record),null);
  assert.equal(await verifyConversionReceipt(make(receipt,onchain,{hash:'0x'+'ab'.repeat(32)}),record),null);
  await assert.rejects(verifyConversionReceipt(make(receipt,{...onchain,input:'0x'}),record));
  await assert.rejects(verifyConversionReceipt(make({...receipt,logs:[]}),record));
  await assert.rejects(verifyConversionReceipt(make({...receipt,logs:[{...receipt.logs[0],data:word(24n*unit)}]}),record));
  const s=storage();writeConversion(s,record);const saved=readConversion(s,context(symbol));
  assert.deepEqual(await verifyConversionReceipt(make(),saved),{reverted:false});
});
