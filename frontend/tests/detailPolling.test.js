import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {startPolling} from '../src/polling.js';

const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
function clock(){
  let next=0;
  const intervals=new Map(),deadlines=new Map(),listeners=new Set();
  const doc={hidden:false,addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)};
  const timers={setInterval:fn=>{intervals.set(++next,fn);return next;},clearInterval:id=>intervals.delete(id),
    setTimeout:fn=>{deadlines.set(++next,fn);return next;},clearTimeout:id=>deadlines.delete(id)};
  return {doc,timers,intervals,deadlines,listeners,
    tick:()=>[...intervals.values()].forEach(fn=>fn()),
    visible(value){doc.hidden=!value;[...listeners].forEach(fn=>fn());}};
}

test('already loaded detail waits for cadence, but foreground return refreshes immediately',async()=>{
  const c=clock();let calls=0;
  const stop=startPolling(async()=>{calls++;},20000,{...c,immediate:false});
  assert.equal(calls,0);c.tick();await flush();assert.equal(calls,1);
  c.visible(false);c.tick();assert.equal(calls,1);
  c.visible(true);await flush();assert.equal(calls,2);
  stop();assert.equal(c.listeners.size,0);assert.equal(c.intervals.size,0);assert.equal(c.deadlines.size,0);
});

test('deadline aborts the read without overlapping a task that has not settled',async()=>{
  const c=clock(),pending=deferred();let calls=0,signal;
  const stop=startPolling(s=>{calls++;signal=s;return pending.promise;},20000,c);
  [...c.deadlines.values()][0]();
  assert.equal(signal.aborted,true);assert.equal(signal.reason.name,'TimeoutError');
  c.tick();assert.equal(calls,1);
  pending.resolve();await flush();c.tick();assert.equal(calls,2);stop();await flush();
});

test('three independent readers do not share a completion barrier',async()=>{
  const c=clock(),slow=deferred();let status=0,orders=0,fills=0;
  const stops=[startPolling(async()=>{status++;},20000,c),
    startPolling(()=>{orders++;return slow.promise;},20000,c),
    startPolling(async()=>{fills++;},20000,c)];
  await flush();c.tick();await flush();
  assert.deepEqual([status,orders,fills],[2,1,2]);
  stops.forEach(stop=>stop());slow.resolve();await flush();
});

// Exercise the actual effect bodies with hook dependencies supplied explicitly.
// No React renderer, credentials, network, or JSX build is needed for these races.
function effect(file,bindings,index=0){
  const source=readFileSync(new URL('../src/'+file,import.meta.url),'utf8');
  let offset=-1;
  for(let i=0;i<=index;i++)offset=source.indexOf('useEffect(()=>{',offset+1);
  assert.ok(offset>=0);
  const start=offset+'useEffect(()=>{'.length,end=source.indexOf('\n  },[',start);
  assert.ok(end>start);
  return new Function(...Object.keys(bindings),source.slice(start,end))(...Object.values(bindings));
}

test('native journal cancels on hide/unmount and ignores a late parsed response',async()=>{
  const c=clock(),parsed=deferred();let requests=0;const values=[];
  const stop=effect('NativeLiveOrderHistory.jsx',{
    asset:'BTC',enabled:true,userId:'owner-a',getAccessToken:async()=>'test-token',
    API_BASE:'https://example.invalid',document:c.doc,setData:x=>values.push(x),
    validOriginalNativeOrderHistory:()=>true,
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
    fetch:async(_,options)=>{requests++;assert.ok(options.signal);return {ok:true,json:()=>parsed.promise};},
  });
  await flush();assert.equal(requests,1);c.tick();assert.equal(requests,1);
  c.visible(false);stop();parsed.resolve({orders:[{id:'old'}]});await flush();
  assert.deepEqual(values,[null]);assert.equal(c.listeners.size,0);
});

test('budget read begun before an owner mutation cannot overwrite its result',async()=>{
  const c=clock(),response=deferred(),generation={current:0},mutation={current:0};const values=[];
  const stop=effect('LiveBudgetTopup.jsx',{
    asset:'ETH',address:'wallet',enabled:true,userId:'owner-a',generation,mutation,busy:{current:false},
    setState:x=>values.push(x),request:()=>response.promise,startPolling:(fn,ms)=>startPolling(fn,ms,c),
  });
  mutation.current++;response.resolve({asset:'ETH',budget_usd:'old'});await flush();
  assert.deepEqual(values,[null]);stop();
});

