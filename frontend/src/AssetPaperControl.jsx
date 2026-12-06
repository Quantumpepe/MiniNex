import {startPolling} from './polling.js';
import React,{useCallback,useEffect,useRef,useState} from 'react';
import {API_BASE} from './data.js';

// All commands target the authenticated user's existing PAPER session.
// No wallet signer, key, allowance, real exchange or LIVE route exists here.
const validSession=(data,asset)=>data&&
  (data.status==='NOT_STARTED'||data.asset===asset)&&
  data.paper_only===true&&data.real_trading_enabled===false&&
  data.wallet_funds_used===false&&
  ['NOT_STARTED','ACTIVE','PAUSED'].includes(data.status)&&
  (data.status==='NOT_STARTED'||['USDC','USDT'].includes(data.settlement));

function runtimeLabel(seconds){
  if(!Number.isSafeInteger(seconds)||seconds<0)return '—';
  const h=Math.floor(seconds/3600);
  const m=Math.floor(seconds%3600/60);
  const s=seconds%60;
  return [h,m,s].map((v,i)=>i===0?String(v):String(v).padStart(2,'0')).join(':');
}

export default function AssetPaperControl({asset,t,getAccessToken,enabled}){
  const [session,setSession]=useState(null);
  const [loadedAt,setLoadedAt]=useState(0);
  const [now,setNow]=useState(Date.now());
  const [ready,setReady]=useState(false);
  const [busy,setBusy]=useState(false);
  const [failed,setFailed]=useState(false);
  const mutation=useRef(0),busyRef=useRef(false);

  const refresh=useCallback(async signal=>{
    if(!enabled)return;
    const token=await getAccessToken();
    signal?.throwIfAborted();
    if(!token)throw Error('Login required');
    const response=await fetch(API_BASE+'/api/user-paper/'+asset,{
      headers:{Authorization:'Bearer '+token,Accept:'application/json'},
      cache:'no-store',signal
    });
    if(!response.ok)throw Error('Session unavailable');
    const data=await response.json();
    if(!validSession(data,asset))throw Error('Invalid simulation response');
    return data;
  },[asset,enabled,getAccessToken]);

  useEffect(()=>{
    setReady(false);setSession(null);setFailed(false);
    if(!enabled)return;
    let active=true,available=false;
    const stop=startPolling(async signal=>{
      if(busyRef.current)return;
      const version=mutation.current;
      const current=()=>active&&!signal.aborted&&!busyRef.current&&version===mutation.current;
      try{
        if(!available){
          const response=await fetch(API_BASE+'/api/user-paper/availability',{cache:'no-store',signal});
          if(!response.ok)throw Error('Simulation availability unavailable');
          const availability=await response.json();
          if(!current())return;
          if(availability?.paper_available!==true){setReady(false);setSession(null);return;}
          available=true;
        }
        const data=await refresh(signal);
        if(current()){setReady(true);setSession(data);setLoadedAt(Date.now());setFailed(false);}
      }catch{if(active&&!document.hidden&&!busyRef.current&&version===mutation.current)setFailed(true);}
    },20000);
    return()=>{active=false;stop();};
  },[enabled,refresh]);

  useEffect(()=>{
    if(!ready||session?.status!=='ACTIVE')return;
    const timer=window.setInterval(()=>setNow(Date.now()),1000);
    return()=>window.clearInterval(timer);
  },[ready,session?.status]);

  const command=async action=>{
    if(!ready||busyRef.current||!session)return;
    mutation.current++;busyRef.current=true;
    setBusy(true);setFailed(false);
    try{
      const token=await getAccessToken();
      if(!token)throw Error('Login required');
      const response=await fetch(API_BASE+'/api/user-paper/'+asset+'/'+action,{
        method:'POST',
        headers:{Authorization:'Bearer '+token,Accept:'application/json'},
        cache:'no-store'
      });
      if(!response.ok)throw Error('Paper command failed');
      const data=await response.json();
      if(!validSession(data,asset))throw Error('Invalid paper state');
      setSession(data);setLoadedAt(Date.now());setNow(Date.now());
    }catch{setFailed(true);}
    finally{busyRef.current=false;setBusy(false);}
  };

  if(!enabled||!ready&&!failed)return null;
  if(!ready)return <div className="privy-paper-action">
    <p role="alert" className="privy-wallet-description">{t.personalDemoFailed}</p>
  </div>;

  const seconds=session.runtime_tracked===true &&
    Number.isSafeInteger(session.runtime_active_seconds)
      ? session.runtime_active_seconds+
        (session.status==='ACTIVE'?Math.floor(Math.max(0,now-loadedAt)/1000):0)
      : null;
  const pending=session.pause_exit_pending===true;
  const stable=['USDC','USDT'].includes(session.settlement)?session.settlement:'USDC';

  return <div className="privy-paper-action" aria-label={asset+' '+t.personalDemoTitle}>
    <div className="privy-paper-action-top">
      <span>{t.privyPaperRuntime}</span><strong>{runtimeLabel(seconds)}</strong>
      <span className="privy-paper-action-state">
        {session.status==='ACTIVE'?t.privyPaperRunning:
         pending?t.privyPaperExitPending:
         session.status==='PAUSED'?t.privyPaperPaused:t.privyPaperNotStarted}
      </span>
    </div>
    {session.status==='NOT_STARTED'&&<button type="button"
      className="privy-wallet-action privy-wallet-action--secondary"
      disabled={busy} onClick={()=>command('start')}>{t.personalDemoStart} · {asset}</button>}
    {session.status==='ACTIVE'&&<button type="button"
      className="privy-wallet-action privy-paper-stop"
      disabled={busy} onClick={()=>command('pause')}>
      {t.privyPaperStopTo} {stable}
    </button>}
    {session.status==='PAUSED'&&!pending&&<button type="button"
      className="privy-wallet-action privy-wallet-action--secondary"
      disabled={busy} onClick={()=>command('resume')}>{t.personalDemoResume} · {asset}</button>}
    {pending&&<p className="privy-wallet-description" role="status">
      {t.privyPaperPendingInfo} {stable}.
    </p>}
    {failed&&<p role="alert" className="privy-wallet-description">
      {t.personalDemoFailed}
      <button type="button" className="privy-paper-retry" onClick={async()=>{
        try{const data=await refresh();if(data){setSession(data);setLoadedAt(Date.now());setFailed(false);}}
        catch{setFailed(true);}
      }}>{t.privyBudgetReload}</button>
    </p>}
  </div>;
}
