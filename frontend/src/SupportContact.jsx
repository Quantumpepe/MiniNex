import React,{useState,useRef} from 'react';
import {ArrowLeft,Mail} from 'lucide-react';
import {usePrivy} from '@privy-io/react-auth';
import {API_BASE} from './data.js';

export default function SupportContact({lang,onBack}){
 const de=lang==='de';
 const {authenticated,getAccessToken,login,ready}=usePrivy();
 const [busy,setBusy]=useState(false),[status,setStatus]=useState('');
 const sending=useRef(false);
 async function submit(e){
  e.preventDefault();
  if(sending.current||!authenticated)return;
  const form=e.currentTarget,fields=new FormData(form);
  sending.current=true;setBusy(true);setStatus('');
  try{
   const token=await getAccessToken();if(!token)throw Error();
   const bytes=crypto.getRandomValues(new Uint8Array(24));
   const request_id=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
   const res=await fetch(API_BASE+'/api/support/contact',{method:'POST',headers:{'Content-Type':'application/json',Authorization:'Bearer '+token},body:JSON.stringify({name:fields.get('name'),email:fields.get('email'),topic:fields.get('topic'),message:fields.get('message'),request_id}),signal:AbortSignal.timeout(30000)});
   const body=await res.json();if(!res.ok||body.ok!==true)throw Error();
   form.reset();setStatus(de?'Nachricht zum Versand angenommen.':'Message accepted for delivery.');
  }catch{setStatus(de?'Versand nicht bestätigt. Bitte später erneut versuchen.':'Delivery not confirmed. Please try again later.')}
  finally{sending.current=false;setBusy(false)}
 }
 return <section className="panel settings-panel support-contact-page">
  <button type="button" className="support-back" onClick={onBack} disabled={busy}><ArrowLeft size={18}/> {de?'Zurück':'Back'}</button>
  <h1><Mail size={24}/> {de?'MiniNex Kontakt':'MiniNex contact'}</h1>
  <form className="support-contact-form" onSubmit={submit}>
   <p>{de?'Deine Anfrage wird automatisch MiniNex zugeordnet. Keine Passwörter, privaten Schlüssel oder Wiederherstellungswörter senden.':'Your enquiry is automatically labelled MiniNex. Never send passwords, private keys or recovery phrases.'}</p>
   {!authenticated&&<><p role="status">{de?'Bitte zuerst anmelden.':'Please sign in first.'}</p><button type="button" className="support-contact-toggle" disabled={!ready} onClick={()=>login()}>{de?'Anmelden':'Sign in'}</button></>}
   <fieldset disabled={busy||!authenticated}>
    <label>{de?'Name':'Name'}<input name="name" autoComplete="name" maxLength={120} required/></label>
    <label>{de?'Deine E-Mail':'Your email'}<input name="email" type="email" autoComplete="email" maxLength={254} required/></label>
    <label>{de?'Kategorie':'Category'}<select name="topic"><option value="general">{de?'Allgemein':'General'}</option><option value="support">Support</option><option value="business">{de?'Geschäftlich':'Business'}</option><option value="security">{de?'Sicherheit':'Security'}</option></select></label>
    <label>{de?'Nachricht':'Message'}<textarea name="message" rows={4} minLength={10} maxLength={4000} required/></label>
    <button type="submit" className="support-contact-toggle">{busy?(de?'Wird gesendet…':'Sending…'):(de?'Nachricht senden':'Send message')}</button>
   </fieldset><p role="status" aria-live="polite">{status}</p>
  </form>
 </section>
}
