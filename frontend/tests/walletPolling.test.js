import test from 'node:test';
import assert from 'node:assert/strict';
import {startPolling} from '../src/polling.js';
import {clock,deferred,effect,flush} from './helpers/pollingHarness.js';

test('transfer bursts queue one follow-up; focus and cadence never overlap',async()=>{
  const c=clock(),first=deferred();let calls=0;
  const stop=startPolling(()=>{calls++;return calls===1?first.promise:Promise.resolve();},15,c);
  for(let i=0;i<20;i++){void stop.refresh();void stop.refresh({queue:false});c.tick();}
  assert.equal(calls,1);first.resolve();await flush();assert.equal(calls,2);
  stop();await stop.refresh();assert.equal(calls,2);
});

test('navigation preserves current wallet read but defers new reads until visible',async()=>{
  const c=clock(),first=deferred();let visible=true,calls=0,signal;
  const stop=startPolling(s=>{signal=s;calls++;return first.promise;},20,{...c,enabled:()=>visible});
  visible=false;c.tick();void stop.refresh();assert.equal(calls,1);assert.equal(signal.aborted,false);
  first.resolve();await flush();c.tick();assert.equal(calls,1);
  visible=true;await stop.refresh({queue:false});assert.equal(calls,2);stop();
});

test('focus does not schedule an extra read behind one already running',async()=>{
  const c=clock(),first=deferred();let calls=0;
  const stop=startPolling(()=>{calls++;return first.promise;},20,c);
  void stop.refresh({queue:false});first.resolve();await flush();assert.equal(calls,1);stop();
});

for(const [index,validate,setValue,setStatus] of [
  [2,'validateWalletBalanceResponse','setBalances','setStatus'],
  [3,'validateMulticoinBalanceResponse','setEvmBalances','setEvmStatus'],
  [4,'validNativeBalanceResponse','setNativeBalances','setNativeStatus'],
])test('wallet source '+index+' cancels and rejects late results after account cleanup',async()=>{
  const c=clock(),parsed=deferred(),readers={current:new Set()},values=[];let requests=0,signal;
  const stop=effect('WalletBalances.jsx',{
    userId:'owner-a',getAccessToken:async()=>'test-token',readers,document:c.doc,API_BASE:'https://example.invalid',
    [validate]:()=>true,[setValue]:x=>values.push(x),[setStatus]:()=>{},setWrappedBalances:()=>{},
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
    fetch:async(_,options)=>{requests++;signal=options.signal;return {ok:true,json:()=>parsed.promise};},
  },index);
  await flush();c.tick();assert.equal(requests,1);stop();assert.equal(signal.aborted,true);
  parsed.resolve({balances:{},assets:{}});await flush();assert.deepEqual(values,[]);
  assert.equal(readers.current.size,0);
});

test('wallet snapshot cannot publish previous account holdings before reset effect',()=>{
  const snapshots=[];
  effect('WalletBalances.jsx',{owned:false,onSnapshot:x=>snapshots.push(x)},5);
  assert.deepEqual(snapshots,[{}]);
});

test('PAPER availability failure recovers on next cycle without a second initial poll',async()=>{
  const c=clock();let attempts=0,reads=0;const ready=[];
  const stop=effect('AssetPaperControl.jsx',{
    enabled:true,mutation:{current:0},busyRef:{current:false},document:c.doc,API_BASE:'https://example.invalid',
    setReady:x=>ready.push(x),setSession:()=>{},setLoadedAt:()=>{},setFailed:()=>{},
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
    fetch:async()=>{if(++attempts===1)throw Error('offline');return {ok:true,json:async()=>({paper_available:true})};},
    refresh:async()=>{reads++;return {status:'ACTIVE'};},
  });
  await flush();assert.equal(reads,0);c.tick();await flush();
  assert.equal(reads,1);assert.equal(ready.at(-1),true);stop();
});

test('legacy PAPER waits for both reads and rejects an answer predating a command',async()=>{
  const c=clock(),slow=deferred(),mutation={current:0};const values=[];let reads=0;
  const stop=effect('UserPaperSessions.jsx',{
    ready:true,authenticated:true,paperAvailable:true,did:'owner-a',ASSETS:['BTC','ETH'],empty:{},
    mutation,busyRef:{current:false},document:c.doc,setData:x=>values.push(x),setDataDid:()=>{},setStatus:()=>{},
    fetchOne:async coin=>{reads++;if(coin==='BTC')throw Error('offline');return slow.promise;},
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
  });
  await flush();c.tick();assert.equal(reads,2);mutation.current++;
  slow.resolve({status:'ACTIVE'});await flush();assert.equal(values.length,1);stop();
});

test('portfolio history cannot merge a response after unmount',async()=>{
  const c=clock(),parsed=deferred();const values=[];
  const stop=effect('useWalletPortfolioHome.js',{
    ready:true,authenticated:true,did:'did:privy:a',visible:true,tokenRef:{current:async()=>'token'},
    API_BASE:'https://example.invalid',document:c.doc,window:c.doc,
    fetch:async()=>({ok:true,json:()=>parsed.promise}),setSamples:x=>values.push(x),
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
  });
  await flush();stop();parsed.resolve({mode:'LIVE_WALLET_HISTORY',currency:'USD',points:[]});await flush();
  assert.deepEqual(values,[]);
});

test('FX read pauses while hidden and resumes without changing currency selection',async()=>{
  const c=clock();let requests=0,rateUpdates=0;
  c.doc.hidden=true;
  const stop=effect('useDisplayCurrency.js',{
    document:c.doc,API_BASE:'https://example.invalid',setReference:()=>{},setFailed:()=>{},
    setDisplayRates:()=>{rateUpdates++;return true;},
    fetch:async()=>{requests++;return {ok:true,json:async()=>({})};},
    startPolling:(fn,ms,options)=>startPolling(fn,ms,{...c,...options}),
  });
  assert.equal(requests,0);c.visible(true);await flush();
  assert.equal(requests,1);assert.equal(rateUpdates,1);stop();
});
