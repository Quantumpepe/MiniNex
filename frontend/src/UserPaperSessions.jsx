import {startPolling} from './polling.js';
import React, {useCallback,useEffect,useRef,useState} from 'react';
import {usePrivy} from '@privy-io/react-auth';
import {API_BASE,formatTimestamp,formatNumber,formatSigned,formatMoney} from './data.js';
import {PRIVY_APP_ID} from './privyConfig.js';
import BudgetTopup,{paperTopup} from './BudgetTopup.jsx';

const ASSETS=['BTC','ETH'];
const empty={status:'NOT_STARTED',paper_only:true,trades:[]};

function PersonalDemo({t,lang,paperAvailable=true}) {
  const {ready,authenticated,user,getAccessToken}=usePrivy();
  const did=user?.id||null;
  const mutation=useRef(0),busyRef=useRef(false);
  const [asset,setAsset]=useState('BTC');
  const [data,setData]=useState({BTC:empty,ETH:empty});
  const [status,setStatus]=useState('idle');
  const [dataDid,setDataDid]=useState(null);
  const [busy,setBusy]=useState(false);
  // Availability comes from App: BTC/ETH PAPER is independent of the
  // global LIVE switch. A temporary duplicate request cannot hide this panel.

  const fetchOne=useCallback(async (current,signal)=>{
    const token=await getAccessToken();
    signal?.throwIfAborted();
    if(!token)throw new Error('Authentication required');
    const response=await fetch(API_BASE+'/api/user-paper/'+current,{
      headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store',signal
    });
    if(!response.ok)throw new Error('Session unavailable');
    const result=await response.json();
    if(result?.paper_only!==true||result?.real_trading_enabled!==false||
       result?.wallet_funds_used!==false)throw new Error('Invalid simulation');
    return result;
  },[getAccessToken]);

  useEffect(()=>{
    setData({BTC:empty,ETH:empty});setStatus('idle');
    if(!ready||!authenticated||!paperAvailable||!did)return;
    let active=true;
    setStatus('loading');
    const refresh=async signal=>{
      if(busyRef.current)return;
      const version=mutation.current;
      try{
        const results=await Promise.allSettled(ASSETS.map(coin=>fetchOne(coin,signal)));
        if(results.some(r=>r.status==='rejected'))throw Error('Session unavailable');
        if(active&&!signal.aborted&&!busyRef.current&&version===mutation.current){
          setDataDid(did);setData({BTC:results[0].value,ETH:results[1].value});setStatus('ready');
        }
      }catch{if(active&&!document.hidden&&!busyRef.current&&version===mutation.current)setStatus('failed');}
    };
    const stop=startPolling(refresh,20000);
    return()=>{active=false;stop();};
  },[ready,authenticated,fetchOne,paperAvailable,did]);

  const command=async action=>{
    if(busyRef.current||!ready||!authenticated)return;
    mutation.current++;busyRef.current=true;
    setBusy(true);
    try{
      const token=await getAccessToken();
      if(!token)throw new Error('Authentication required');
      const response=await fetch(API_BASE+'/api/user-paper/'+asset+'/'+action,{
        method:'POST',headers:{Authorization:'Bearer '+token,Accept:'application/json'},
        cache:'no-store'
      });
      if(!response.ok)throw new Error('Command failed');
      const result=await response.json();
      if(result?.asset!==asset||result?.paper_only!==true||
         result?.wallet_funds_used!==false||result?.real_trading_enabled!==false)
        throw new Error('Invalid response');
      setDataDid(did);setData(previous=>({...previous,[asset]:result}));
      setStatus('ready');
    }catch{setStatus('failed');}
    finally{busyRef.current=false;setBusy(false);}
  };
  const current=(dataDid===did?data[asset]:empty)||empty;
  const position=current.position||{};
  // Always show the started session's actual virtual USD capital, never
  // guess 5000 from the wallet balance or from a paper preference.
  const initialBudget=Number(current.demo_start_cash);
  const hasVirtualBudget=current.status!=='NOT_STARTED'&&
    Number.isFinite(initialBudget)&&initialBudget>0;
  if(!paperAvailable)return null;
  return <section className="privy-hwm-box personal-paper" aria-label={t.personalDemoTitle}>
    <div className="privy-hwm-title"><strong>{t.personalDemoTitle}</strong></div>
    <p className="privy-wallet-description">{t.personalDemoNote}</p>
    <div className="personal-paper-tabs">
      {ASSETS.map(coin=><button key={coin} type="button" aria-pressed={asset===coin}
        className={asset===coin?'personal-paper-selected':''}
        onClick={()=>setAsset(coin)}>{coin}</button>)}
    </div>
    {!ready||!authenticated?<p className="privy-wallet-description">{t.taxLoginRequired}</p>:<>
      {status==='loading'&&<p className="privy-wallet-description">{t.privyBudgetLoading}</p>}
      {status==='failed'&&<p className="privy-wallet-description" role="alert">{t.personalDemoFailed}</p>}
      <p className="privy-wallet-description">
        {t.personalDemoStatus}: {current.status||'NOT_STARTED'} · {current.settlement||'USDC'} · {current.strategy_mode||'LONG'} · {current.horizon||'15m'}
      </p>
      {current.runtime_tracked===true&&Number.isFinite(current.runtime_active_seconds)&&
        <p className="privy-wallet-description">{t.privyPaperRuntime}: {Math.floor(current.runtime_active_seconds/3600)}:{String(Math.floor(current.runtime_active_seconds%3600/60)).padStart(2,'0')}:{String(current.runtime_active_seconds%60).padStart(2,'0')}</p>}
      {current.status==='PAUSED'&&current.pause_exit_pending===true&&
        <p className="privy-wallet-description" role="status">{t.privyPaperPendingInfo} {current.settlement}.</p>}
      {current.status!=='NOT_STARTED'&&<p className="privy-wallet-description">
        {t.personalDemoLastCheck}: {position.last_evaluated_at?
          formatTimestamp(position.last_evaluated_at,undefined,{year:'numeric',month:'2-digit',day:'2-digit'}):'—'} · {position.last_reason||'WAIT'}
      </p>}
      {current.status!=='NOT_STARTED'&&position.last_signal_summary&&
        <p className="privy-wallet-description">
          {String(position.last_signal_summary)}
        </p>}
      {current.status!=='NOT_STARTED'&&<div className="balance-grid">
        <div className="balance-line"><span>{t.personalDemoBudget}</span>
          <b>{hasVirtualBudget?formatMoney(initialBudget,lang):'—'}</b>
        </div>
        <div className="balance-line"><span>{t.personalDemoCash}</span><b>{formatNumber(position.stable_cash??0,lang,2)} {current.settlement}</b></div>
        <div className="balance-line"><span>{t.personalDemoCoin}</span><b>{formatNumber(position.coin_quantity??0,lang,asset==='BTC'?8:6)} {asset}</b></div>
        <div className="balance-line"><span>{t.personalDemoPnl}</span><b>{formatSigned(position.realized_net_profit??0,lang)}</b></div>
        {position.valuation?.quote_valid===true&&Number(position.coin_quantity)>0&&<>
          <div className="balance-line">
            <span>{t.personalDemoExitNet}</span>
            <b>{formatMoney(position.valuation.estimated_exit_net_usd,lang)}</b>
          </div>
          {position.valuation.last_buy_costs_usd!=null&&
            <div className="balance-line">
              <span>{t.personalDemoBuyCosts}</span>
              <b>{formatMoney(position.valuation.last_buy_costs_usd,lang)}</b>
            </div>}
          <div className="balance-line">
            <span>{t.personalDemoSaleCosts}</span>
            <b>{formatMoney(position.valuation.estimated_sale_costs_usd,lang)}</b>
          </div>
          <p className="privy-wallet-description">
            {t.personalDemoSaleDetails}: {formatMoney(position.valuation.estimated_sale_fee_usd,lang)}
            {' / '}{formatMoney(position.valuation.estimated_sale_spread_slippage_usd,lang)}
            {' / '}{formatMoney(position.valuation.estimated_sale_network_fee_usd,lang)}
          </p>
          <div className="balance-line">
            <span>{t.personalDemoUnrealized}</span>
            <b>{formatMoney(position.valuation.unrealized_net_pnl_usd,lang)}
              {' ('+Number(position.valuation.unrealized_net_pct).toFixed(2)+' %)'}
            </b>
          </div>
        </>}
        <div className="balance-line"><span>{t.personalDemoTrades}</span><b>{position.trade_count||0}</b></div>
      </div>}
      {hasVirtualBudget&&['ACTIVE','PAUSED'].includes(current.status)&&
        <BudgetTopup asset={asset} budget={initialBudget} lang={lang} enabled={authenticated} busy={busy}
          onAdd={async(extra,budget)=>{
            if(busyRef.current)return;
            mutation.current++;busyRef.current=true;setBusy(true);
            try{const result=await paperTopup({asset,extra,budget,getAccessToken});
              setDataDid(did);setData(old=>({...old,[asset]:result}));}
            finally{busyRef.current=false;setBusy(false);}
          }}/>}
      <div className="personal-paper-controls">
        {current.status==='NOT_STARTED'&&<button type="button" disabled={busy||status==='loading'}
          onClick={()=>command('start')}>{t.personalDemoStart}</button>}
        {current.status==='ACTIVE'&&<>
          <button type="button" disabled={busy} onClick={()=>command('pause')}>{t.personalDemoPause}</button>
        </>}
        {current.status==='PAUSED'&&current.pause_exit_pending!==true&&<button type="button" disabled={busy}
          onClick={()=>command('resume')}>{t.personalDemoResume}</button>}
        {status==='failed'&&<button type="button" disabled={busy}
          onClick={async()=>{
            if(busyRef.current)return;
            mutation.current++;busyRef.current=true;setBusy(true);
            try{const result=await fetchOne(asset);setDataDid(did);setData(old=>({...old,[asset]:result}));setStatus('ready');}
            catch{setStatus('failed');}finally{busyRef.current=false;setBusy(false);}
          }}>{t.privyBudgetReload}</button>}
      </div>
      {!!current.trades?.length&&<div className="tax-activity-list">
        {current.trades.slice(-8).reverse().map((trade,i)=><div className="tax-activity-row"
          key={trade.at+'-'+trade.kind+'-'+i}>
          <div><strong>{trade.kind?.replace('PAPER_','')||'TRADE'}</strong>
            <small>{formatTimestamp(trade.at,undefined,{year:'numeric',month:'2-digit',day:'2-digit'})}</small></div>
          <div><strong>{trade.quantity} {asset}</strong><small>{t.simulatedTradeLabel}</small></div>
        </div>)}
      </div>}
    </>}
  </section>;
}

export default function UserPaperSessions({t,lang,paperAvailable=true}) {
  return PRIVY_APP_ID
    ? <PersonalDemo t={t} lang={lang} paperAvailable={paperAvailable}/>
    : null;
}
