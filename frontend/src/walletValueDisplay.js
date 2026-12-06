// Never present an incomplete wallet valuation as the wallet's total.
export function walletValueDisplay(summary,status,lang='en') {
  const complete=summary?.valuationAvailable===true&&summary?.incomplete!==true;
  if(complete&&Number.isFinite(summary.equity)) {
    const cached=summary.cached||summary.missingCoverage;
    return {value:summary.equity,message:cached?(lang==='de'?'Letzter bekannter Stand':'Last known balance'):''};
  }
  const loading=status==='loading'||status==='refreshing'||status==='idle';
  return {value:null,message:loading
    ?(lang==='de'?'Guthaben wird geladen':'Loading balance')
    :(lang==='de'?'Guthaben derzeit nicht vollständig abrufbar':'Balance currently unavailable')};
}
