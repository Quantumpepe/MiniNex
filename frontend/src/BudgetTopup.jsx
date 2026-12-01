import React,{useEffect,useRef,useState} from 'react';
import {API_BASE} from './data.js';

export function additionalAmount(value){
  return typeof value==='string'&&/^[1-9][0-9]*$/.test(value)&&Number.isSafeInteger(Number(value))?Number(value):null;
}

export default function BudgetTopup({asset,budget,revision,enabled,lang='de',onAdd,busy=false,pendingTarget=null,onConfirm}){
  const [amount,setAmount]=useState('');
  const [working,setWorking]=useState(false);
  const [error,setError]=useState('');
  const inFlight=useRef(false);
  const de=lang==='de';
  useEffect(()=>{setAmount('');setError('');},[asset]);
  const extra=additionalAmount(amount);
  const total=Number(budget)+Number(extra||0);
  const submit=async()=>{
    if(inFlight.current||busy||!enabled||(!pendingTarget&&(!extra||!Number.isFinite(total)||total>Number.MAX_SAFE_INTEGER)))return;
    inFlight.current=true;setWorking(true);setError('');
    try{
      if(pendingTarget)await onConfirm();
      else await onAdd(extra,budget,revision);
      setAmount('');
    }catch(e){setError(e?.message||(de?'Budgetänderung nicht bestätigt.':'Budget change not confirmed.'));}
    finally{inFlight.current=false;setWorking(false);}
  };
  if(!enabled)return null;
  return <div className="mininex-extra-replay-form" aria-label={asset+' '+(de?'Kapital hinzufügen':'Add capital')}>
    <div><span>{de?'Aktuelles Budget':'Current budget'}</span> <strong>{Number(budget).toLocaleString(de?'de-CH':'en-US',{maximumFractionDigits:6})} USD</strong></div>
    {!pendingTarget&&<label><span>{de?'Zusätzliches Kapital (USD)':'Additional capital (USD)'}</span>
      <input type="text" inputMode="numeric" value={amount} placeholder="500" disabled={busy||working}
        onChange={e=>setAmount(e.target.value)}/></label>}
    {(pendingTarget||extra)&&<div><span>{de?'Neues Gesamtbudget':'New total budget'}</span> <strong>{Number(pendingTarget||total).toLocaleString(de?'de-CH':'en-US',{maximumFractionDigits:6})} USD</strong></div>}
    <button type="button" className="privy-wallet-action" disabled={busy||working||(!pendingTarget&&!extra)}
      onClick={submit}>{working?(de?'Wird gespeichert …':'Saving …'):pendingTarget?(de?'Budgetfreigabe bestätigen':'Confirm budget authorization'):(de?'Kapital hinzufügen':'Add capital')}</button>
    {error&&<p role="alert" className="privy-wallet-description">{error}</p>}
  </div>;
}

export async function paperTopup({asset,extra,budget,getAccessToken}){
  const token=await getAccessToken();
  if(!token)throw Error('Login required');
  const response=await fetch(API_BASE+'/api/paper-budget/'+asset+'/add',{method:'POST',cache:'no-store',
    headers:{Authorization:'Bearer '+token,'Content-Type':'application/json',Accept:'application/json'},
    body:JSON.stringify({additional_usd:extra,expected_budget_usd:Number(budget)})});
  if(!response.ok)throw Error('Budget konnte nicht bestätigt werden / Budget not confirmed');
  const result=await response.json();
  if(result.asset!==asset||result.paper_only!==true||result.wallet_funds_used!==false||
    Number(result.demo_start_cash)!==Number(budget)+extra)throw Error('Budget not confirmed');
  return result;
}
