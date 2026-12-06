import test from 'node:test';
import assert from 'node:assert/strict';
import {parseLiveHomeHistory,LIVE_HOME_ASSETS} from '../src/liveHomeHistory.js';
import {startPolling} from '../src/polling.js';

const report=asset=>({asset,mode:'FINALIZED_EVM_REAL_FILLS_ONLY',includes_simulation:false,
  wallet_signing_authorized:false,history_truncated:false,fills:[]});
const source=asset=>({asset,kind:'evm',status:'ready',report:report(asset)});
const envelope=(scope,sources)=>({scope,sources,mode:'OWNER_LIVE_HOME_HISTORY_ONLY',includes_simulation:false});

test('native partial failure cannot masquerade as complete history',()=>{
  const result=parseLiveHomeHistory(envelope('BTC',[source('BTC'),
    {asset:'BTC',kind:'native',status:'error',report:null}]),'BTC');
  assert.equal(result.status,'partial');
});
test('missing, duplicate, foreign and PAPER sources are not accepted as complete',()=>{
  assert.equal(parseLiveHomeHistory(envelope('ALL',LIVE_HOME_ASSETS.map(source)),'ALL').status,'partial');
  assert.throws(()=>parseLiveHomeHistory(envelope('ETH',[source('ETH'),source('ETH')]),'ETH'));
  assert.throws(()=>parseLiveHomeHistory(envelope('ETH',[source('BTC')]),'ETH'));
  const s=source('ETH');s.report.includes_simulation=true;
  assert.equal(parseLiveHomeHistory(envelope('ETH',[s]),'ETH').status,'error');
});
test('valid rows sort deterministically, deduplicate and preserve honest truncation',()=>{
  const s=source('ETH');s.report.history_truncated=true;
  const row=(tx,at)=>({asset:'ETH',side:'BUY',stable:'USDC',onchain_finalized:true,
    spent_asset:'USDC',received_asset:'ETH',spent_amount:'20',received_amount:'0.01',
    tx_hash:tx,created_at:at});
  s.report.fills=[row('a','2026-12-01T00:00:00Z'),row('b','2026-12-02T00:00:00Z'),row('a','2026-12-01T00:00:00Z')];
  const result=parseLiveHomeHistory(envelope('ETH',[s]),'ETH');
  assert.deepEqual(result.trades.map(r=>r.id),['ETH:b','ETH:a']);
  assert.equal(result.truncated,true);
  assert.equal(result.trades[0].realized_net_profit,null);
});
test('polling avoids overlap, aborts hidden work, resumes and cleans up',async()=>{
  let visibility,interval,deadline,resolve,calls=0,signal;
  const doc={hidden:false,addEventListener:(name,fn)=>visibility=fn,
    removeEventListener:()=>visibility=null};
  const timers={setInterval:fn=>(interval=fn,1),clearInterval:()=>interval=null,
    setTimeout:fn=>(deadline=fn,2),clearTimeout:()=>deadline=null};
  const stop=startPolling(s=>{calls++;signal=s;return new Promise(r=>resolve=r);},15,{doc,timers});
  interval();interval();assert.equal(calls,1);
  doc.hidden=true;visibility();assert.equal(signal.aborted,true);
  doc.hidden=false;visibility();assert.equal(calls,1);
  resolve();await Promise.resolve();await Promise.resolve();assert.equal(calls,2);
  deadline();assert.equal(signal.aborted,true);
  stop();assert.equal(visibility,null);assert.equal(interval,null);
  resolve();await Promise.resolve();assert.equal(calls,2);
});
test('hidden initial views make no request',()=>{
  let called=false;
  const stop=startPolling(()=>called=true,1000,{doc:{hidden:true,addEventListener(){},removeEventListener(){}}});
  stop();assert.equal(called,false);
});
