import {startPolling} from './polling.js';
import {readMarketHistory,mergeMarketHistory,saveMarketHistory,CHART_WINDOWS,readChartPeriod,saveChartPeriod,hasDayHistory} from './marketHistoryCache.js';
import miniNexLogoData from '../branding/mininex-logo.webp.b64?raw';
import {App as CapacitorApp} from '@capacitor/app';
import {Capacitor} from '@capacitor/core';
import {usePrivy} from '@privy-io/react-auth';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity, ArrowDownLeft, ArrowRight, ArrowUpRight, BarChart3, Bitcoin,
  Check, ChevronDown, CircleAlert, Clock3, Globe2,
  History, Info, LayoutDashboard, Mail, RefreshCcw,
  Settings2, ShieldCheck, Sparkles, TrendingDown, TrendingUp, Wallet,
  Zap,
} from 'lucide-react';
import {DICTIONARY, getLanguage} from './i18n.js';
import CompactOverview from './CompactOverview.jsx';
import HomeAccount from './HomeAccount.jsx';
import useDisplayCurrency from './useDisplayCurrency.js';
import {CURRENCIES} from './displayCurrency.js';
import useAllPaperHomeTrades from './useAllPaperHomeTrades.js';
import useLiveHomeTrades from './useLiveHomeTrades.js';
import useWalletPortfolioHome from './useWalletPortfolioHome.js';
import {summarizeHomePaperPortfolio,HOME_PAPER_PORTFOLIO_COINS,
  readObservedPaperEquity,appendObservedPaperEquity,
  saveObservedPaperEquity} from './paperPortfolio.js';
import HelpCenter from './HelpCenter.jsx';
import SupportContact from './SupportContact.jsx';
import ActivityReport from './ActivityReport.jsx';
import BlockchainPreview from './BlockchainPreview.jsx';
import ChainTransactions from './ChainTransactions.jsx';
import PrivyWalletPanel from './PrivyWalletPanel.jsx';
import CoinGrid from './CoinGrid.jsx';
import {coinBySymbol} from './coins.js';
import UserPaperSessions from './UserPaperSessions.jsx';
import UpdateStatus from './UpdateStatus.jsx';
import {
  API_BASE, ensurePaperOnly, formatCoin, formatMoney, formatAssetMoney, formatNumber,
  formatRelative, formatSigned, formatTimestamp, limitHistory,
  portfolioValue, validMarket,
} from './data.js';

const ASSETS = ['BTC', 'ETH'];
const NAV = [
  {key:'overview', icon:LayoutDashboard},
  {key:'activity', icon:History},
  {key:'wallet', icon:Wallet},
  {key:'settings', icon:Settings2},
];
const WINDOW = CHART_WINDOWS;
const FRESH_MS = 20000;

async function getJson(path, signal) {
  const response = await fetch(`${API_BASE}${path}`, {headers:{Accept:'application/json'}, cache:'no-store', signal});
  if (!response.ok) throw new Error(`API ${response.status}: ${path}`);
  return response.json();
}

function MiniNexMark({size=38}) {
  return <div className="brand-mark" style={{width:size,height:size,borderRadius:'50%',background:'transparent',boxShadow:'none',overflow:'hidden',padding:0}} aria-hidden="true"><img src={`data:image/webp;base64,${miniNexLogoData.trim()}`} alt="" style={{width:'100%',height:'100%',objectFit:'cover',display:'block'}} /></div>;
}

function AssetSymbol({asset,size='md'}) {
  return <span className={`asset-symbol asset-symbol--${asset.toLowerCase()} asset-symbol--${size}`} aria-hidden="true">
    {asset==='BTC'? <Bitcoin size={size==='sm'?18:23} strokeWidth={2.6}/> : <span className="eth-diamond">◆</span>}
  </span>;
}

function Pill({children,tone='neutral',icon:Icon}) {
  return <span className={`pill pill--${tone}`}>{Icon?<Icon size={12} strokeWidth={2.6}/>:null}{children}</span>;
}

function Value({number,lang,suffix='$',prefix='',digits=2}) {
  const n=Number(number);
  if(number==null || !Number.isFinite(n)) return <span>—</span>;
  return <span>{prefix}{formatNumber(n,lang,digits)} {suffix}</span>;
}

