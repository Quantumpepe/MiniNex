import {sendAssetSpec,validSendAddress} from './walletSendRules.js';
import {validXrplMainnetAddress} from './xrpAdaWalletAddresses.js';
const BASE58='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
export const recipientNetwork=coin=>sendAssetSpec(coin)?'evm:'+sendAssetSpec(coin).chainId:
  ({BTC:'bitcoin',SOL:'solana',XRP:'xrpl',TRX:'tron'}[coin]||null);
const key=(user,network)=>typeof user==='string'&&user.startsWith('did:privy:')&&network
  ?'mininex:address-book:v1:'+encodeURIComponent(user)+':'+network:null;
const clean=row=>row&&typeof row.name==='string'&&row.name.trim().length>0&&row.name.length<=80&&
  typeof row.address==='string'&&row.address.length<=128&&!/\s/.test(row.address);
export function readRecipients(user,network,storage=globalThis.localStorage){
  const k=key(user,network);if(!k)return [];
  const raw=storage?.getItem(k);if(!raw)return [];
  const value=JSON.parse(raw);
  if(value.version!==1||!Array.isArray(value.entries)||!value.entries.every(clean))throw Error('Invalid address book');
  return value.entries;
}
export function saveRecipient(user,network,entry,storage=globalThis.localStorage){
  const k=key(user,network);if(!k||!clean(entry)||!storage)throw Error('Cannot save address');
  const entries=readRecipients(user,network,storage);
  const same=a=>network.startsWith('evm:')?a.toLowerCase():a;
  const next=entries.filter(row=>same(row.address)!==same(entry.address));
  next.push({name:entry.name.trim(),address:entry.address});
  storage.setItem(k,JSON.stringify({version:1,entries:next}));return next;
}
export function removeRecipient(user,network,address,storage=globalThis.localStorage){
  const k=key(user,network);
  if(!k||typeof address!=='string'||!address||!storage)throw Error('Cannot remove address');
  const same=a=>network.startsWith('evm:')?a.toLowerCase():a;
  const next=readRecipients(user,network,storage).filter(row=>same(row.address)!==same(address));
  storage.setItem(k,JSON.stringify({version:1,entries:next}));
  return next;
}
export async function validRecipient(coin,value){
  if(sendAssetSpec(coin))return validSendAddress(value);
  if(coin==='XRP')return validXrplMainnetAddress(value);
  if(!['SOL','TRX'].includes(coin)||typeof value!=='string'||value.length>44||!value)return false;
  let number=0n;
  for(const char of value){const i=BASE58.indexOf(char);if(i<0)return false;number=number*58n+BigInt(i);}
  const hex=number?number.toString(16).padStart(Math.ceil(number.toString(16).length/2)*2,'0'):'';
  const leading=value.match(/^1*/)[0].length;
  const bytes=new Uint8Array(leading+hex.length/2);
  for(let i=0;i<hex.length;i+=2)bytes[leading+i/2]=parseInt(hex.slice(i,i+2),16);
  if(coin==='SOL')return bytes.length===32;
  if(bytes.length!==25||bytes[0]!==65)return false;
  try{
    const first=await crypto.subtle.digest('SHA-256',bytes.slice(0,21));
    const hash=new Uint8Array(await crypto.subtle.digest('SHA-256',first));
    return [0,1,2,3].every(i=>hash[i]===bytes[21+i]);
  }catch{return false;}
}
