import {startPolling} from './polling.js';
import React,{useEffect,useRef,useState} from 'react';
import {RefreshCcw,Send} from 'lucide-react';
import WalletSend from './WalletSend.jsx';
import {API_BASE,formatAssetQuantity} from './data.js';
import {onConfirmedWalletTransfer} from './walletBalanceRefresh.js';
import {ASSETS,validateWalletBalanceResponse} from './walletBalanceValidation.js';
import {EVM_BALANCE_ASSETS,validateMulticoinBalanceResponse}
  from './multicoinBalanceValidation.js';
import {NATIVE_COINS,validNativeBalanceResponse} from './nativeBalanceValidation.js';

export default function WalletBalances({t,getAccessToken,userId,onSnapshot}) {
  const readers=useRef(new Set());
  const refresh=()=>{for(const reader of readers.current)void reader.refresh();};
  const [sendStable,setSendStable]=useState(null);
  const [status,setStatus]=useState('loading');
  const [balances,setBalances]=useState(null);
  const [evmBalances,setEvmBalances]=useState(null);
  const [wrappedBalances,setWrappedBalances]=useState(null);
  const [evmStatus,setEvmStatus]=useState('loading');
  const [nativeBalances,setNativeBalances]=useState(null);
  const [nativeStatus,setNativeStatus]=useState('loading');
  const [displayedUser,setDisplayedUser]=useState(userId);
  const owned=displayedUser===userId;

  // A newly logged-in user must never see the previous user's holdings.
  // Preserve existing verified values during same-user background refreshes
  // to avoid flashing zero/unavailable every few seconds.
  useEffect(()=>{
    if(displayedUser===userId)return;
    setDisplayedUser(userId);setSendStable(null);
    setBalances(null);setEvmBalances(null);setWrappedBalances(null);
    setNativeBalances(null);
    setStatus('loading');setEvmStatus('loading');setNativeStatus('loading');
  },[userId]);

  useEffect(()=>onConfirmedWalletTransfer(userId,refresh),[userId]);
  useEffect(()=>{
    if(!userId)return;
    const focus=()=>{for(const reader of readers.current)void reader.refresh({queue:false});};
    window.addEventListener('focus',focus);
    return()=>window.removeEventListener('focus',focus);
  },[userId]);

  useEffect(()=>{
    if(!userId){setBalances(null);setStatus('idle');return;}
    let current=true;
    const stop=startPolling(async signal=>{
      try{
        const token=await getAccessToken();
        signal.throwIfAborted();
        if(!token)throw new Error('No authenticated token');
        const response=await fetch(API_BASE+'/api/wallet/balances',{
          method:'GET',
          headers:{Authorization:'Bearer '+token,Accept:'application/json'},
          cache:'no-store',signal
        });
        if(!response.ok){
          // These explicit server errors identify configuration/Privy problems,
          // distinct from a verifiable on-chain zero balance.
          const problem=await response.json().catch(()=>null);
          if(!current||signal.aborted)return;
          const detail=problem?.detail;
          if(response.status===503&&detail==='Private Privy wallet verification not configured'){
            setStatus('privy-setup');return;
          }
          if(response.status===503&&
             (detail==='Could not independently verify Privy wallet'||
              detail==='Verified wallet selection unavailable')){
            setStatus('privy-failed');return;
          }
          throw new Error('Wallet balance source unavailable');
        }
        const data=await response.json();
        if(!validateWalletBalanceResponse(data))
          throw new Error('Unverified wallet balances');
        if(current&&!signal.aborted){setBalances(data.balances);setStatus('ready');}
      }catch{
        if(current&&!document.hidden){setBalances(null);setStatus('failed');}
      }
    },15000);
    readers.current.add(stop);
    return()=>{current=false;readers.current.delete(stop);stop();};
  },[getAccessToken,userId]);

  // A failure on any additional EVM network never hides BTC/ETH balances.
  useEffect(()=>{
    if(!userId){setEvmBalances(null);setWrappedBalances(null);
      setEvmStatus('idle');return;}
    let current=true;
    const stop=startPolling(async signal=>{
      try{
        const token=await getAccessToken();
        signal.throwIfAborted();
        if(!token)throw new Error('No authenticated token');
        const response=await fetch(API_BASE+'/api/wallet/multicoin-balances',{
          method:'GET',
          headers:{Authorization:'Bearer '+token,Accept:'application/json'},
          cache:'no-store',signal,
        });
        if(!response.ok)throw new Error('Additional mainnet balances unavailable');
        const data=await response.json();
        if(!validateMulticoinBalanceResponse(data))
          throw new Error('Unverified additional network balances');
        if(current&&!signal.aborted){
          setEvmBalances(data.assets);
          setWrappedBalances(data.wrapped_assets||null);
          setEvmStatus('ready');
        }
      }catch{
        if(current&&!document.hidden){setEvmBalances(null);setWrappedBalances(null);
          setEvmStatus('failed');}
      }
    },15000);
    readers.current.add(stop);
    return()=>{current=false;readers.current.delete(stop);stop();};
  },[getAccessToken,userId]);

  // Same wallet screen; network failures never affect BTC/ETH or the EVM panel.
  useEffect(()=>{
    if(!userId){setNativeBalances(null);setNativeStatus('idle');return;}
    let active=true;
    const stop=startPolling(async signal=>{
      try{
        const token=await getAccessToken();
        signal.throwIfAborted();
        if(!token)throw new Error('No authenticated token');
        const response=await fetch(API_BASE+'/api/wallet/native-balances',{
          method:'GET',cache:'no-store',signal,
          headers:{Authorization:'Bearer '+token,Accept:'application/json'},
        });
        if(!response.ok)throw new Error('Native balances unavailable');
        const data=await response.json();
        if(!validNativeBalanceResponse(data))
          throw new Error('Invalid native mainnet balance response');
        if(active&&!signal.aborted){setNativeBalances(data.assets);setNativeStatus('ready');}
      }catch{
        if(active&&!document.hidden){setNativeBalances(null);setNativeStatus('failed');}
      }
    },15000);
    readers.current.add(stop);
    return()=>{active=false;readers.current.delete(stop);stop();};
  },[getAccessToken,userId]);

  // Keep the coin holdings inside their selected coin window. All values
  // remain independently verified, read-only and isolated from PAPER.
  useEffect(()=>{
    if(!onSnapshot)return;
    if(!owned){onSnapshot({});return;}
    onSnapshot({
      BTC:balances?.BTC||null,ETH:balances?.ETH||null,
      BNB:evmBalances?.BNB||null,POL:evmBalances?.POL||null,
      AVAX:evmBalances?.AVAX||null,LINK:evmBalances?.LINK||null,
      UNI:evmBalances?.UNI||null,QNT:evmBalances?.QNT||null,
      ARB:evmBalances?.ARB||null,
      WBNB:wrappedBalances?.WBNB||null,
      WPOL:wrappedBalances?.WPOL||null,
      WAVAX:wrappedBalances?.WAVAX||null,
      WETH:wrappedBalances?.WETH||null,
      SOL:nativeBalances?.SOL||null,XRP:nativeBalances?.XRP||null,
      TRX:nativeBalances?.TRX||null,DOGE:nativeBalances?.DOGE||null,
    });
  },[onSnapshot,owned,balances,evmBalances,wrappedBalances,nativeBalances]);

  const loading=status==='loading'||evmStatus==='loading'||nativeStatus==='loading';
  const stableBalance = asset => {
    if(!owned)return t.privyBalancesLoading;
    const record=balances?.[asset];
    if(record?.status==='verified')return formatAssetQuantity(record.balance,asset)+' '+asset;
    if(record?.status==='wallet_missing')return t.privyBalancesMissing;
    if(status==='privy-setup')return t.privyBalancesPrivySetup;
    if(status==='privy-failed')return t.privyBalancesPrivyFailed;
    return status==='loading'?t.privyBalancesLoading:t.privyBalancesUnavailable;
  };
  return <section className="mininex-stablecoin-holdings" aria-label={t.privyBalancesTitle}>
    <div className="mininex-stablecoin-tiles">
      {['USDC','USDT'].map(asset=><div className="mininex-stablecoin-tile" key={asset}
        role="group" aria-label={asset}>
        <span className={'mininex-stablecoin-glyph mininex-stablecoin-glyph--'+asset.toLowerCase()}
          aria-hidden="true">{asset==='USDC'?'$':'₮'}</span>
        <span className="mininex-stablecoin-details">
          <strong>{asset}</strong>
          <span className="mininex-stablecoin-value" role="status">{stableBalance(asset)}</span>
        </span>
        <button type="button" className="mininex-stablecoin-send"
          aria-label={(t.walletSendTitle||'Senden')+' '+asset}
          aria-expanded={sendStable===asset}
          onClick={()=>setSendStable(current=>current===asset?null:asset)}>
          <Send size={16} aria-hidden="true"/> {t.walletSendTitle||'Senden'}
        </button>
      </div>)}
    </div>
    {sendStable&&<div className="mininex-stablecoin-send-panel" key={userId+':'+sendStable}>
      <strong>{sendStable} · Ethereum Mainnet</strong>
      <WalletSend t={t} enabled={true} userId={userId}
        initialCoin={sendStable} lockedCoin initialOpen/>
    </div>}
    <button type="button" className="mininex-stablecoin-refresh"
      onClick={refresh} disabled={loading}
      title={t.privyBalancesRefresh} aria-label={t.privyBalancesRefresh}>
      <RefreshCcw size={16} aria-hidden="true"/>
    </button>
  </section>;

}