function PriceChart({history,asset,period,market,trades,t,lang}) {
  const [hover,setHover] = useState(null);
  const svgRef = useRef(null);
  const recent = useMemo(()=>limitHistory(history, WINDOW[period]||900),[history,period]);
  const model = useMemo(()=>{
    if(!recent.length) return null;
    const n=recent.length;
    const prices=recent.map(p=>Number(p.price_usdt));
    const rawMin=Math.min(...prices), rawMax=Math.max(...prices);
    const pad=Math.max(rawMax-rawMin,rawMin*.0009)*.20;
    const lo=rawMin-pad, hi=rawMax+pad;
    const left=22, right=798, top=25, bottom=229;
    const start=recent[0].timestamp, end=recent[n-1].timestamp;
    const x=i=>left + ((recent[i].timestamp-start)/Math.max(1,end-start))*(right-left);
    const y=value=>bottom-((value-lo)/Math.max(.0001,hi-lo))*(bottom-top);
    const coords=recent.map((p,i)=>[x(i),y(Number(p.price_usdt))]);
    const line=coords.map(([cx,cy],i)=>`${i===0?'M':'L'}${cx.toFixed(2)} ${cy.toFixed(2)}`).join(' ');
    const area=`${line} L${coords[n-1][0].toFixed(2)} ${bottom} L${coords[0][0].toFixed(2)} ${bottom} Z`;
    const marks=(Array.isArray(trades)?trades:[]).map((trade,i)=>{
      const at=Date.parse(trade.at||'')/1000;
      if(!Number.isFinite(at)||at<start||at>end) return null;
      const cx=left+(at-start)/Math.max(1,end-start)*(right-left);
      return {trade,i,x:cx,y:y(Number(trade.price_reference)||prices.at(-1))};
    }).filter(Boolean);
    return {lo,hi,coords,area,line,marks,first:start,last:end,positive:prices.at(-1)>=prices[0]};
  },[recent,trades]);

  const onMove=event=>{
    if(!model||!svgRef.current) return;
    const rect=svgRef.current.getBoundingClientRect();
    const px=(event.clientX-rect.left)*820/Math.max(1,rect.width);
    let closest=0, distance=Infinity;
    for(let i=0;i<model.coords.length;i++) {
      const delta=Math.abs(model.coords[i][0]-px);
      if(delta<distance){closest=i;distance=delta;}
    }
    setHover(closest);
  };
  const selected = model && hover!=null && recent[hover] ? {point:recent[hover],coords:model.coords[hover]}:null;
  const last = model?.coords.at(-1);
  return <div className="chart-frame">
    {period==='d1'&&!hasDayHistory(recent)&&<small className="tiny-muted">{t.historyLimit}</small>}
    <div className="chart-headerline">
      
      <span className="tiny-muted">{recent.length>0 ? `${formatTimestamp(recent[0].timestamp,lang)} – ${formatTimestamp(recent.at(-1).timestamp,lang)}` : '—'}</span>
    </div>
    {!model || recent.length<2 ? <div className="chart-empty"><BarChart3 size={33}/><strong>{t.noHistory}</strong></div>
    : <div className="chart-svg-wrap">
      <svg ref={svgRef} className="chart-svg" viewBox="0 0 820 270" role="img" aria-label={`${asset} ${t.market}`} onPointerMove={onMove} onPointerLeave={()=>setHover(null)}>
        <defs>
          <linearGradient id="chart-gradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={model.positive?'#4de8b0':'#ffad7a'} stopOpacity=".18"/>
            <stop offset="100%" stopColor={model.positive?'#4de8b0':'#ffad7a'} stopOpacity="0"/>
          </linearGradient>
        </defs>
        {[65,120,175,229].map(y=><line key={y} x1="22" y1={y} x2="798" y2={y} className="chart-grid"/>) }
        <path d={model.area} fill="url(#chart-gradient)"/>
        <path d={model.line} fill="none" stroke={model.positive?'#55edb6':'#ffad7a'} strokeWidth="2.7" strokeLinecap="round" strokeLinejoin="round"/>
        {model.marks.map(({trade,i,x,y})=><g key={i}>
          <circle cx={x} cy={y} r="10" fill={trade.kind==='PAPER_BUY'?'#1aa979':'#f0a34f'} stroke="#08151d" strokeWidth="3" />
          <path d={trade.kind==='PAPER_BUY'?`M${x-4} ${y+1} L${x} ${y-3} L${x+4} ${y+1}`:`M${x-4} ${y-1} L${x} ${y+3} L${x+4} ${y-1}`} fill="none" stroke="#fff" strokeWidth="1.8"/>
        </g>)}
        {selected?<>
          <line x1={selected.coords[0]} y1="22" x2={selected.coords[0]} y2="232" stroke="#d9fdf0" strokeOpacity=".5" strokeDasharray="4 6"/>
          <circle cx={selected.coords[0]} cy={selected.coords[1]} r="5" fill="#d9fdf0" stroke="#0b2430" strokeWidth="3"/>
        </>:<circle cx={last[0]} cy={last[1]} r="5" fill={model.positive?'#55edb6':'#ffad7a'} stroke="#082018" strokeWidth="3"/>}
      </svg>
      {selected&&<div className="chart-tooltip"><b>{formatAssetMoney(selected.point.price_usdt,asset,lang)}</b><span>{formatTimestamp(selected.point.timestamp,lang,{day:'2-digit',month:'short'})}</span></div>}
    </div>}
  </div>;
}

