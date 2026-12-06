import {startPolling} from './polling.js';
import {useEffect,useState} from 'react';
import {API_BASE} from './data.js';
import {readCurrencyPreference,setDisplayCurrency,setDisplayRates,displayRate} from './displayCurrency.js';

export default function useDisplayCurrency(){
  const [currency,setCurrency]=useState(()=>{
    const value=readCurrencyPreference();
    setDisplayCurrency(value,{persist:false});
    return value;
  });
  const [reference,setReference]=useState(null);
  const [failed,setFailed]=useState(false);
  const chooseCurrency=code=>{
    if(setDisplayCurrency(code))setCurrency(code);
  };
  useEffect(()=>{
    let active=true;
    const sync=async signal=>{
      try{
        const response=await fetch(API_BASE+'/api/display-currency',{
          signal,headers:{Accept:'application/json'},cache:'no-store'});
        if(!response.ok)throw Error('FX unavailable');
        const data=await response.json();
        if(active&&!signal.aborted){
          if(!setDisplayRates(data))throw Error('Invalid FX rates');
          setReference(data);setFailed(false);
        }
      }catch{if(active&&!document.hidden)setFailed(true);}
    };
    const stop=startPolling(sync,3600000,{timeout:10000});
    return()=>{active=false;stop();};
  },[]);
  return {currency,chooseCurrency,reference,failed,available:displayRate(currency)!==null};
}
