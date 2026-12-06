// Historical chart data only. Never a source for LIVE prices or execution.
import {COINS} from './coins.js';
const ASSETS=new Set(COINS.map(c=>c.symbol));
const AGE=24*60*60,MAX=7201;
const key=asset=>ASSETS.has(asset)?'mininex:market-history:v1:'+asset:null;
export function mergeMarketHistory(previous,incoming,now=Date.now()) {
  const buckets=new Map();
  for(const p of [...(Array.isArray(previous)?previous:[]),...(Array.isArray(incoming)?incoming:[])]) {
    if(typeof p?.timestamp!=='number'||!Number.isFinite(p.timestamp)||p.timestamp>now/1000||p.timestamp<now/1000-AGE||
       !['number','string'].includes(typeof p.price_usdt)||!Number.isFinite(Number(p.price_usdt))||Number(p.price_usdt)<=0)continue;
    const width=p.timestamp<now/1000-3600?60:1;
    const bucket=width+':'+Math.floor(p.timestamp/width),old=buckets.get(bucket);
    if(!old||p.timestamp>=old.timestamp)buckets.set(bucket,{timestamp:p.timestamp,price_usdt:Number(p.price_usdt)});
  }
  return [...buckets.values()].sort((a,b)=>a.timestamp-b.timestamp).slice(-MAX);
}
export function readMarketHistory(asset,storage,now=Date.now()) {
  try {
    const k=key(asset);if(!k)return [];
    const raw=(storage??window.localStorage).getItem(k);
    if(typeof raw!=='string'||raw.length>1000000)return [];
    const data=JSON.parse(raw);
    return data?.version===1&&data.asset===asset?mergeMarketHistory([],data.points,now):[];
  }catch{return [];}
}
export function saveMarketHistory(asset,points,storage,now=Date.now()) {
  try {
    const k=key(asset);if(!k)return false;
    const retained=mergeMarketHistory([],points,now);if(!retained.length)return false;
    (storage??window.localStorage).setItem(k,JSON.stringify({version:1,asset,points:retained}));return true;
  }catch{return false;}
}

export const CHART_WINDOWS=Object.freeze({m15:900,h1:3600,d1:86400});
export function readChartPeriod(storage) {
  try {const value=(storage??window.localStorage).getItem('mininex:chart-period:v1');return Object.hasOwn(CHART_WINDOWS,value)?value:'m15';}catch{return 'm15';}
}
export function saveChartPeriod(period,storage) {
  try {if(!Object.hasOwn(CHART_WINDOWS,period))return false;(storage??window.localStorage).setItem('mininex:chart-period:v1',period);return true;}catch{return false;}
}
export function hasDayHistory(points) {
  return Array.isArray(points)&&points.length>1&&points.at(-1).timestamp-points[0].timestamp>=23*3600;
}