function useMiniNexData(asset, refreshNonce, paperVisible, historyVisible) {
  const [market,setMarket]=useState(null);
  const [paper,setPaper]=useState(null);
  const [historyState,setHistoryState]=useState(()=>({asset,points:readMarketHistory(asset)}));
  const history=historyState.asset===asset?historyState.points:readMarketHistory(asset);
  const [connected,setConnected]=useState(false);
  const [paperError,setPaperError]=useState(false);
  const [syncedAt,setSyncedAt]=useState(0);
  const activeRef=useRef(asset);
  activeRef.current=asset;

  useEffect(()=>{
    let live=true,ws=null,retryTimer=null,retries=0,lastStreamAt=0;
    const syncMarket=async signal=>{
      if(Date.now()-lastStreamAt<12000)return;
      const streamAtStart=lastStreamAt;
      try{const data=await getJson('/api/market/prices',signal);if(live&&!signal.aborted&&lastStreamAt===streamAtStart){setMarket(data);setSyncedAt(Date.now());}}catch{ /* WS / next poll will retry */ }
    };
    const syncPaper=async signal=>{
      if(!paperVisible){if(live){setPaper(null);setPaperError(false);}return;}
      try{
        const data=ensurePaperOnly(await getJson('/api/paper/status',signal));
        if(live&&!signal.aborted){setPaper(data);setPaperError(false);}
      }catch{
        if(live){setPaper(null);setPaperError(true);}
      }
    };
    const openStream=()=>{
      if(!live) return;
      try {
        const wsUrl=API_BASE.replace(/^http/,'ws')+'/ws/market';
        ws=new WebSocket(wsUrl);
        ws.onopen=()=>{if(live){setConnected(true);retries=0;}};
        ws.onmessage=event=>{
          try {const data=JSON.parse(event.data);
            if(live&&data?.markets?.BTC&&data?.markets?.ETH){lastStreamAt=Date.now();setMarket(data);setSyncedAt(Date.now());}
          }catch { /* ignore invalid feed packets */ }
        };
        ws.onclose=()=>{
          if(!live)return;
          setConnected(false);
          const delay=Math.min(30000,1500*2**Math.min(retries++,5));
          retryTimer=window.setTimeout(openStream,delay);
        };
        ws.onerror=()=>{try{ws?.close();}catch{ /* connection is already closed */ }};
      }catch{setConnected(false);retryTimer=window.setTimeout(openStream,5000);}
    };
    openStream();
    const stopMarket=startPolling(syncMarket,12000);
    const stopPaper=startPolling(syncPaper,5000);
    return ()=>{live=false;stopMarket();stopPaper();window.clearTimeout(retryTimer);try{ws?.close();}catch{ /* done */ }};
  },[refreshNonce,paperVisible]);

  useEffect(()=>{
    let live=true;
    setHistoryState(previous=>previous.asset===asset?previous:{asset,points:readMarketHistory(asset)});
    if(!historyVisible)return;
    const sync=async signal=>{
      try{
        const h=await getJson(`/api/market/history/${asset}?limit=3600`,signal);
        if(!live||signal.aborted) return;
        if(h?.asset!==asset||h.currency!=='USDT'||!Array.isArray(h.points))return;
        setHistoryState(previous=>({asset,points:mergeMarketHistory(
          previous.asset===asset?previous.points:readMarketHistory(asset),h.points)}));
      } catch { /* missing history is not a crash */ }
    };
    const stop=startPolling(sync,12000);
    return()=>{live=false;stop();};
  },[asset,refreshNonce,historyVisible]);
  useEffect(()=>{saveMarketHistory(historyState.asset,historyState.points);},[historyState]);
  return {market,paper,history,connected,paperError,syncedAt};
}

