import {WRAPPED_EVM_ASSETS} from './multicoinBalanceValidation.js';
import {exactNativeOwnerUnits,verifyOwnerEvmMinedTx} from './evmOwnerSwapPreparation.js';

const ADDRESS=/^0x[0-9a-fA-F]{40}$/;
export const TX_HASH=/^0x[0-9a-fA-F]{64}$/;
const WORD=/^0x[0-9a-fA-F]{64}$/;
const equal=(a,b)=>typeof a==='string'&&typeof b==='string'&&a.toLowerCase()===b.toLowerCase();
export const wrappedFor=asset=>Object.keys(WRAPPED_EVM_ASSETS).find(k=>WRAPPED_EVM_ASSETS[k].underlying===asset)||null;
export function conversionPair(from,to){
  const spec=WRAPPED_EVM_ASSETS[from];
  return spec&&spec.underlying===to?{symbol:from,...spec}:null;
}
export function conversionTransaction(symbol,wallet,amount){
  const spec=WRAPPED_EVM_ASSETS[symbol];
  if(!spec||!ADDRESS.test(wallet||''))throw Error('Invalid conversion');
  const units=exactNativeOwnerUnits(amount);
  if(units>=2n**256n)throw Error('Invalid conversion');
  return {from:wallet.toLowerCase(),to:spec.contract,value:'0x0',
    data:'0x2e1a7d4d'+units.toString(16).padStart(64,'0')};
}
export function nativeUnitsDisplay(units){
  const v=BigInt(units),w=v/10n**18n,f=(v%10n**18n).toString().padStart(18,'0').replace(/0+$/,'');
  return w.toString()+(f?'.'+f:'');
}
export async function checkConversion(provider,{symbol,wallet,amount}){
  const spec=WRAPPED_EVM_ASSETS[symbol],tx=conversionTransaction(symbol,wallet,amount);
  if(BigInt(await provider.request({method:'eth_chainId'}))!==BigInt(spec.chainId))throw Error('WRONG_NETWORK');
  const accounts=await provider.request({method:'eth_accounts'});
  if(!Array.isArray(accounts)||!accounts.some(a=>equal(a,wallet)))throw Error('WRONG_WALLET');
  const [balance,native,latest,pending]=await Promise.all([
    provider.request({method:'eth_call',params:[{to:spec.contract,data:'0x70a08231'+wallet.slice(2).toLowerCase().padStart(64,'0')},'latest']}),
    provider.request({method:'eth_getBalance',params:[wallet,'latest']}),
    provider.request({method:'eth_getTransactionCount',params:[wallet,'latest']}),
    provider.request({method:'eth_getTransactionCount',params:[wallet,'pending']}),
  ]);
  if(!WORD.test(balance)||BigInt(balance)<exactNativeOwnerUnits(amount))throw Error('INSUFFICIENT_WRAPPED');
  if(BigInt(latest)!==BigInt(pending))throw Error('PENDING_TRANSACTION');
  // Simulation and fee estimate are reads. The withdrawn coin cannot pay its own upfront gas.
  const gas=BigInt(await provider.request({method:'eth_estimateGas',params:[tx]}));
  const price=BigInt(await provider.request({method:'eth_gasPrice'}));
  if(gas<=0n||price<=0n||BigInt(native)<=gas*price)throw Error('INSUFFICIENT_GAS');
  return {tx,fee:nativeUnitsDisplay(gas*price),balance:nativeUnitsDisplay(BigInt(balance)),chainId:spec.chainId};
}
export function conversionKey({userId,symbol,wallet}){
  const spec=WRAPPED_EVM_ASSETS[symbol];
  if(typeof userId!=='string'||!userId.startsWith('did:privy:')||!spec||!ADDRESS.test(wallet||''))throw Error('Invalid conversion identity');
  return 'mininex:unwrap:v1:'+userId+':'+spec.chainId+':'+wallet.toLowerCase();
}
export function validateConversionRecord(record,context){
  if(!record||record.userId!==context.userId||record.symbol!==context.symbol||!equal(record.wallet,context.wallet)||
      !['submitting','submitted'].includes(record.state)||
      (record.state==='submitted'?!TX_HASH.test(record.hash||''):record.hash!==null))throw Error('INVALID_PENDING');
  const tx=conversionTransaction(record.symbol,record.wallet,record.amount);
  if(JSON.stringify(tx)!==JSON.stringify(record.tx))throw Error('INVALID_PENDING');
  return {...record,tx};
}
// Fail closed on corrupt storage: a malformed record must not unlock another send.
export function readConversion(storage,context){
  const raw=storage.getItem(conversionKey(context));
  return raw===null?null:validateConversionRecord(JSON.parse(raw),context);
}
export function writeConversion(storage,record){
  validateConversionRecord(record,record);
  const key=conversionKey(record),raw=JSON.stringify(record);
  storage.setItem(key,raw);
  if(storage.getItem(key)!==raw)throw Error('STORAGE_FAILED');
}
export async function submitConversion(provider,storage,context,amount,stillCurrent=()=>true){
  if(readConversion(storage,context))throw Error('PENDING_TRANSACTION');
  const plan=await checkConversion(provider,{symbol:context.symbol,wallet:context.wallet,amount});
  if(!stillCurrent())throw Error('CONTEXT_CHANGED');
  // Recheck after network I/O, immediately before persisting the send lock.
  if(readConversion(storage,context))throw Error('PENDING_TRANSACTION');
  let record={...context,amount,tx:plan.tx,state:'submitting',hash:null};
  writeConversion(storage,record);
  try{
    const hash=await provider.request({method:'eth_sendTransaction',params:[plan.tx]});
    if(!TX_HASH.test(hash||''))throw Error('UNKNOWN_SUBMISSION');
    record={...record,state:'submitted',hash};writeConversion(storage,record);
    return record;
  }catch(error){
    if(error?.code===4001||error?.code==='ACTION_REJECTED')storage.removeItem(conversionKey(context));
    else error.pendingConversion=record;
    throw error;
  }
}
export async function verifyConversionReceipt(provider,record,hash=record.hash){
  const spec=WRAPPED_EVM_ASSETS[record.symbol];
  if(!TX_HASH.test(hash||''))throw Error('INVALID_HASH');
  if(BigInt(await provider.request({method:'eth_chainId'}))!==BigInt(spec.chainId))throw Error('WRONG_NETWORK');
  const receipt=await provider.request({method:'eth_getTransactionReceipt',params:[hash]});
  if(!receipt)return null;
  const tx=await provider.request({method:'eth_getTransactionByHash',params:[hash]});
  verifyOwnerEvmMinedTx(tx,record.tx,hash,spec.chainId);
  if(!equal(receipt.transactionHash,hash)||!equal(receipt.from,record.wallet)||!equal(receipt.to,spec.contract)||
      !TX_HASH.test(receipt.blockHash||'')||!['0x0','0x1'].includes(receipt.status))throw Error('RECEIPT_MISMATCH');
  const block=await provider.request({method:'eth_getBlockByNumber',params:[receipt.blockNumber,false]});
  if(!block||!equal(block.hash,receipt.blockHash))return null;
  if(receipt.status==='0x0')return {reverted:true};
  // All four allowlisted wrappers emit Withdrawal(address,uint256).
  const topic='0x7fcf532c15f0a6db0bd6d0e038bea71d30d808c7d98cb3bf7268a95bf5081b65';
  const owner='0x'+record.wallet.slice(2).toLowerCase().padStart(64,'0');
  const amount=exactNativeOwnerUnits(record.amount);
  const matches=(receipt.logs||[]).filter(log=>!log.removed&&equal(log.address,spec.contract)&&
    log.topics?.length===2&&equal(log.topics[0],topic)&&equal(log.topics[1],owner)&&
    WORD.test(log.data)&&BigInt(log.data)===amount);
  if(matches.length!==1)throw Error('RECEIPT_MISMATCH');
  return {reverted:false};
}
