import {validOriginalNativeOrderHistory,nativeReceivedAmount} from './nativeLiveOrderHistoryRules.js';
export const LIVE_HOME_ASSETS=['BNB','POL','AVAX','LINK','QNT','UNI','ARB','ETH','BTC','SOL','XRP','TRX'];
const NATIVE=['BTC','SOL','XRP','TRX'];
const amountOk=v=>typeof v==='string'&&/^(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$/.test(v)&&Number(v)>0;
function entry(row,asset){
  if(row?.asset!==asset||row.onchain_finalized!==true||
      !['BUY','SELL'].includes(row.side)||!['USDC','USDT'].includes(row.stable)||
      !amountOk(row.spent_amount)||!amountOk(row.received_amount)||
      row.spent_asset!==(row.side==='BUY'?row.stable:asset)||
      row.received_asset!==(row.side==='BUY'?asset:row.stable)||
      typeof row.tx_hash!=='string'||Number.isNaN(Date.parse(row.created_at)))return null;
  return {id:asset+':'+row.tx_hash,kind:row.side==='BUY'?'LIVE_BUY':'LIVE_SELL',
      amount_usd:null,settlement_amount:row.side==='BUY'?row.spent_amount:row.received_amount,
      settlement_asset:row.stable,price_reference:null,realized_net_profit:null,
      at:row.created_at,created_at:row.created_at,asset};
}

export function parseLiveHomeHistory(data,scope){
  const assets=scope==='ALL'?LIVE_HOME_ASSETS:[scope];
  if(!assets.every(a=>LIVE_HOME_ASSETS.includes(a))||data?.mode!=='OWNER_LIVE_HOME_HISTORY_ONLY'||
      data.scope!==scope||data.includes_simulation!==false||!Array.isArray(data.sources))throw Error('Invalid LIVE history');
  const expected=new Set(assets.flatMap(a=>NATIVE.includes(a)?[a+':evm',a+':native']:[a+':evm']));
  const seen=new Set();let valid=0,truncated=false;const rows=[];
  for(const source of data.sources){
    const key=source?.asset+':'+source?.kind;
    if(!expected.has(key)||seen.has(key))throw Error('Unexpected history source');
    seen.add(key);
    if(source.status!=='ready')continue;
    const report=source.report,coin=source.asset;
    try{
      let entries;
      if(source.kind==='native'){
        if(!validOriginalNativeOrderHistory(report,coin))throw Error('Invalid native journal');
        entries=report.orders.filter(o=>o.destination_wallet_credited===true).map(o=>entry({
          asset:coin,side:o.side,stable:o.stable,onchain_finalized:true,
          spent_asset:o.original_input_asset,spent_amount:o.original_input_amount,
          received_asset:o.destination_asset,received_amount:nativeReceivedAmount(o),
          tx_hash:o.source_tx_hash,created_at:o.updated_at},coin));
      }else{
        if(report?.asset!==coin||report.mode!=='FINALIZED_EVM_REAL_FILLS_ONLY'||
            report.includes_simulation!==false||report.wallet_signing_authorized!==false||
            !Array.isArray(report.fills)||report.fills.length>20||
            typeof report.history_truncated!=='boolean')throw Error('Invalid finalized journal');
        entries=report.fills.map(row=>entry(row,coin));
      }
      if(entries.some(row=>!row))throw Error('Invalid finalized row');
      rows.push(...entries);valid++;truncated ||= report.history_truncated;
    }catch{/* Retain other sources and explicitly mark this source incomplete. */}
  }
  const trades=[...new Map(rows.map(row=>[row.id,row])).values()]
    .sort((a,b)=>Date.parse(b.at)-Date.parse(a.at)||a.id.localeCompare(b.id));
  return {trades:trades.slice(0,60),truncated:truncated||trades.length>60,
    status:valid===expected.size?'ready':valid?'partial':'error'};
}