/** Private PAPER-only portfolio snapshots for the compact Home card. */
function usePaperPortfolioHome(paperVisible,refreshNonce,scope,homeVisible){
  const {ready,authenticated,user,getAccessToken}=usePrivy();
  const did=user?.id||null;
  const paperTokenRef=useRef(getAccessToken);
  paperTokenRef.current=getAccessToken;
  const [state,setState]=useState({
    summary:null,samples:[],status:'idle',scope:null,did:null,
  });
  useEffect(()=>{
    let active=true;
    const cached=paperVisible&&homeVisible&&ready&&authenticated&&did
      ?readObservedPaperEquity(did,scope):[];
    setState(previous=>previous.scope===scope&&previous.did===did?previous:
      {summary:null,samples:cached,status:'idle',scope,did});
    if(!paperVisible||!homeVisible||!ready||!authenticated||!did)
      return()=>{active=false;};
    if(scope!=='ALL'&&!HOME_PAPER_PORTFOLIO_COINS.includes(scope)){
      setState({summary:null,samples:[],status:'ready',scope,did});
      return()=>{active=false;};
    }
    setState(previous=>previous.scope===scope&&previous.did===did
      ?{...previous,status:'loading'}:{summary:null,samples:cached,status:'loading',scope,did});
    const sync=async signal=>{
      try{
        const token=await paperTokenRef.current();
        if(!active||signal.aborted)return;
        if(!token)throw Error('Login required');
        const fetchOne=async path=>{
          const response=await fetch(API_BASE+path,{
            method:'GET',cache:'no-store',signal,
            headers:{Authorization:'Bearer '+token,Accept:'application/json'},
          });
          if(!response.ok)throw Error('Portfolio source unavailable');
          return response.json();
        };
        const coreCoins=scope==='ALL'?['BTC','ETH']:
          ['BTC','ETH'].includes(scope)?[scope]:[];
        const needExtra=scope==='ALL'||!coreCoins.length;
        const settled=await Promise.allSettled([
          ...coreCoins.map(async coin=>[coin,await fetchOne('/api/user-paper/'+coin)]),
          ...(needExtra?[fetchOne('/api/extra-paper/comparison')]:[]),
        ]);
        if(!active)return;
        if(signal.aborted){
          if(signal.reason?.name==='TimeoutError')throw signal.reason;
          return;
        }
        if(settled.some(r=>r.status==='rejected'))throw Error('Portfolio source unavailable');
        const results=settled.map(r=>r.value);
        const core=Object.fromEntries(results.filter(Array.isArray));
        const extra=needExtra?results.at(-1):null;
        const summary=summarizeHomePaperPortfolio(core,extra,scope);
        // A never-started coin is empty; malformed/rejected sources are not
        // silently converted into a fictional wallet balance.
        setState(previous=>{
          if(!active||signal.aborted)return previous;
          const samples=appendObservedPaperEquity(
            previous.scope===scope&&previous.did===did?
              previous.samples:cached,summary);
          return {summary,samples,status:'ready',scope,did};
        });
      }catch{
        if(active&&!document.hidden)setState(previous=>({
          summary:null,
          samples:previous.scope===scope&&previous.did===did?previous.samples:cached,
          status:'error',scope,did,
        }));
      }
    };
    const stop=startPolling(sync,20000);
    return()=>{active=false;stop();};
  },[paperVisible,homeVisible,ready,authenticated,did,refreshNonce,scope]);
  // Persist only actual, account-scoped virtual portfolio observations.
  // A new OTA/app view restores history without assuming a green starting point.
  useEffect(()=>{
    if(paperVisible&&homeVisible&&ready&&authenticated&&did&&
       state.status==='ready'&&state.scope===scope&&state.did===did&&
       state.samples.length)
      saveObservedPaperEquity(did,scope,state.samples);
  },[paperVisible,homeVisible,ready,authenticated,did,scope,
    state.status,state.scope,state.did,state.samples]);
  // Never flash a previous account's or previous coin's capital during switch.
  const current=state.scope===scope&&state.did===did?
    state:{summary:null,samples:[],status:'loading'};
  return {...current,authenticated:ready&&authenticated};
}

function Navigation({page,setPage,t,mobile=false}) {
  return <nav className={mobile?'mobile-navigation':'side-navigation'} aria-label="Navigation">
    {NAV.map(({key,icon:Icon})=><button type="button" key={key} className={`nav-item ${page===key?'nav-item--active':''}`} onClick={()=>setPage(key)} aria-current={page===key?'page':undefined}>
      <Icon size={mobile?20:18} strokeWidth={2} /> <span>{mobile && key==='activity' ? t.compactSeeTrades : t[key]}</span>
    </button>)}
  </nav>;
}

function StatBox({label,value,sub,tone='',icon:Icon}) {
  return <div className="stat-box"><div className="stat-label">{Icon&&<Icon size={16}/>}<span>{label}</span></div><div className={`stat-value ${tone?`text-${tone}`:''}`}>{value}</div>{sub&&<div className="stat-sub">{sub}</div>}</div>;
}

