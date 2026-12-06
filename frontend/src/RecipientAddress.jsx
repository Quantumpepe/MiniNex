import React,{useEffect,useState} from 'react';
import {Trash2} from 'lucide-react';
import {recipientNetwork,readRecipients,saveRecipient,removeRecipient,validRecipient} from './addressBook.js';
// Remount per account/network; selection only edits the address, never sends.
export default function RecipientAddress(props){
  return <AddressField key={props.userId+':'+recipientNetwork(props.coin)} {...props}/>;
}
function AddressField({t,userId,coin,value,onChange,disabled,placeholder,validate}){
  const network=recipientNetwork(coin);
  const [entries,setEntries]=useState([]),[name,setName]=useState('');
  const [valid,setValid]=useState(false),[message,setMessage]=useState('');
  const [dismissed,setDismissed]=useState('');
  const [search,setSearch]=useState('');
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
  function remove(row){
    if(disabled||!window.confirm(t.addressBookDeleteConfirm+'\n'+row.name+'\n'+row.address))return;
    try{
      setEntries(removeRecipient(userId,network,row.address));
      setSearch('');setMessage(t.addressBookDeleted);
    }catch{setMessage(t.addressBookDeleteFailed);}
  }
  return <div className="mininex-recipient-address">
    <div className="mininex-recipient-picker">
      <span className="mininex-recipient-caption">{t.addressBookTitle}</span>
      {disabled||!entries.length?<button type="button" disabled className="mininex-recipient-trigger">
        {entries.length?t.addressBookChoose:t.addressBookEmpty}
      </button>:<details onToggle={event=>{if(!event.currentTarget.open)setSearch('');}}>
        <summary className="mininex-recipient-trigger">{t.addressBookChoose}<span aria-hidden="true">▾</span></summary>
        <div className="mininex-recipient-menu">
          {entries.length>5&&<input type="search" value={search} aria-label={t.addressBookSearch}
            placeholder={t.addressBookSearch} onChange={event=>setSearch(event.target.value)}
            onKeyDown={event=>{if(event.key==='Enter')event.preventDefault();}}/>}
          <div className="mininex-recipient-options">
            {entries.filter(row=>(row.name+' '+row.address).toLowerCase().includes(search.trim().toLowerCase()))
              .map(row=><div key={row.address} className="mininex-recipient-row">
                <button type="button" className="mininex-recipient-option"
                  aria-label={row.name+' · '+row.address} title={row.name+' · '+row.address}
                  onClick={event=>{onChange(row.address);setMessage('');event.currentTarget.closest('details').open=false;}}>
                  <span>{row.name}</span><small>{row.address.slice(0,6)}…{row.address.slice(-4)}</small>
                </button>
                <button type="button" className="mininex-recipient-delete" disabled={disabled}
                  aria-label={t.addressBookDelete+' · '+row.name+' · '+row.address}
                  title={t.addressBookDelete} onClick={()=>remove(row)}>
                  <Trash2 size={16} aria-hidden="true"/>
                </button>
              </div>)}
            {!entries.some(row=>(row.name+' '+row.address).toLowerCase().includes(search.trim().toLowerCase()))&&
              <p role="status">{t.addressBookNoMatch}</p>}
          </div>
        </div>
      </details>}
    </div>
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
