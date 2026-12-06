import test from 'node:test';
import assert from 'node:assert/strict';
import {readMarketHistory,saveMarketHistory,mergeMarketHistory,CHART_WINDOWS,readChartPeriod,saveChartPeriod,hasDayHistory} from '../src/marketHistoryCache.js';
import {readLiveEquity,saveLiveEquity,mergeLiveEquity,livePortfolioSparkline} from '../src/livePortfolioHistory.js';
import {readObservedPaperEquity,saveObservedPaperEquity,appendObservedPaperEquity,paperSparkline} from '../src/paperPortfolio.js';
const now=Date.UTC(2026,11,6,16),sec=now/1000;
const store=()=>{const m=new Map();return {getItem:k=>m.get(k),setItem:(k,v)=>m.set(k,v)};};
const price=(timestamp,price_usdt=50)=>({timestamp,price_usdt});

test('market reload retains earlier history when restarted backend returns a shorter tail',()=>{
  const storage=store(),original=[price(sec-1800),price(sec-600,51)];
  assert.ok(saveMarketHistory('BTC',original,storage,now));
  const restored=readMarketHistory('BTC',storage,now+1000);
  const merged=mergeMarketHistory(restored,[price(sec,52)],now+1000);
  assert.deepEqual(merged,[...original,price(sec,52)]);
  assert.deepEqual(mergeMarketHistory(merged,[],now+1000),merged);
  assert.deepEqual(readMarketHistory('ETH',storage,now),[]);
});

test('chart cache rejects malformed future and expired prices and keeps latest second',()=>{
  assert.deepEqual(mergeMarketHistory([], [price(sec-86401),price(sec+1),price(sec,0),price(sec,true),price(sec-.9,10),price(sec-.2,11)],now),[price(sec-.2,11)]);
  assert.deepEqual(readMarketHistory('BTC',{getItem:()=>'{broken'},now),[]);
  assert.equal(saveMarketHistory('UNKNOWN',[price(sec)],store(),now),false);
});

test('LIVE late server history cannot overwrite a newer local observation after reload',()=>{
  const storage=store(),owner='did:privy:charts';
  const points=[{at:now-1800000,value:10,coverage:'ETH:full'}, {at:now-1000,value:12,coverage:'ETH:full'}];
  saveLiveEquity(owner,points,storage);
  const restored=readLiveEquity(owner,storage,now);
  const merged=mergeLiveEquity(restored,[{at:now-2000,value:11,coverage:'ETH:full'}],now);
  assert.deepEqual(merged,points);
  assert.equal(livePortfolioSparkline(merged).count,2);
  assert.deepEqual(readLiveEquity('did:privy:other',storage,now),[]);
});

test('PAPER chart retains observations across an update longer than fifteen minutes',()=>{
  const storage=store(),owner='did:privy:charts';
  const original=[{at:now-3600000,value:100,capital:100},{at:now-1800000,value:102,capital:100}];
  saveObservedPaperEquity(owner,'ALL',original,storage);
  const restored=readObservedPaperEquity(owner,'ALL',storage,now);
  const appended=appendObservedPaperEquity(restored,{mode:'PAPER',valuationAvailable:true,equity:101,startingCapital:100},now);
  assert.equal(paperSparkline(appended,{allowSingle:true}).count,3);
  assert.deepEqual(appended.slice(0,2),original);
  assert.deepEqual(readObservedPaperEquity('did:privy:other','ALL',storage,now),[]);
});

test('24h history survives dense recent ticks and period selection survives reload',()=>{
  const storage=store(),points=[];
  for(let ago=86400;ago>=0;ago--)points.push(price(sec-ago,50+ago/86400));
  const merged=mergeMarketHistory([],points,now);
  assert.ok(merged.length<=7201);
  assert.ok(hasDayHistory(merged));
  assert.equal(CHART_WINDOWS.d1,86400);
  assert.ok(saveChartPeriod('d1',storage));
  assert.equal(readChartPeriod(storage),'d1');
  assert.equal(saveChartPeriod('unknown',storage),false);
  assert.equal(hasDayHistory([price(sec-900),price(sec)]),false);
});