function ActivityList({trades,t,lang,compact=false,status='ready'}) {
  // Already sorted newest first by the authenticated server; never reverse.
  const shown=Array.isArray(trades)?trades.slice(0,60):[];
  const hasMoreTrades=compact&&shown.length>4;
  if(status==='loading')return <p className="empty-activity">{t.homeTradesLoading}</p>;
  if(status==='error')return <p className="empty-activity" role="alert">{t.homeTradesUnavailable}</p>;
  if(!shown.length)return <div className="empty-activity"><div className="empty-activity-icon"><Activity size={24}/></div><strong>{t.emptyActivity}</strong><span>{t.emptyActivitySub}</span></div>;
  return <div className={'trade-list'+(hasMoreTrades?' trade-list--scroll':'')}
    tabIndex={hasMoreTrades?0:undefined}
    role={hasMoreTrades?'region':undefined}
    aria-label={hasMoreTrades?t.recentTrades+' · '+t.homeAllCoins:undefined}>{shown.map(trade=>{
    const buy=trade.kind==='PAPER_BUY';const pnl=trade.realized_net_profit;
    return <div key={trade.id} className="trade-row">
      <span className={`trade-icon ${buy?'trade-icon--buy':'trade-icon--sell'}`}>{buy?<ArrowDownLeft size={17}/>:<ArrowUpRight size={17}/>}</span>
      <div className="trade-main"><b>{buy?t.paperBuy:t.paperSell} · {trade.asset}</b>
        <span>{t.homeTradePrice}: {formatAssetMoney(trade.price_reference,trade.asset,lang)} · {formatTimestamp(trade.at,lang,{day:'2-digit',month:'short'})}</span>
      </div>
      <div className="trade-amount"><b>{formatMoney(trade.amount_usd,lang)}</b><span className={pnl!=null?(Number(pnl)>=0?'text-positive':'text-negative'):''}>{pnl!=null?formatSigned(pnl,lang):t.paperTrade}</span></div>
    </div>;
  })}</div>;
}

function MoneyInfo({portfolio,asset,t,lang,paper}) {
  const stable=portfolio?.settlement||'USDT';
  return <div className="balance-grid">
    <div className="balance-line"><span>{t.coins}</span><b>{formatCoin(portfolio?.coin_quantity,lang)} {asset}</b></div>
    <div className="balance-line"><span>{t.stable}</span><b>{formatNumber(portfolio?.stable_cash,lang,2)} {stable}</b></div>
    <div className="balance-line"><span>{t.costBasis}</span><b>{formatMoney(portfolio?.cost_basis,lang)}</b></div>
    <div className="balance-line"><span>{t.startingMode}</span><b>{portfolio?.starting_mode==='NATIVE_COINS'?t.startingCoin:t.startingStable}</b></div>
    <div className="balance-line"><span>{t.moves}</span><b>{portfolio?.trade_count??'—'}</b></div>
    <div className="balance-line"><span>{t.lastAction}</span><b>{portfolio?.last_trade_at?formatTimestamp(portfolio.last_trade_at,lang,{day:'2-digit',month:'short'}):t.never}</b></div>
  </div>;
}

function FeeDetails({paper,portfolio,asset,t,lang}) {
  const costs=paper?.estimated_costs||{};
  return <div className="cost-breakdown">
    <div className="balance-line"><span>{t.feeVenue}</span><b>{formatNumber(costs.venue_fee_pct,lang)} %</b></div>
    <div className="balance-line"><span>{t.feeSpread}</span><b>{formatNumber(costs.spread_pct,lang)} %</b></div>
    <div className="balance-line"><span>{t.feeSlippage}</span><b>{formatNumber(costs.slippage_pct,lang)} %</b></div>
    <div className="balance-line"><span>{t.feeNetwork}</span><b>{formatMoney(asset==='BTC'?costs.estimated_network_cost_btc_usd:costs.estimated_network_cost_eth_usd,lang)}</b></div>
    <div className="balance-line"><span>{t.costPaid}</span><b>{formatMoney((Number(portfolio?.buy_costs_paid_estimate)||0)+(Number(portfolio?.sell_costs_paid_estimate)||0),lang)}</b></div>
    <p className="small-note"><Info size={14}/>{t.feeDisclaimer}</p>
  </div>;
}

