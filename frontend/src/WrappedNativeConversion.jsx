import React,{useEffect,useRef,useState} from 'react';
import {useWallets} from '@privy-io/react-auth';
import {API_BASE} from './data.js';
import {WRAPPED_EVM_ASSETS} from './multicoinBalanceValidation.js';
import {notifyConfirmedWalletTransfer} from './walletBalanceRefresh.js';
import {exactNativeOwnerUnits} from './evmOwnerSwapPreparation.js';
import {checkConversion,conversionKey,readConversion,submitConversion,verifyConversionReceipt,TX_HASH} from './wrappedNativeConversion.js';

export default function WrappedNativeConversion({symbol,amount,userId,expectedAddress,enabled,getAccessToken,lang,onLock}){
  const {wallets}=useWallets(),spec=WRAPPED_EVM_ASSETS[symbol],de=lang==='de';
  const wallet=wallets.find(w=>w.walletClientType==='privy'&&w.address?.toLowerCase()===expectedAddress?.toLowerCase());
  const context={symbol,userId,wallet:wallet?.address};
  const [plan,setPlan]=useState(null),[pending,setPending]=useState(null),[busy,setBusy]=useState(false);
  const [message,setMessage]=useState(''),[blocked,setBlocked]=useState(false),[hash,setHash]=useState('');
  const running=useRef(false),mounted=useRef(true),generation=useRef(0);
  const texts={
    WRONG_NETWORK:de?'Falsches Netzwerk.':'Wrong network.',
    WRONG_WALLET:de?'Wallet-Zuordnung stimmt nicht.':'Wallet identity differs.',
    INSUFFICIENT_WRAPPED:de?'Verpackter Bestand reicht nicht aus.':'Insufficient wrapped balance.',
    INSUFFICIENT_GAS:de?'Für die Netzwerkgebühr fehlt Guthaben im normalen Coin.':'Native coin balance is insufficient for the network fee.',
    PENDING_TRANSACTION:de?'Zuerst die bereits laufende Wallet-Transaktion abschließen.':'Finish the pending wallet transaction first.',
    ACTIVE_TRADING:de?'Für diesen Coin läuft noch ein Handel oder Auftrag. Erst abschließen oder pausieren.':'Trading or an order is still active for this coin. Finish or pause it first.',
    INVALID_PENDING:de?'Gespeicherter Vorgang muss geprüft werden. Keine neue Transaktion gesendet.':'Saved operation needs review. No new transaction sent.',
    RECEIPT_MISMATCH:de?'Transaktion passt nicht zur gewählten Rückumwandlung.':'Transaction does not match this conversion.',
  };
  const errorText=e=>texts[e?.message]||(de?'Prüfung nicht möglich. Bitte erneut prüfen.':'Verification unavailable. Please check again.');
  const uncertain=de?'Übermittlung unklar. Nicht erneut senden. Vorhandene Transaktion anhand ihrer ID prüfen.':'Submission uncertain. Do not send again. Check the existing transaction by its ID.';
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;generation.current++;};},[]);
  useEffect(()=>{generation.current++;setPlan(null);},[amount]);
  useEffect(()=>{
    if(!enabled||!wallet)return;
    try{const saved=readConversion(localStorage,context);if(saved){setPending(saved);onLock(true);}}
    catch{setBlocked(true);setMessage(texts.INVALID_PENDING);onLock(true);}
  },[enabled,userId,symbol,wallet?.address]);
  async function provider(){
    if(!enabled||!wallet||!userId)throw Error('WRONG_WALLET');
    let p=await wallet.getEthereumProvider();
    if(BigInt(await p.request({method:'eth_chainId'}))!==BigInt(spec.chainId)){
      await wallet.switchChain(spec.chainId);p=await wallet.getEthereumProvider();
    }
    if(BigInt(await p.request({method:'eth_chainId'}))!==BigInt(spec.chainId))throw Error('WRONG_NETWORK');
    return p;
  }
  async function tradingIsIdle(){
    const token=await getAccessToken();
    if(!token)throw Error('WRONG_WALLET');
    const read=async path=>{const r=await fetch(API_BASE+path,{headers:{Authorization:'Bearer '+token},cache:'no-store',signal:AbortSignal.timeout(15000)});if(!r.ok)throw Error('STATUS_UNAVAILABLE');return r.json();};
    const state=await read('/api/wallet/wrapped-conversion-status/'+spec.underlying);
    if(state.mode!=='OWNER_WRAPPED_CONVERSION_STATUS_ONLY'||state.asset!==spec.underlying||
       state.signing_authorized!==false||typeof state.trading_or_orders_active!=='boolean')throw Error('STATUS_UNAVAILABLE');
    if(state.trading_or_orders_active)throw Error('ACTIVE_TRADING');
  }
  async function prepare(){
    if(running.current||pending||blocked||!wallet)return;
    const id=++generation.current;running.current=true;setBusy(true);onLock(true);setMessage('');setPlan(null);
    try{
      const saved=readConversion(localStorage,context);
      if(saved){setPending(saved);setBlocked(true);return;}
      exactNativeOwnerUnits(amount);await tradingIsIdle();
      const next=await checkConversion(await provider(),{symbol,wallet:wallet.address,amount});
      if(mounted.current&&generation.current===id)setPlan({...next,amount});
    }catch(e){if(mounted.current)setMessage(errorText(e));}
    finally{running.current=false;if(mounted.current){setBusy(false);try{onLock(!!readConversion(localStorage,context));}catch{setBlocked(true);onLock(true);}}}
  }
  async function confirm(){
    if(running.current||pending||blocked||!plan||plan.amount!==amount)return;
    running.current=true;setBusy(true);onLock(true);setMessage('');
    try{
      await tradingIsIdle();
      const p=await provider();
      if(!mounted.current)throw Error('WRONG_WALLET');
      if(!navigator.locks)throw Error('LOCK_UNAVAILABLE');
      const record=await navigator.locks.request(conversionKey(context),{ifAvailable:true},async lock=>{
        if(!lock)throw Error('PENDING_TRANSACTION');
        return submitConversion(p,localStorage,context,plan.amount,()=>mounted.current);
      });
      if(mounted.current){setPending(record);setHash(record.hash);setPlan(null);}
    }catch(e){
      if(e?.pendingConversion){if(mounted.current){setPending(e.pendingConversion);setMessage(uncertain);}}
      else if(mounted.current){
        setMessage(e?.code===4001||e?.code==='ACTION_REJECTED'
          ?(de?'In der Wallet abgebrochen.':'Cancelled in wallet.'):errorText(e));
        try{const saved=readConversion(localStorage,context);setPending(saved);onLock(!!saved);}
        catch{setBlocked(true);onLock(true);setMessage(texts.INVALID_PENDING);}
      }
    }finally{running.current=false;if(mounted.current)setBusy(false);}
  }
  async function check(hashToCheck=pending?.hash){
    if(!pending||running.current||!TX_HASH.test(hashToCheck||''))return;
    running.current=true;setBusy(true);
    try{
      const result=await verifyConversionReceipt(await provider(),pending,hashToCheck);
      if(!result){setMessage(de?'Noch nicht auf der Blockchain bestätigt.':'Not yet confirmed on-chain.');return;}
      localStorage.removeItem(conversionKey(context));
      notifyConfirmedWalletTransfer(userId,spec.underlying,hashToCheck);
      if(mounted.current){setPending(null);setPlan(null);setBlocked(false);onLock(false);setMessage(result.reverted
        ?(de?'Transaktion fehlgeschlagen. Nur Netzwerkgebühren angefallen.':'Transaction reverted. Network fees were charged.')
        :(de?'Rückumwandlung bestätigt. Wallet-Bestand wird aktualisiert.':'Conversion confirmed. Refreshing wallet balance.'));}
    }catch(e){if(mounted.current)setMessage(errorText(e));}
    finally{running.current=false;if(mounted.current)setBusy(false);}
  }
  useEffect(()=>{
    if(!pending?.hash)return;
    let timer,active=true;const poll=async()=>{await check(pending.hash);if(active&&mounted.current)timer=setTimeout(poll,12000);};
    timer=setTimeout(poll,1000);return()=>{active=false;clearTimeout(timer);};
  },[pending?.hash]);
  if(!enabled||!wallet)return <p role="status">{de?'Wallet noch nicht verfügbar.':'Wallet not yet available.'}</p>;
  return <div className="mininex-swap-quote">
    <p>{de?'Rückumwandlung':'Unwrap'}: 1 {symbol} = 1 {spec.underlying} · {({ETH:'Ethereum',BNB:'BNB Smart Chain',POL:'Polygon',AVAX:'Avalanche'})[spec.underlying]}</p>
    <small>{de?'Nur Netzwerkgebühren, kein Verkauf und keine Handelsgebühr.':'Network fees only; no sale or trading fee.'}</small>
    {!pending&&!blocked&&!plan&&<button type="button" className="privy-wallet-action" disabled={busy||!amount} onClick={prepare}>{de?'Rückumwandlung prüfen':'Check conversion'}</button>}
    {plan&&!pending&&<>
      <p>{plan.amount} {symbol} → {plan.amount} {spec.underlying}</p>
      <p>{de?'Geschätzte Netzwerkgebühr':'Estimated network fee'}: {plan.fee} {spec.underlying}</p>
      <button type="button" className="privy-wallet-action" disabled={busy} onClick={confirm}>{de?'In Wallet bestätigen':'Confirm in wallet'}</button>
    </>}
    {pending&&<>
      <p role="status">{pending.hash?(de?'Transaktion gesendet. Bestätigung wird geprüft.':'Transaction sent. Checking confirmation.'):uncertain}</p>
      {!pending.hash&&<label>{de?'Transaktions-ID':'Transaction ID'}<input value={hash} onChange={e=>setHash(e.target.value.trim())}/></label>}
      <button type="button" className="privy-wallet-action" disabled={busy||!TX_HASH.test(pending.hash||hash)} onClick={()=>check(pending.hash||hash)}>{de?'Bestehende Transaktion prüfen':'Check existing transaction'}</button>
    </>}
    {busy&&<p role="status">{de?'Wird geprüft …':'Checking…'}</p>}
    {message&&<p role="status">{message}</p>}
  </div>;
}
