/** Private local observations, not a reconstructed market chart.
 * Only aggregate USD values are stored; no addresses or coin balances.
 * Identity and mode are distinct from PAPER storage.
 */
const PREFIX='mininex:live-equity:v2:';
const DAY=24*60*60*1000, AGE=7*DAY, BUCKET=30000, ARCHIVE_BUCKET=5*60*1000;
// Keep recent observations at full resolution, compact older days without
// changing their observed value or timestamp. No calendar-day reset.
function retain(points,now){
  const kept=[];
  for(const p of points){
    if(!valid(p,now))continue;
    const last=kept.at(-1);
    if(last&&p.at<=last.at)continue;
    const bucket=p.at<now-AGE?DAY:ARCHIVE_BUCKET;
    if(kept.length>1&&last&&p.at<=now-DAY&&Math.floor(last.at/bucket)===Math.floor(p.at/bucket))kept[kept.length-1]=p;
    else kept.push(p);
  }
  return kept;
}
const key=did=>typeof did==='string'&&did.startsWith('did:privy:')&&did.length<=256
  ?PREFIX+encodeURIComponent(did):null;
const valid=(p,now)=>p&&Number.isSafeInteger(p.at)&&p.at<=now&&p.at>=0&&
  typeof p.value==='number'&&Number.isFinite(p.value)&&p.value>=0&&
  typeof p.coverage==='string'&&p.coverage.length>0&&p.coverage.length<=512;
export function readLiveEquity(did,storage,now=Date.now()){
  try{
    const k=key(did),store=storage??window.localStorage;
    if(!k)return [];
    const raw=store.getItem(k);
    if(typeof raw!=='string'||raw.length>2000000)return [];
    const record=JSON.parse(raw);
    if(record?.version!==2||!Array.isArray(record.points))return [];
    let last=-Infinity;
    return retain(record.points.filter(p=>{
      if(!valid(p,now)||p.at<=last)return false;
      last=p.at;return true;
    }).map(({at,value,coverage})=>({at,value,coverage})),now);
  }catch{return [];}
}
export function appendLiveEquity(points,summary,now=Date.now()){
  if(summary?.mode!=='LIVE_WALLET'||summary.valuationAvailable!==true||
     typeof summary.coverage!=='string'||!summary.coverage||summary.coverage.length>512||
     !Number.isSafeInteger(now)||
     typeof summary.observedEquityUsd!=='number'||!Number.isFinite(summary.observedEquityUsd)||
     summary.observedEquityUsd<0)return points;
  const next=retain(points,now);
  const sample={at:now,value:summary.observedEquityUsd,coverage:summary.coverage};
  const last=next.at(-1);
  if(last&&last.at>=now)return next;
  if(last&&Math.floor(last.at/BUCKET)===Math.floor(now/BUCKET))
    return [...next.slice(0,-1),sample];
  return [...next,sample];
}
// Merge durable backend observations into the same user-scoped local cache.
export function mergeLiveEquity(local,remote,now=Date.now()){
  if(!Array.isArray(remote)||!Array.isArray(local))return local;
  const byBucket=new Map();
  for(const p of [...local,...remote]){
    if(!valid(p,now))continue;
    const bucket=Math.floor(p.at/BUCKET),existing=byBucket.get(bucket);
    // A delayed server reply must not replace a newer local observation.
    if(!existing||p.at>existing.at)byBucket.set(bucket,p);
  }
  return retain([...byBucket.values()].sort((a,b)=>a.at-b.at),now);
}
export function saveLiveEquity(did,points,storage){
  try{
    const k=key(did),store=storage??window.localStorage;
    if(!k||!Array.isArray(points)||!points.length)return false;
    store.setItem(k,JSON.stringify({version:2,points}));
    return true;
  }catch{return false;}
}

// LIVE chart plots only recorded total portfolio amounts and timestamps.
 // Wallet coverage metadata belongs to valuation diagnostics, not the graph.
export function livePortfolioSparkline(samples,{recentMs=null}={}){
  if(!Array.isArray(samples)||(recentMs!==null&&(!Number.isFinite(recentMs)||recentMs<=0)))return null;
  const ordered=samples.filter(p=>p&&Number.isFinite(p.at)&&Number.isFinite(p.value)&&p.value>=0)
    .sort((a,b)=>a.at-b.at);
  const last=ordered.at(-1);
  if(!last)return null;
  const windowMs=recentMs??Math.max(15*60*1000,last.at-ordered[0].at);
  const points=ordered.filter(p=>p.at>=last.at-windowMs);
  // Use the observed span, with a 15-minute minimum to avoid exaggerating
  // very short histories. Older days remain visible after reopening.
  const span=Math.min(windowMs,Math.max(15*60*1000,last.at-points[0].at));
  const start=last.at-span;
  const values=points.map(p=>p.value),lo=Math.min(...values),hi=Math.max(...values);
  const spread=Math.max(hi-lo,Math.max(0.01,hi*0.02));
  const x=p=>8+(p.at-start)/span*184;
  const y=p=>36-((p.value-lo+(spread-(hi-lo))/2)/spread)*24;
  const gap=(p,i)=>i>0&&p.at-points[i-1].at>(p.at<last.at-AGE?2*DAY:10*60*1000);
  const hasGaps=points.some(gap);
  const line=points.map((p,i)=>(i&&!gap(p,i)?'L':'M')+x(p).toFixed(1)+' '+y(p).toFixed(1)).join(' ');
  return {line,hasGaps,area:points.length>1&&!hasGaps?line+' L192 45 L'+x(points[0]).toFixed(1)+' 45 Z':'',
    lastY:y(last),count:points.length,positive:last.value>=values[0]};
}

// Compare available wallet components, not the value of the portfolio.
// A previous partial observation may still contain more verified data than
// a new response. Keep that observation explicitly stale when coverage drops.
export function losesWalletCoverage(previous,current){
  if(typeof previous!=='string'||typeof current!=='string')return false;
  const currentMap=new Map(current.split('|').map(part=>part.split(':')));
  const known=part=>part==='full'?3:part==='native'?1:part==='wrapped'?2:part==='absent'?3:0;
  return previous.split('|').some(part=>{
    const [asset,status]=part.split(':');
    const before=known(status),after=known(currentMap.get(asset));
    return (before&after)!==before;
  });
}
