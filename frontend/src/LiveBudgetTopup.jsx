import {startPolling} from './polling.js';
import React,{useEffect,useRef,useState} from 'react';
import {useSignMessage,useSigners} from '@privy-io/react-auth';
import {API_BASE} from './data.js';
import BudgetTopup from './BudgetTopup.jsx';
import {authorizeCentralEvmWalletCoin,centralWalletHasCoin} from './centralEvmWalletFlow.js';

export async function confirmLiveBudget({asset,state,address,request,addSigners,signMessage}){
  if(state?.status!=='APPROVAL_REQUIRED'||!['USDC','USDT'].includes(state.stable))throw Error('No pending budget increase');
  const grant=await authorizeCentralEvmWalletCoin({asset,stable:state.stable,address,request,addSigners,signMessage});
  if(!centralWalletHasCoin(grant,asset))throw Error('Budget approval not verified');
  const result=await request('/api/live/budget/'+asset);
  if(result?.status!=='READY'||Number(result.budget_usd)!==Number(state.target_budget_usd)||
     result.revision!==state.target_revision)throw Error('New budget not independently confirmed');
  return result;
}

export default function LiveBudgetTopup({asset,address,enabled,getAccessToken,lang,userId}){
  const {signMessage}=useSignMessage();
  const {addSigners}=useSigners();
  const [state,setState]=useState(null);
  const generation=useRef(0);
  const busy=useRef(false);
  const mutation=useRef(0);
  const request=async(path,method='GET',body,signal)=>{
    const token=await getAccessToken();
    signal?.throwIfAborted();
    if(!token)throw Error('Login required');
    const response=await fetch(API_BASE+path,{method,cache:'no-store',signal,
      headers:{Authorization:'Bearer '+token,Accept:'application/json',...(body?{'Content-Type':'application/json'}:{})},
      ...(body?{body:JSON.stringify(body)}:{})});
    if(!response.ok){
      let detail;
      try{detail=(await response.json()).detail;}catch{}
      throw Error(typeof detail==='string'?detail:'Budget authorization unavailable');
    }
    return response.json();
  };
  useEffect(()=>{
    const id=++generation.current;
    setState(null);
    if(!enabled||!address||!userId)return;
    const refresh=async signal=>{
      if(busy.current)return;
      const version=mutation.current;
      try{
        const result=await request('/api/live/budget/'+asset,'GET',undefined,signal);
        if(!signal.aborted&&version===mutation.current&&id===generation.current&&!busy.current&&result.asset===asset)setState(result);
      }catch{}
    };
    const stop=startPolling(refresh,20000);
    return()=>{generation.current++;stop();};
  },[asset,address,enabled,userId,getAccessToken]);
  const confirm=async(pending)=>{
    const result=await confirmLiveBudget({asset,state:pending,address,request,addSigners,signMessage});
    setState(result);
  };
  const run=async(action)=>{
    if(busy.current)return;
    mutation.current++;
    busy.current=true;
    try{await action();}
    catch(error){
      try{const result=await request('/api/live/budget/'+asset);setState(result);}catch{}
      throw error;
    }finally{busy.current=false;}
  };
  if(!state||!['READY','APPROVAL_REQUIRED'].includes(state.status))return null;
  return <section className="mininex-extra-replay" aria-label={asset+' LIVE budget'}>
    <BudgetTopup asset={asset} budget={state.budget_usd} revision={state.revision}
      enabled={enabled} lang={lang} pendingTarget={state.status==='APPROVAL_REQUIRED'?state.target_budget_usd:null}
      onConfirm={()=>run(()=>confirm(state))}
      onAdd={(extra,budget,revision)=>run(async()=>{
        const pending=await request('/api/live/budget/'+asset+'/add','POST',{
          additional_usd:extra,expected_budget_usd:String(budget),expected_revision:revision});
        if(pending.status!=='APPROVAL_REQUIRED'||pending.asset!==asset||
           Number(pending.target_budget_usd)!==Number(budget)+extra)throw Error('Budget increase not confirmed');
        setState(pending);
        await confirm(pending);
      })}/>
    {state.status==='APPROVAL_REQUIRED'&&<p role="status" className="privy-wallet-description">
      {lang==='de'?'Das zusätzliche Budget wartet auf deine Privy-Freigabe.':'Additional capital is awaiting your Privy approval.'}
    </p>}
  </section>;
}
