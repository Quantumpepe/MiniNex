import React,{useEffect,useState} from 'react';
import {recipientNetwork,readRecipients,saveRecipient,validRecipient} from './addressBook.js';
// Remount per account/network; selection only edits the address, never sends.
export default function RecipientAddress(props){
  return <AddressField key={props.userId+':'+recipientNetwork(props.coin)} {...props}/>;
}
function AddressField({t,userId,coin,value,onChange,disabled,placeholder,validate}){
  const network=recipientNetwork(coin);
  const [entries,setEntries]=useState([]),[name,setName]=useState('');
  const [valid,setValid]=useState(false),[message,setMessage]=useState('');
  const [dismissed,setDismissed]=useState('');
  useEffect(()=>{
    try{setEntries(readRecipients(userId,network));}
    catch{setMessage(t.addressBookLoadFailed);}
  },[userId,network,t]);
  useEffect(()=>{
    let active=true;setValid(false);setName('');setMessage('');
    Promise.resolve().then(()=>validate?validate(value):validRecipient(coin,value))
      .then(result=>{if(active)setValid(!!result);}).catch(()=>{});
    return()=>{active=false;};
  },[coin,value,validate]);
  const same=a=>network?.startsWith('evm:')?a.toLowerCase():a;
  const saved=entries.some(row=>same(row.address)===same(value));
  function save(){
    if(disabled||!valid||!name.trim())return;
    try{setEntries(saveRecipient(userId,network,{name,address:value}));setMessage(t.addressBookSaved);}
    catch{setMessage(t.addressBookSaveFailed);}
  }
  return <div className="mininex-recipient-address">
    <label><span>{t.addressBookTitle}</span>
      <select value="" disabled={disabled||!entries.length} onChange={event=>{
        const row=entries[Number(event.target.value)];if(row){onChange(row.address);setMessage('');}
      }}><option value="">{entries.length?t.addressBookChoose:t.addressBookEmpty}</option>
        {entries.map((row,i)=><option key={i} value={i}>{row.name} · {row.address}</option>)}
      </select>
    </label>
    <label><span>{t.walletSendRecipient}</span>
      <input value={value} disabled={disabled} placeholder={placeholder} autoComplete="off" spellCheck={false}
        onChange={event=>onChange(event.target.value.trim())}/>
    </label>
    {userId&&network&&valid&&!saved&&dismissed!==value&&<div className="mininex-swap-quote">
      <p>{t.addressBookAsk}</p>
      <label><span>{t.addressBookName}</span><input value={name} maxLength={80} disabled={disabled}
        onChange={event=>setName(event.target.value)} onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();save();}}}/></label>
      <button type="button" className="privy-wallet-action" disabled={disabled||!name.trim()} onClick={save}>{t.addressBookSave}</button>
      <button type="button" className="privy-wallet-action privy-wallet-action--secondary" disabled={disabled}
        onClick={()=>setDismissed(value)}>{t.addressBookSkip}</button>
      <p className="privy-wallet-description">{t.addressBookLocal}</p>
    </div>}
    {message&&<p role="status" className="privy-wallet-description">{message}</p>}
  </div>;
}