export default function App() {
  const [language,setLanguage]=useState(getLanguage);
  const fx=useDisplayCurrency();
  const [asset,setAsset]=useState('BTC');
  const [showAllPaperHistory,setShowAllPaperHistory]=useState(false);
  const [page,setPage]=useState('overview');
  const pageRef=useRef('overview');
  const previousPages=useRef([]);
  const helpRef=useRef(false);
  const backRef=useRef(null);
  const navigate=next=>{
    if(!['overview','activity','wallet','settings','contact'].includes(next) || next===pageRef.current)return;
    previousPages.current.push(pageRef.current);
    pageRef.current=next;
    setPage(next);
  };
  const back=()=>{
    if(helpRef.current){
      helpRef.current=false;
      setHelpOpen(false);
      return;
    }
    const previous=previousPages.current.pop();
    const target=previous||'overview';
    if(target!==pageRef.current){
      pageRef.current=target;
      setPage(target);
    }
    // On Home, avoid accidentally closing the entire Android application.
  };
  backRef.current=back;
  useEffect(()=>{
    let disposed=false;
    let listener=null;
    if(Capacitor.isNativePlatform()){
      CapacitorApp.addListener('backButton',()=>backRef.current()).then(handle=>{
        if(disposed)handle.remove();
        else listener=handle;
      }).catch(()=>{});
    }
    const onPop=()=>backRef.current();
    window.addEventListener('popstate',onPop);
    return()=>{
      disposed=true;
      listener?.remove();
      window.removeEventListener('popstate',onPop);
    };
  },[]);
  const [period,setPeriod]=useState(()=>readChartPeriod());
  useEffect(()=>{saveChartPeriod(period);},[period]);
  const [costsOpen,setCostsOpen]=useState(false);
  const [helpOpen,setHelpOpen]=useState(false);
  helpRef.current=helpOpen;
  const [refreshNonce,setRefreshNonce]=useState(0);
  // User can toggle the simulation display. Default is off.
  const [paperVisible,setPaperVisible]=useState(false);
  const toggleSimulation=()=>setPaperVisible(v=>!v);
  const {market,paper,history,connected,paperError,syncedAt}=useMiniNexData(asset,refreshNonce,paperVisible,page==='overview');
  const homePaperScope=showAllPaperHistory?'ALL':asset;
  const homePaperTrades=useAllPaperHomeTrades(paperVisible,page==='overview',refreshNonce,homePaperScope);
  const homeLiveTrades=useLiveHomeTrades(!paperVisible,page==='overview',refreshNonce,asset,showAllPaperHistory);
  // The capital card is ALWAYS the total across started PAPER coins.
  // Only the trade HISTORY follows the selected coin / optional ALL toggle.
  const paperHome=usePaperPortfolioHome(paperVisible,refreshNonce,'ALL',page==='overview');
  const walletHome=useWalletPortfolioHome(page==='overview',refreshNonce,market?.markets,syncedAt);
  const t=DICTIONARY[language];
  const mk=market?.markets?.[asset]||null;
  const valid=validMarket(mk) && Date.now()-syncedAt<FRESH_MS;
  const price=valid?mk.price_usdt:null;
  const change=valid?mk.change_24h_pct:null;
  const portfolio=paper?.portfolios?.[asset]||null;
  const workerOnline=!!(paper && paper.worker_error == null && paper.last_tick);
  const value=portfolioValue(portfolio);
  const realized=portfolio?.realized_net_pnl;
  const unrealized=portfolio?.estimated_unrealized_net_pnl;
  const Pnl=({n})=><span className={Number(n)>0?'text-positive':Number(n)<0?'text-negative':''}>{formatSigned(n,language)}</span>;
  const sourceTime=mk?.primary_at;
  const chooseLang=lang=>{setLanguage(lang);try{localStorage.setItem('mininex_language',lang);}catch{/* disabled */}};
  const name=coinBySymbol(asset)?.name||asset;

  useEffect(()=>{document.documentElement.lang=language;document.title=`MiniNex · ${asset} & ETH/BTC`;},[language,asset]);
  const tabKey=(name)=>()=>navigate(name);

  return <div className={`app-shell ${page==='overview' ? 'app-shell--home' : ''}`}>
    <aside className="sidebar">
      <div className="sidebar-brand"><MiniNexMark/><div><b>mini<span>nex</span></b><small>TRADING INTELLIGENCE</small></div></div>
      <Navigation page={page} setPage={navigate} t={t}/>
      
    </aside>

    <div className="content-column">
      <header className="topbar">
        <button className="mobile-brand" type="button" onClick={()=>navigate('overview')} aria-label={t.overview} title={t.overview}><MiniNexMark size={34}/><b>mini<span>nex</span></b></button>
        
        <div className="header-actions">
          {page==='overview'&&<HomeAccount t={t}/>}
          <div className="lang-switch" role="group" aria-label={t.language}>
            <button type="button" className={language==='de'?'selected':''} onClick={()=>chooseLang('de')} aria-pressed={language==='de'}>DE</button>
            <button type="button" className={language==='en'?'selected':''} onClick={()=>chooseLang('en')} aria-pressed={language==='en'}>EN</button>
          </div>
          <button className="icon-btn contact-icon" type="button" aria-label={language==='de'?'Kontakt':'Contact'} title={language==='de'?'Kontakt':'Contact'} onClick={()=>navigate('contact')}><Mail size={19}/></button>
          <button className="icon-btn mobile-settings-btn" type="button" aria-label={t.settings} title={t.settings} onClick={()=>navigate('settings')}><Settings2 size={17}/></button>
          <button type="button" className="sim-toggle" onClick={toggleSimulation} style={{marginRight:"8px",padding:"6px 10px",borderRadius:"8px",border:"1px solid #3a5a6a",background:paperVisible?"#1aa979":"#1a2a35",color:"#fff",fontSize:"12px"}}>
          {paperVisible ? (language==="de"?"Sim aus":"Sim off") : (language==="de"?"Sim an":"Sim on")}
        </button>
        <button className="icon-btn refresh-btn" type="button" aria-label={t.refresh} title={t.refresh} onClick={()=>setRefreshNonce(n=>n+1)}><RefreshCcw size={17}/></button>
        </div>
      </header>

      <main className="main-body">
        {page==='overview'&&<>
          <CompactOverview
            t={t} lang={language} chooseLang={chooseLang} asset={asset}
             setAsset={symbol=>{setShowAllPaperHistory(false);setAsset(symbol);}}
             showAllTrades={showAllPaperHistory} onToggleAllTrades={()=>setShowAllPaperHistory(v=>!v)}
             period={period} setPeriod={setPeriod}
            history={history} trades={paperVisible?homePaperTrades.trades:homeLiveTrades.trades} tradesStatus={paperVisible?homePaperTrades.status:homeLiveTrades.status} liveMode={!paperVisible} market={mk} marketSnapshot={market?.markets} syncedAt={syncedAt} valid={valid} portfolio={portfolio} showSimulatedTrades={paperVisible}
             portfolioSummary={paperHome.summary} portfolioSamples={paperHome.samples} portfolioAuthenticated={paperHome.authenticated}
             portfolioStatus={paperHome.status} walletPortfolio={walletHome}
            paper={paper} workerOnline={workerOnline} goTo={navigate}
          />
          <div className="desktop-overview">
          <section className="welcome-head"><h1>MiniNex</h1></section>
          <CoinGrid t={t} lang={language} selected={asset} markets={market?.markets}
            syncedAt={syncedAt} kind="home"
            onSelect={symbol=>{
              if(coinBySymbol(symbol)){
                setShowAllPaperHistory(false);setAsset(symbol);
              }
            }}/>

          <div className="overview-grid">
            <div className="overview-main">
              <section className="panel market-panel">
                <div className="panel-top"><div><span className="section-eyebrow">{t.market}</span><h2>{name} <span className="symbol-label">{asset}/USDT</span></h2></div><Pill tone={valid?'teal':'orange'} icon={valid?Check:CircleAlert}>{valid?t.dataVerified:t.dataUnverified}</Pill></div>
                <div className="price-top"><div><div className="main-price">{formatAssetMoney(price,asset,language)}</div><span className={`market-change ${Number(change)>=0?'text-positive':'text-negative'}`}>{change!=null?`${Number(change)>0?'+':''}${formatNumber(change,language)}%`: '—'} <span>24h</span></span></div>
                  <div className="time-switch" role="group" aria-label="Chart period"><button type="button" className={period==='m15'?'active':''} onClick={()=>setPeriod('m15')}>{t.quarterHour}</button><button type="button" className={period==='h1'?'active':''} onClick={()=>setPeriod('h1')}>{t.hourly}</button><button type="button" className={period==='d1'?'active':''} aria-pressed={period==='d1'} onClick={()=>setPeriod('d1')}>{t.day}</button></div>
                </div>
                <PriceChart history={history} asset={asset} period={period} market={mk} trades={[]} t={t} lang={language}/>
              {!paperVisible&&!coinBySymbol(asset)?.paperSettingsReady&&<p className="compact-market-readonly">{language==='de'?'Kursreferenz · LIVE-Freigabe separat':'Price reference · Separate LIVE authorization'}</p>}
                <div className="market-bottom"><div><span>{t.reference}</span><b>{valid?formatAssetMoney(mk?.reference_price_usd,asset,language):'—'}</b></div><div><span>{t.spreadCheck}</span><b>{valid?`${formatNumber(mk?.price_divergence_pct,language,3)} %`:'—'}</b></div><div><span>{t.lastUpdate}</span><b>{sourceTime?formatRelative(sourceTime,language):'—'}</b></div></div>
              </section>
              
          {paperVisible&&<section className="panel recent-panel" aria-label={t.recentTrades}>
                <div className="panel-top"><h2>{t.recentTrades} · {showAllPaperHistory?t.homeAllCoins:asset}</h2>
                   <div className="home-history-filter-actions">
                     <span className="muted-description">{t.simulatedTradeLabel}</span>
                     <button type="button" className="home-history-filter"
                       aria-pressed={showAllPaperHistory}
                       onClick={()=>setShowAllPaperHistory(v=>!v)}>
                       {showAllPaperHistory?t.homeOnlyCoin:t.homeAllCoins}
                     </button>
                   </div>
                 </div>
                <ActivityList trades={homePaperTrades.trades} status={homePaperTrades.status} t={t} lang={language} compact/>
              </section>}
            </div>
          </div>
          </div>
        </>}

        {page==='wallet'&&<>
          <section className="page-heading"><h1>{t.wallet}</h1></section>
          <PrivyWalletPanel t={t} lang={language} marketSnapshot={market?.markets} syncedAt={syncedAt} paperAvailable={paperVisible} onGoHome={()=>navigate('overview')}/>
          <UserPaperSessions t={t} lang={language} paperAvailable={paperVisible}/>
        </>}

        {page==='activity'&&<>
          <section className="page-heading"><h1>{t.activity}</h1></section>
          <BlockchainPreview t={t}/>
          <ChainTransactions t={t} lang={language}/>
          <ActivityReport t={t}/>
        </>}

        {page==='contact'&&<SupportContact lang={language} onBack={back}/>}

        {page==='settings'&&<>
          <section className="page-heading settings-heading"><h1>{t.settings}</h1><button type="button" className="settings-info-button" aria-label={t.helpTitle} aria-expanded={helpOpen} aria-controls="mininex-help" onClick={()=>setHelpOpen(v=>!v)}><Info size={22}/></button></section>
          {helpOpen && <HelpCenter t={t}/>}
          <section className="panel settings-panel"><button type="button" className="support-contact-toggle" onClick={()=>navigate('contact')}><Mail size={19}/> {language==='de'?'Kontakt':'Contact'}</button></section>

          <section className="panel settings-panel"><div className="settings-row"><span className="settings-icon"><Globe2 size={21}/></span><div><h2>{t.language}</h2></div></div>
            <div className="language-options"><button type="button" className={language==='de'?'chosen':''} onClick={()=>chooseLang('de')}><span>🇩🇪 Deutsch</span>{language==='de'&&<Check size={17}/>}</button><button type="button" className={language==='en'?'chosen':''} onClick={()=>chooseLang('en')}><span>🇬🇧 English</span>{language==='en'&&<Check size={17}/>}</button></div>
          </section>
          <section className="panel settings-panel">
            <div className="settings-row"><span className="settings-icon"><Wallet size={21}/></span><div><h2>{t.displayCurrency}</h2></div></div>
            <div className="display-currency-options" role="group" aria-label={t.displayCurrency}>
              {CURRENCIES.map(code=><button key={code} type="button" className={fx.currency===code?'chosen':''}
                aria-pressed={fx.currency===code} onClick={()=>fx.chooseCurrency(code)}>
                <span>{code} – {t['currency'+code]}</span>{fx.currency===code&&<Check size={17}/>}
              </button>)}
            </div>
            <p className="privy-wallet-description">{t.displayCurrencyNote}</p>
            {fx.currency!=='USD'&&<p className="privy-wallet-description" role="status">
              {!fx.available?(fx.failed?t.displayCurrencyUnavailable:t.displayCurrencyLoading):
                t.displayCurrencyReference+': '+fx.reference?.dates?.[fx.currency]}
            </p>}
          </section>
          <section className="panel settings-panel">
            <div className="settings-row">
              <span className="settings-icon"><History size={21}/></span>
              <div><h2>{t.activity}</h2></div>
            </div>
            <button className="settings-activity-link" type="button" onClick={()=>navigate('activity')}>
              <History size={17}/>{t.activity}<ChevronDown size={16} className="settings-activity-chevron"/>
            </button>
          </section>
          <UpdateStatus lang={language}/>
        </>}
      </main>
      
    </div>
    
  </div>;
}
