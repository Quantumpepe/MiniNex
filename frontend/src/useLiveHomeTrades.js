import {useEffect,useRef,useState} from 'react';
import {usePrivy} from '@privy-io/react-auth';
import {API_BASE} from './data.js';
import {LIVE_HOME_ASSETS,parseLiveHomeHistory} from './liveHomeHistory.js';
import {startPolling} from './polling.js';

export default function useLiveHomeTrades(liveVisible,homeVisible,refreshNonce,asset,showAll=false){
  const {ready,authenticated,user,getAccessToken}=usePrivy();
  const tokenRef=useRef(getAccessToken);tokenRef.current=getAccessToken;
  const [state,setState]=useState({trades:[],status:'idle'});
  const did=user?.id||null;
  const scope=showAll?'ALL':asset;
  const enabled=liveVisible&&homeVisible&&ready&&authenticated&&!!did&&LIVE_HOME_ASSETS.includes(asset);
  useEffect(()=>{
    let active=true;
    setState({trades:[],status:enabled?'loading':'idle',did,scope});
    if(!enabled)return()=>{active=false;};
    const stop=startPolling(async signal=>{
      try{
        const token=await tokenRef.current();
        if(!active||signal.aborted)return;
        if(!token)throw Error('Login required');
        const response=await fetch(API_BASE+'/api/live/home-history?scope='+encodeURIComponent(scope),{
          method:'GET',cache:'no-store',signal,
          headers:{Authorization:'Bearer '+token,Accept:'application/json'},
        });
        if(!response.ok)throw Error('Live history unavailable');
        const result=parseLiveHomeHistory(await response.json(),scope);
        if(active&&!signal.aborted)setState({...result,did,scope});
      }catch{if(active&&!document.hidden)setState({trades:[],status:'error',did,scope});}
    },15000);
    return()=>{active=false;stop();};
  },[enabled,did,scope,refreshNonce]);
  // Account/view changes hide old private rows before effect cleanup runs.
  return enabled&&state.did===did&&state.scope===scope?state:{trades:[],status:enabled?'loading':'idle'};
}
