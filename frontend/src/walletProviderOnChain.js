// Keep the provider that initiated the switch: reacquiring it from a render's
// wallet object can restore that render's previous chain. Never retry a send.
export async function walletProviderOnChain(wallet,chainId,stillCurrent=()=>true,{timeoutMs=4000,pollMs=100}={}){
  const ensureCurrent=()=>{if(!stillCurrent())throw Error('WRONG_WALLET');};
  ensureCurrent();
  const provider=await wallet.getEthereumProvider();
  ensureCurrent();
  const matches=async()=>BigInt(await provider.request({method:'eth_chainId'}))===BigInt(chainId);
  if(await matches()){ensureCurrent();return provider;}
  ensureCurrent();
  await wallet.switchChain(chainId);
  ensureCurrent();
  // Some wallet providers acknowledge a switch before their RPC chain updates.
  // Check immediately, then wait only while the observed chain is still wrong.
  const deadline=Date.now()+timeoutMs;
  while(true){
    ensureCurrent();
    let timer;
    try{
      const ready=await Promise.race([
        matches(),
        new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('WRONG_NETWORK')),Math.max(0,deadline-Date.now()));}),
      ]);
      ensureCurrent();
      if(ready)return provider;
    }finally{clearTimeout(timer);}
    const remaining=deadline-Date.now();
    if(remaining<=0)throw Error('WRONG_NETWORK');
    await new Promise(resolve=>setTimeout(resolve,Math.min(pollMs,remaining)));
  }
}