test('EVM history remains independent of failed or slow permission reads',async()=>{
  const c=clock(),slow=deferred();let statusCalls=0;const orders=[],fills=[],errors=[];
  const noop=()=>{};
  const stop=effect('EvmLiveOwnerControls.jsx',{
    asset:'ETH',path:'/api/live/evm',allowed:true,t:{failed:'failed'},document:c.doc,
    mutation:{current:0},busyRef:{current:false},
    setPermission:noop,setSession:noop,setCentralStatus:noop,setOrders:x=>orders.push(x),setFills:x=>fills.push(x),
    setBusy:noop,setError:x=>errors.push(x),setOfferedFeeScope:noop,
    validEvmTradePermission:()=>true,validEvmAutoSession:()=>true,validCentralWalletStatus:()=>true,
    validEvmOrderHistory:()=>true,validEvmFinalizedFills:()=>true,
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
    request:async route=>{
      if(route.includes('/order-status/'))return {orders:[]};
      if(route.includes('/verified-fills/'))return {fills:[]};
      statusCalls++;
      if(route.includes('/auto-session/'))return slow.promise;
      throw Error('unavailable');
    },
  });
  await flush();c.tick();await flush();
  assert.equal(statusCalls,3);assert.equal(orders.length,3);assert.equal(fills.length,3);
  slow.resolve({});await flush();assert.equal(errors.at(-1),'failed');
  stop();assert.equal(c.listeners.size,0);
});

test('PAPER active-session poll rejects pre-mutation results and never starts immediately',async()=>{
  const c=clock(),response=deferred(),mutationRef={current:0};const values=[];
  const stop=effect('ExtraCoinPaperControl.jsx',{
    asset:'ARB',enabled:true,data:{status:'ACTIVE'},busyRef:{current:false},mutationRef,
    document:c.doc,fetchOne:()=>response.promise,setData:x=>values.push(x),setFailed:()=>{},
    startPolling:(fn,ms,options)=>startPolling(fn,ms,{...c,...options}),
  },1);
  assert.equal(c.deadlines.size,0);c.tick();mutationRef.current++;
  response.resolve({status:'ACTIVE'});await flush();assert.deepEqual(values,[]);stop();
});

test('PAPER home aborts before fetch when token arrives after account cleanup',async()=>{
  const c=clock(),token=deferred();let requests=0;const values=[];
  const stop=effect('useAllPaperHomeTrades.js',{
    paperVisible:true,homeVisible:true,ready:true,authenticated:true,did:'owner-a',assetScope:'ETH',
    HOME_PAPER_COINS:['ETH'],API_BASE:'https://example.invalid',document:c.doc,
    getAccessToken:()=>token.promise,setState:x=>values.push(x),fetch:()=>{requests++;},
    startPolling:(fn,ms)=>startPolling(fn,ms,c),validHomePaperFeed:()=>true,
  });
  stop();token.resolve('old-token');await flush();
  assert.equal(requests,0);assert.equal(values.length,2);
});

test('wrapped session resumes without reloading editable settings',async()=>{
  const c=clock();let settingsReads=0,sessionReads=0;const settings=[];
  const stop=effect('WrappedSpotOwnerControls.jsx',{
    asset:'BTC',address:'wallet',userId:'owner-a',enabled:true,
    generation:{current:0},mutation:{current:0},busyRef:{current:false},document:c.doc,
    setOriginal:()=>{},setSettings:x=>settings.push(x),setError:()=>{},setSession:()=>{},setBusy:()=>{},
    setTimeout:c.timers.setTimeout,clearTimeout:c.timers.clearTimeout,
    validWrappedLiveSession:()=>true,request:async()=>{sessionReads++;return {status:'PAUSED'};},
    readWrappedOwnerSettings:async()=>{settingsReads++;return {settings:{budget:'100'}};},
    startPolling:(fn,ms)=>startPolling(fn,ms,c),
  });
  await flush();c.visible(false);c.visible(true);await flush();
  assert.equal(settingsReads,1);assert.equal(sessionReads,2);
  assert.deepEqual(settings,[null,{budget:'100'}]);stop();
  assert.equal(c.deadlines.size,0);
});

test('native journal timeout clears unverified data and next cadence recovers',async()=>{
  const c=clock();let requests=0;const values=[];
  const stop=effect('NativeLiveOrderHistory.jsx',{
    asset:'BTC',enabled:true,userId:'owner-a',getAccessToken:async()=>'test-token',
    API_BASE:'https://example.invalid',document:c.doc,setData:x=>values.push(x),
    validOriginalNativeOrderHistory:()=>true,startPolling:(fn,ms)=>startPolling(fn,ms,c),
    fetch:async(_,options)=>{
      if(++requests===1)return new Promise((_,reject)=>options.signal.addEventListener('abort',()=>reject(options.signal.reason)));
      return {ok:true,json:async()=>({orders:[]})};
    },
  });
  await flush();[...c.deadlines.values()][0]();await flush();
  assert.deepEqual(values,[null,null]);c.tick();await flush();
  assert.deepEqual(values.at(-1),{orders:[]});stop();
});
