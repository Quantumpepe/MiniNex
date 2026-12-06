import {startPolling} from './polling.js';
import {useEffect,useMemo,useRef,useState} from 'react';
import {readLiveEquity,saveLiveEquity,losesWalletCoverage,mergeLiveEquity} from './livePortfolioHistory.js';
import {usePrivy} from '@privy-io/react-auth';
import {API_BASE} from './data.js';
import {onConfirmedWalletTransfer} from './walletBalanceRefresh.js';
import {summarizeVerifiedWalletPortfolio} from './walletPortfolio.js';
import {validateWalletBalanceResponse} from './walletBalanceValidation.js';
import {validateMulticoinBalanceResponse} from './multicoinBalanceValidation.js';
import {validNativeBalanceResponse} from './nativeBalanceValidation.js';

const SOURCES=[
  ['core','/api/wallet/balances',validateWalletBalanceResponse],
  ['evm','/api/wallet/multicoin-balances',validateMulticoinBalanceResponse],
  ['native','/api/wallet/native-balances',validNativeBalanceResponse],
];

export default function useWalletPortfolioHome(visible,refreshNonce,markets,syncedAt){
  const {ready,authenticated,user,getAccessToken}=usePrivy();
  const did=user?.id||null;
  const tokenRef=useRef(getAccessToken);
  tokenRef.current=getAccessToken;
  const visibleRef=useRef(visible);
  visibleRef.current=visible;
  const syncRef=useRef(null);
  const historyCursor=useRef({did:null,before:null,after:0,newest:0});
  const [state,setState]=useState({did:null,sources:null,status:'idle'});
  const [samples,setSamples]=useState({did:null,points:[]});
  const [lastValued,setLastValued]=useState({did:null,summary:null});
  const [realized,setRealized]=useState({did:null,data:null});
  // Retrieve server history even if all local observations were lost in an
  // OTA restart. The server samples independently of this component.
  useEffect(()=>{
    if(!ready||!authenticated||!did||!visible)return;
    let active=true;
    const syncHistory=async signal=>{
      try{
        const token=await tokenRef.current();
        if(!active||signal.aborted||!token)return;
        if(historyCursor.current.did!==did)historyCursor.current={did,before:null,after:0,newest:0};
        const cursor=historyCursor.current;
        do {
          const query=new URLSearchParams({limit:'1000',after_ms:String(cursor.after)});
          if(cursor.before!==null)query.set('before_ms',String(cursor.before));
          const response=await fetch(API_BASE+'/api/portfolio/history?'+query,{
            headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store',signal});
          if(!response.ok)return;
          const data=await response.json();
          if(data?.mode!=='LIVE_WALLET_HISTORY'||data.currency!=='USD'||
             !Array.isArray(data.points)||data.points.length>2500||
             !data.points.every(p=>p&&Number.isSafeInteger(p.at)&&p.at>cursor.after&&
               (cursor.before===null||p.at<cursor.before)&&p.at<=Date.now()&&
               typeof p.value==='number'&&Number.isFinite(p.value)&&p.value>=0&&
               typeof p.coverage==='string'&&p.coverage.length>0&&p.coverage.length<=512)||!active||signal.aborted)return;
          if(data.next_before!=null&&(!Number.isSafeInteger(data.next_before)||
             data.next_before<=cursor.after||(cursor.before!==null&&data.next_before>=cursor.before)))return;
          setSamples(prev=>{
            if(!active||signal.aborted)return prev;
            const local=prev.did===did?prev.points:readLiveEquity(did);
            return {did,points:mergeLiveEquity(local,data.points)};
          });
          for(const p of data.points)if(Number.isSafeInteger(p.at))cursor.newest=Math.max(cursor.newest,p.at);
          cursor.before=data.next_before??null;
          if(cursor.before===null){cursor.after=cursor.newest;break;}
        }while(active&&!signal.aborted);
      }catch{/* Keep local observations when server history is temporarily unavailable. */}
    };
    const stop=startPolling(syncHistory,60000);
    const refresh=()=>void stop.refresh({queue:false});
    window.addEventListener('focus',refresh);
    return()=>{active=false;stop();window.removeEventListener('focus',refresh);};
  },[ready,authenticated,did,visible,refreshNonce]);
  useEffect(()=>{
    if(!ready||!authenticated||!did||!visible)return;
    let active=true;
    const syncReturn=async signal=>{
      try{
        const token=await tokenRef.current();
        if(!active||signal.aborted||!token)return;
        const response=await fetch(API_BASE+'/api/portfolio/realized-return',{
          headers:{Authorization:'Bearer '+token,Accept:'application/json'},
          cache:'no-store',signal
        });
        if(!response.ok)throw Error('Return unavailable');
        const data=await response.json();
        if(data?.mode!=='REALIZED_AUTO_NET_READ_ONLY'||data.paper_excluded!==true||
          !Number.isSafeInteger(data.pending_closes)||data.pending_closes<0||
          !Number.isSafeInteger(data.verified_closes)||data.verified_closes<0)
          throw Error('Invalid return');
        const pnl=data.pnl_usd===null?null:Number(data.pnl_usd);
        const pct=data.pnl_pct===null?null:Number(data.pnl_pct);
        if((pnl!==null&&!Number.isFinite(pnl))||(pct!==null&&!Number.isFinite(pct)))
          throw Error('Invalid return amounts');
        if(active&&!signal.aborted)setRealized({did,data:{pnl,pct,pending:data.pending_closes,stale:false}});
      }catch{
        if(active&&!document.hidden)setRealized(previous=>previous.did===did&&previous.data
          ?{did,data:{...previous.data,stale:true}}:{did,data:null});
      }
    };
    const stop=startPolling(syncReturn,60000);
    const refresh=()=>void stop.refresh();
    window.addEventListener('mininex-activity-updated',refresh);
    return()=>{active=false;stop();window.removeEventListener('mininex-activity-updated',refresh);};
  },[ready,authenticated,did,visible,refreshNonce]);
  useEffect(()=>{
    if(!ready||!authenticated||!did)
      setLastValued(previous=>previous.did===null?previous:
        {did:null,summary:null});
  },[ready,authenticated,did]);
  useEffect(()=>{
    let active=true;
    // Keep the LAST independently verified wallet data when navigation hides
    // the overview or a refresh begins. A page change is not a logout.
    // A different Privy DID, however, must never inherit old wallet values.
    const owned=ready&&authenticated&&typeof did==='string'&&
      did.startsWith('did:privy:');
    setState(previous=>{
      if(!owned)return previous.did===null&&!previous.sources?previous:
        {did:null,sources:null,status:'idle'};
      if(previous.did!==did)return {did,sources:null,
        status:visible?'loading':'idle'};
      if(!visible)return previous;
      return {...previous,status:previous.sources?'refreshing':'loading'};
    });
    setSamples(previous=>
      owned&&previous.did===did?previous:{did:owned?did:null,points:owned?readLiveEquity(did):[]});
    if(!owned)
      return ()=>{active=false;};
    const sync=async signal=>{
      try{
        const token=await tokenRef.current();
        if(!active||signal.aborted)return;
        if(!token)throw new Error('Authentication required');
        const response=await fetch(API_BASE+'/api/portfolio/snapshot',{
          method:'GET',cache:'no-store',signal,
          headers:{Authorization:'Bearer '+token,Accept:'application/json'}});
        if(!response.ok)throw new Error('Wallet snapshot unavailable');
        const data=await response.json();
        if(data?.mode!=='LIVE_WALLET_SNAPSHOT')throw new Error('Invalid snapshot');
        const values=SOURCES.map(([key,,validate])=>[key,
          validate(data.sources?.[key])?data.sources[key]:null]);
        if(active&&!signal.aborted&&data.history_saved===true&&data.point)
          setSamples(prev=>active&&!signal.aborted?{did,points:mergeLiveEquity(prev.did===did?prev.points:readLiveEquity(did),[data.point])}:prev);
        if(!active)return;
        if(signal.aborted){
          if(!document.hidden)setState(previous=>previous.did===did
            ?{...previous,status:previous.sources?'stale':'error'}:previous);
          return;
        }
        const verified=Object.fromEntries(values.filter(([,data])=>data));
        setState(previous=>{
          if(previous.did!==did)return previous;
          if(!Object.keys(verified).length){
            // A transient RPC/network failure does not turn an already
            // verified balance into zero or erase the observed chart.
            return {...previous,status:previous.sources?'stale':'error'};
          }
          return {did,sources:{...previous.sources,...verified},historyUnavailable:data.history_saved!==true,
            status:Object.keys(verified).length===SOURCES.length?'ready':'partial'};
        });
      }catch{
        if(active&&!document.hidden)
          setState(previous=>previous.did===did
            ?{...previous,status:previous.sources?'stale':'error'}:previous);
      }
    };
    const stop=startPolling(sync,20000,{enabled:()=>visibleRef.current});
    syncRef.current=()=>stop.refresh({queue:false});
    // A finalized transfer queues exactly one fresh batch after an active read.
    const unsubscribe=onConfirmedWalletTransfer(did,()=>void stop.refresh());
    const refreshWhenVisible=()=>void stop.refresh({queue:false});
    window.addEventListener('focus',refreshWhenVisible);
    return()=>{
      active=false;syncRef.current=null;unsubscribe();stop();
      window.removeEventListener('focus',refreshWhenVisible);
    };
  },[ready,authenticated,did,refreshNonce]);
  // Navigation must not abort an existing network request. Poll only when
  // the overview is visible, and resume immediately on return.
  useEffect(()=>{if(visible)void syncRef.current?.();},[visible]);
  const matched=state.did===did&&ready&&authenticated;
  const summary=useMemo(()=>matched? summarizeVerifiedWalletPortfolio(
    state.sources,markets,syncedAt):null,
    [matched,state.sources,markets,syncedAt]);
  // Exchange prices can briefly age out when the user returns from the
  // wallet screen. Keep the last fully observable wallet valuation for the
  // SAME Privy account rather than flashing an empty card. New prices and
  // holdings supersede it only after independent verification.
  useEffect(()=>{
    if(matched&&state.status==='ready'&&summary?.valuationAvailable&&
       summary.equity!==null){
      if(lastValued.did!==did||!losesWalletCoverage(lastValued.summary?.coverage,summary.coverage))
        setLastValued({did,summary});
    }
  },[matched,did,state.status,summary]);
  const savedPoint=matched&&samples.did===did?samples.points.at(-1):null;
  const remembered=matched&&lastValued.did===did?lastValued.summary:null;
  // Persisted observations are aggregate USD values only. Never invent
  // quantities or treat a previous observation as a fresh wallet read.
  const historical=savedPoint?{
    equity:Math.round(savedPoint.value*100)/100,valuationAvailable:true,
    incomplete:!savedPoint.coverage.split('|').every(part=>/:(full|absent)$/.test(part)),
    holdings:[],cached:true,mode:'LIVE_WALLET',currency:'USD',coverage:savedPoint.coverage,
  }:null;
  const fallback=remembered?{...remembered,cached:true}:historical;
  const currentComplete=summary?.valuationAvailable&&!summary.incomplete;
  const displayedSummary=currentComplete
    ?{...summary,cached:state.status==='stale'||state.status==='partial'}
    :fallback&&(!fallback.incomplete||losesWalletCoverage(fallback.coverage,summary?.coverage))
      ?{...fallback,missingCoverage:summary?.incomplete?summary.coverage:null}:
      summary?.valuationAvailable?{...summary,cached:state.status==='stale'||state.status==='partial'}:
      fallback||summary;
  useEffect(()=>{
    if(matched&&samples.did===did&&samples.points.length)
      saveLiveEquity(did,samples.points);
  },[matched,did,samples]);
  return {
    summary:displayedSummary?{...displayedSummary,historyUnavailable:state.historyUnavailable}:null,samples:matched&&samples.did===did?samples.points:[],
    realizedReturn:matched&&realized.did===did?realized.data:null,
    status:matched?state.status:'loading',
    authenticated:ready&&authenticated,
  };
}
