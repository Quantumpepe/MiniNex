import React, {useEffect, useState} from 'react';
import {usePrivy, useWallets} from '@privy-io/react-auth';
import {useCreateWallet as useCreateExtendedWallet} from '@privy-io/react-auth/extended-chains';
import {Copy, LockKeyhole, ShieldCheck, Wallet} from 'lucide-react';
import {PRIVY_APP_ID} from './privyConfig.js';
import {API_BASE,formatAssetQuantity,formatAssetMoney} from './data.js';
import {coinMarketSnapshot} from './coins.js';
import {combineVerifiedNativeAndWrapped} from './walletPortfolio.js';
import TradingSetupPreview from './TradingSetupPreview.jsx';
import AssetPaperControl from './AssetPaperControl.jsx';
import WalletBalances from './WalletBalances.jsx';
import LiveEthControls from './LiveEthControls.jsx';
import EvmFeeAutoOwnerConsent from './EvmFeeAutoOwnerConsent.jsx';
import EvmLiveOwnerControls from './EvmLiveOwnerControls.jsx';
import WrappedSpotOwnerControls from './WrappedSpotOwnerControls.jsx';
import LiveBudgetTopup from './LiveBudgetTopup.jsx';
import ManualSwapPreview from './ManualSwapPreview.jsx';
import WalletSend from './WalletSend.jsx';
import BtcSendEntry from './BtcSendEntry.jsx';
import SolanaSend from './SolanaSend.jsx';
import NativeSendEntry from './NativeSendEntry.jsx';
import XrpSend from './XrpSend.jsx';
import TrxSend from './TrxSend.jsx';
import {useAdditionalCoinWallets} from './useAdditionalCoinWallets.js';
import {evmNetworkAddress,validEvmAddress} from './nativeCoinAddresses.js';
import {linkedVerifiedNativeAddress} from './xrpAdaWalletAddresses.js';
import {linkedVerifiedDogecoinAddress} from './dogeWalletAddress.js';
import {useXrplWallet} from './useXrplWallet.js';


// Copies the complete public address. It never invokes a wallet signer or
// enables deposits; a copy failure is explicitly shown to the user.
function CopyWalletAddress({address, network, t}) {
  const [copyStatus,setCopyStatus] = useState('idle');
  const [showFull,setShowFull] = useState(false);
  useEffect(()=>{setCopyStatus('idle');setShowFull(false);},[address]);
  if(!address) return null;
  const copyAddress = async () => {
    try {
      if (!navigator?.clipboard?.writeText) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(address);
      setCopyStatus('copied');
    } catch {
      setCopyStatus('failed');
    }
  };
  return <div className="privy-copy-address">
    <strong className="privy-wallet-network">{network}</strong>
    {showFull && <div className="privy-wallet-address"
      style={{overflowWrap:'anywhere',wordBreak:'break-all'}} aria-label={t.privyFullAddress}>{address}</div>}
    <div style={{display:'flex',flexWrap:'wrap',gap:8}}>
      <button type="button" className="privy-wallet-action privy-wallet-action--secondary"
        onClick={()=>setShowFull(v=>!v)} aria-expanded={showFull}>
        {showFull ? t.privyHideAddress : t.privyShowAddress}
      </button>
      <button type="button" className="privy-wallet-action privy-wallet-action--secondary"
        onClick={copyAddress} aria-label={t.privyCopyAddress}>
        <Copy size={18} aria-hidden="true"/>
      </button>
    </div>
    <div className="privy-wallet-description" role="status" aria-live="polite">
      {copyStatus==='copied' ? t.privyAddressCopied :
       copyStatus==='failed' ? t.privyCopyFailed : ''}
    </div>
  </div>;
}

// Read-only DOGE placeholder until a verified native signer/custody provider
// is available. The address must be linked to the authenticated Privy user
// and pass native Dogecoin Base58Check validation; never reuse BTC/EVM keys.
function ReadOnlyDogecoinWallet({user,enabled,t}) {
  const [state,setState]=useState({userId:null,address:null});
  // Stable record fingerprint avoids repeatedly resetting the address when
  // Privy refreshes an unchanged linkedAccounts array.
  const dogeAccountsKey=JSON.stringify((user?.linkedAccounts||[])
    .filter(a=>a?.type==='wallet'&&a?.chainType==='dogecoin')
    .map(a=>[a.walletClientType,a.address])
    .sort((x,y)=>String(x[1]).localeCompare(String(y[1]))));
  useEffect(()=>{
    let active=true;
    setState({userId:null,address:null});
    if(!enabled||!user?.id)return()=>{active=false;};
    const id=user.id;
    linkedVerifiedDogecoinAddress(user).then(address=>{
      if(active)setState({userId:id,address});
    }).catch(()=>{
      if(active)setState({userId:id,address:null});
    });
    return()=>{active=false;};
  },[enabled,user?.id,dogeAccountsKey]);
  const address=enabled&&state.userId===user?.id?state.address:null;
  return <div className="mininex-coin-wallet-address" role="group"
    aria-label={'DOGE '+t.privyFullAddress}>
    {address
      ? <CopyWalletAddress address={address} network="Dogecoin Mainnet" t={t}/>
      : <div role="status" className="privy-wallet-description">
          {t.coinAddressPending}
        </div>}
    <p className="privy-wallet-description">{t.coinAddressReadOnly}</p>
  </div>;
}

function formatHwmUsd(value) {
  if (value === null || value === undefined || value === '') return '—';
  const amount = Number(value);
  return Number.isFinite(amount) && amount >= 0
    ? amount.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})
    : '—';
}


const isNativeBtcAddress = (address) =>
  typeof address === 'string' &&
  /^(?:bc1q[ac-hj-np-z02-9]{38,59}|bc1p[ac-hj-np-z02-9]{58}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})$/.test(address);

function findNativeBtcWallet(user) {
  return (user?.linkedAccounts || []).find(account =>
    account?.type === 'wallet' && account?.chainType === 'bitcoin-segwit' &&
    isNativeBtcAddress(account.address)
  );
}

// This component is mounted only after Privy identity and account persistence
// are confirmed. No BTC signing, transactions or transfers are enabled.
function useNativeBtcWallet(user, enabled) {
  const {createWallet} = useCreateExtendedWallet();
  // Keep provisioning mounted while the wallet page is open even if no coin
  // details are expanded. Never reuse a newly-created address across accounts.
  const [createdWallet,setCreatedWallet] = useState(null);
  const [state,setState] = useState('checking');
  const [retry,setRetry] = useState(0);
  const attemptedFor = React.useRef(null);
  const existing = findNativeBtcWallet(user);
  const createdForUser = createdWallet?.userId===user?.id
    ? createdWallet.wallet : null;
  const address = existing?.address ||
    (isNativeBtcAddress(createdForUser?.address)?createdForUser.address:null);

  useEffect(()=>{
    const userId = user?.id;
    if (!enabled || !userId) return;
    if (address) {
      setState('created');
      return;
    }
    const attemptKey = userId + ':' + retry;
    if (attemptedFor.current === attemptKey) return;
    attemptedFor.current = attemptKey;
    let active = true;
    setState('creating');
    (async()=>{
      try {
        // Creates a user-owned native BTC address. No trade signing granted.
        const result = await createWallet({chainType: 'bitcoin-segwit'});
        if (!active) return;
        const wallet = result?.wallet;
        if (!wallet || wallet.chainType !== 'bitcoin-segwit' ||
            !isNativeBtcAddress(wallet.address)) {
          setState('failed');
          return;
        }
        setCreatedWallet({userId,wallet});
        setState('created');
      } catch {
        if (active) setState('failed');
      }
    })();
    return ()=>{active=false;};
  },[enabled,user?.id,address,createWallet,retry]);

  return {address,wallet:existing || createdForUser || null,state,retry:()=>setRetry(n=>n+1)};
}

// Deliberately no sendTransaction, withdrawal or delegation path here.
// The existing backend is PAPER-only, even when a user signs in to Privy.
function ConnectedPrivyWallet({t,lang,marketSnapshot,syncedAt,paperAvailable=true}) {
  const {ready, authenticated, user, getAccessToken} = usePrivy();
  const {wallets, ready:walletsReady} = useWallets();
  const [retryNonce,setRetryNonce]=useState(0);
  const [identityStatus,setIdentityStatus]=useState('idle');
  const [databaseStatus,setDatabaseStatus]=useState('idle');
  const [assetLedger,setAssetLedger]=useState(null);
  const [verifiedCoinHoldings,setVerifiedCoinHoldings]=useState(null);
  const [routeCapabilities,setRouteCapabilities]=useState(null);
  const [previewBudgets,setPreviewBudgets]=useState({BTC:0,ETH:0});
  const [savedBudgets,setSavedBudgets]=useState(null);
  const [budgetStatus,setBudgetStatus]=useState('idle');
  const [budgetBusy,setBudgetBusy]=useState(false);
  const btcWallet = useNativeBtcWallet(
    user,ready&&authenticated&&identityStatus==='verified'&&databaseStatus==='stored');
  const extraWallets = useAdditionalCoinWallets(
    user,ready&&authenticated&&identityStatus==='verified'&&databaseStatus==='stored');
  const verifiedAccount = ready&&authenticated&&identityStatus==='verified'&&databaseStatus==='stored';
  const xrpWallet = useXrplWallet(user,verifiedAccount);
  const [verifiedXrp,setVerifiedXrp] = useState({userId:null,XRP:null});
  useEffect(()=>{
    let active=true;
    setVerifiedXrp({userId:null,XRP:null});
    if(!verifiedAccount||!user?.id)return()=>{active=false;};
    const expectedId=user.id;
    linkedVerifiedNativeAddress(user,'xrpl').then(XRP=>{
      if(active)setVerifiedXrp({userId:expectedId,XRP});
    }).catch(()=>{
      if(active)setVerifiedXrp({userId:expectedId,XRP:null});
    });
    return()=>{active=false;};
  },[verifiedAccount,user?.id,user?.linkedAccounts]);

  useEffect(()=>{
    if(!ready||!authenticated){setIdentityStatus('idle');setDatabaseStatus('idle');setAssetLedger(null);setRouteCapabilities(null);setSavedBudgets(null);setPreviewBudgets({BTC:0,ETH:0});setBudgetStatus('idle');return;}
    let active=true;
    setIdentityStatus('checking');
    setDatabaseStatus('idle');
    setAssetLedger(null);
    setRouteCapabilities(null);
    setBudgetStatus('loading');
    (async()=>{
      try {
        const token=await getAccessToken();
        if(!token) throw new Error('No access token');
        const response=await fetch(API_BASE+'/api/auth/me',{
          method:'GET',headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store'
        });
        if(!active) return;
        if(response.status===503){setIdentityStatus('setup');return;}
        if(!response.ok){setIdentityStatus('failed');return;}
        const status=await response.json();
        if(status?.authenticated!==true || status.mode!=='IDENTITY_ONLY'){
          if(active)setIdentityStatus('failed');
          return;
        }
        if(active){setIdentityStatus('verified');setDatabaseStatus('checking');}
        try{
          const accountResponse=await fetch(API_BASE+'/api/account',{
            method:'GET',headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store'
          });
          if(!active)return;
          if(accountResponse.status===503){setDatabaseStatus('setup');return;}
          if(!accountResponse.ok){setDatabaseStatus('failed');return;}
          const account=await accountResponse.json();
          if(!active)return;
          if(account?.account_persistent===true && account?.mode==='PAPER_ONLY_NO_LIVE_ORDERS'){
            setAssetLedger(account.ledger||null);
            setDatabaseStatus('stored');
            try{
              const prefsResponse=await fetch(API_BASE+'/api/budgets',{
                method:'GET',headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store'
              });
              if(!active)return;
              if(!prefsResponse.ok)throw new Error('Unavailable');
              const data=await prefsResponse.json();
              if(!(data?.mode==='PREFERENCES_ONLY' && data.trading_enabled===false &&
        data.signing_authorized===false && ['BTC','ETH'].every(asset=>
          Number.isInteger(data?.budgets?.[asset]?.percent) &&
          data.budgets[asset].percent>=0 && data.budgets[asset].percent<=100 &&
          Number.isInteger(data.budgets[asset].revision) &&
          data.budgets[asset].authorized===false)))throw new Error('Invalid budget settings');
              if(active){
                setSavedBudgets(data.budgets);
                setPreviewBudgets({BTC:data.budgets.BTC.percent,ETH:data.budgets.ETH.percent});
                setBudgetStatus('ready');
              }
            }catch{
              if(active){setSavedBudgets(null);setBudgetStatus('failed');}
            }
            // Read-only capability contract; never enable trading from wallet existence.
            try {
              const routesResponse=await fetch(API_BASE+'/api/trading/capabilities',{
                method:'GET',headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store'
              });
              if(!active)return;
              if(routesResponse.ok){
                const capabilities=await routesResponse.json();
                if(active && capabilities?.mode==='PREPARATION_ONLY' &&
                   capabilities.real_trading_enabled===false &&
                   capabilities.automated_signing_enabled===false &&
                   capabilities.routes?.BTC?.ready===false &&
                   capabilities.routes?.ETH?.ready===false){
                  setRouteCapabilities(capabilities);
                }
              }
            }catch{
              // Missing route status never implies trading is ready.
            }
          }else{
            setDatabaseStatus('failed');
          }
        }catch{
          if(active)setDatabaseStatus('failed');
        }
      } catch {
        if(active)setIdentityStatus('failed');
      }
    })();
    return()=>{active=false};
  },[ready,authenticated,getAccessToken,retryNonce]);
  const embedded = wallets.find(wallet=>wallet.walletClientType==='privy' && /^0x[0-9a-fA-F]{40}$/.test(wallet.address||''));
  const address = embedded?.address;
  const applyBudgetResponse = data => {
    if(!(data?.mode==='PREFERENCES_ONLY' && data.trading_enabled===false &&
        data.signing_authorized===false && ['BTC','ETH'].every(asset=>
          Number.isInteger(data?.budgets?.[asset]?.percent) &&
          data.budgets[asset].percent>=0 && data.budgets[asset].percent<=100 &&
          Number.isInteger(data.budgets[asset].revision) &&
          data.budgets[asset].authorized===false)))throw new Error('Invalid budget response');
    setSavedBudgets(data.budgets);
    setPreviewBudgets({BTC:data.budgets.BTC.percent,ETH:data.budgets.ETH.percent});
    setBudgetStatus('ready');
  };
  const saveBudget = async asset => {
    if(budgetBusy || budgetStatus!=='ready' || !savedBudgets?.[asset])return;
    setBudgetBusy(true);
    setBudgetStatus('saving');
    try{
      const token=await getAccessToken();
      if(!token)throw new Error('No token');
      const response=await fetch(API_BASE+'/api/budgets/'+asset,{
        method:'PUT',
        headers:{Authorization:'Bearer '+token,Accept:'application/json','Content-Type':'application/json'},
        cache:'no-store',
        body:JSON.stringify({percent:previewBudgets[asset],expected_revision:savedBudgets[asset].revision})
      });
      if(!response.ok)throw new Error('Unable to save');
      applyBudgetResponse(await response.json());
    }catch{setBudgetStatus('failed');}
    finally{setBudgetBusy(false);}
  };
  const reloadBudgets = async () => {
    setBudgetBusy(true);
    try{
      const token=await getAccessToken();
      if(!token)throw new Error('No token');
      const response=await fetch(API_BASE+'/api/budgets',{
        method:'GET',headers:{Authorization:'Bearer '+token,Accept:'application/json'},cache:'no-store'
      });
      if(!response.ok)throw new Error('Unavailable');
      applyBudgetResponse(await response.json());
    }catch{setBudgetStatus('failed');}
    finally{setBudgetBusy(false);}
  };

  // Each budget control is rendered next to the SAME coin's saved trading
  // preferences. There is still one authenticated, revision-checked budget
  // request per asset; moving the controls does not change authorization.
  const renderBudget = asset => <div className="privy-asset-budget"
    aria-label={asset+' '+t.privyBudgetTitle}>
    <label className="privy-asset-budget-label">
      <span className="privy-asset-budget-caption">
        <strong>{t.privyBudgetShortTitle}</strong>
        <strong>{previewBudgets[asset]} %</strong>
      </span>
      <input type="number" min="0" max="100" step="1"
        value={previewBudgets[asset]}
        disabled={budgetStatus!=='ready' || budgetBusy}
        onChange={event=>setPreviewBudgets(old=>({...old,[asset]:Number(event.target.value)}))}
        aria-label={asset+' '+t.privyBudgetTitle}/>
    </label>
    <button className="privy-wallet-action privy-wallet-action--secondary" type="button"
      disabled={budgetStatus!=='ready' || budgetBusy || previewBudgets[asset]===savedBudgets?.[asset]?.percent}
      onClick={()=>saveBudget(asset)}>{t.privyBudgetSave} {asset}</button>
    {budgetStatus==='failed' && <div className="privy-wallet-description" role="alert">{t.privyBudgetFailed}</div>}
    {budgetStatus==='failed' && <button type="button" className="privy-wallet-action privy-wallet-action--secondary"
      disabled={budgetBusy} onClick={reloadBudgets}>{t.privyBudgetReload}</button>}
  </div>;

  // The address belongs to the coin's own open settings panel. No central
  // wallet-address section and no address from an unverified native chain.
  const renderCoinAddress = asset => {
    if(asset==='BTC')return <div className="mininex-coin-wallet-address" role="group" aria-label={t.privyBtcTitle}>
      {!btcWallet.address&&<div role="status" className="privy-wallet-description">
        {btcWallet.state==='creating'?t.privyBtcCreating:
         btcWallet.state==='failed'?t.privyBtcFailed:t.privyBtcPending}
      </div>}
      {btcWallet.address &&
        <CopyWalletAddress address={btcWallet.address} network="BTC" t={t}/>}
      {btcWallet.state==='failed'&&!btcWallet.address&&
        <button type="button" className="privy-wallet-action privy-wallet-action--secondary"
          onClick={btcWallet.retry}>{t.privyBtcRetry}</button>}
    </div>;
    if(asset==='ETH')return <div className="mininex-coin-wallet-address">
      {!address&&<div role="status" className="privy-wallet-description">
        {walletsReady?t.privyNoWallet:t.privyLoading}
      </div>}
      {address && <CopyWalletAddress address={address} network="ETH" t={t}/>}
    </div>;

    if(['BNB','POL','AVAX','LINK','UNI','ARB','QNT'].includes(asset)){
      const network=asset==='BNB'?'BNB Smart Chain':
        asset==='POL'?'Polygon PoS':asset==='AVAX'?'Avalanche C-Chain':
        asset==='ARB'?'Arbitrum One (ARB ERC-20)':
        asset==='LINK'?'Chainlink (Ethereum ERC-20)':asset==='QNT'?'Quant (Ethereum ERC-20)':'Uniswap (Ethereum ERC-20)';
      const chain=asset==='BNB'?'bsc-mainnet':
        asset==='POL'?'polygon-pos-mainnet':
        asset==='ARB'?'arbitrum-one-mainnet':'avalanche-c-mainnet';
      const evmAddress=(asset==='LINK'||asset==='UNI'||asset==='QNT')
        ? (validEvmAddress(address)?address:null)
        : evmNetworkAddress(chain,address);
      return <div className="mininex-coin-wallet-address" role="group"
        aria-label={asset+' '+t.privyFullAddress}>
        {evmAddress
          ? <CopyWalletAddress address={evmAddress} network={network} t={t}/>
          : <div role="status" className="privy-wallet-description">
              {walletsReady?t.privyNoWallet:t.privyLoading}
            </div>}
      </div>;
    }
    if(asset==='SOL'||asset==='TRX'){
      const nativeWallet=asset==='SOL'?extraWallets.solana:extraWallets.tron;
      const network=asset==='SOL'?'Solana':'TRON';
      return <div className="mininex-coin-wallet-address" role="group"
        aria-label={asset+' '+t.privyFullAddress}>
        {!nativeWallet.address&&<div className="privy-wallet-description" role="status">
          {nativeWallet.state==='creating'?t.coinWalletCreating:
            nativeWallet.state==='failed'?t.coinWalletFailed:t.privyBtcPending}
        </div>}
        {nativeWallet.address&&
          <CopyWalletAddress address={nativeWallet.address} network={network} t={t}/>}
        {nativeWallet.state==='failed'&&!nativeWallet.address&&
          <button className="privy-wallet-action privy-wallet-action--secondary" type="button"
            onClick={nativeWallet.retry}>{t.coinWalletRetry}</button>}
      </div>;
    }
    // XRPL is a native Privy extended-chain wallet; create only for the
    // verified account and expose only a checksum-validated wallet address.
    // An SDK/provider rollout error leaves the account unavailable.
    if(asset==='XRP'){
      return <div className="mininex-coin-wallet-address" role="group"
        aria-label={asset+' '+t.privyFullAddress}>
        {!xrpWallet.address&&<div className="privy-wallet-description" role="status">
          {xrpWallet.state==='creating'?t.coinWalletCreating:
            ['failed','invalid'].includes(xrpWallet.state)?t.coinWalletFailed:t.coinAddressPending}
        </div>}
        {xrpWallet.address&&
          <CopyWalletAddress address={xrpWallet.address} network="XRP Ledger" t={t}/>}
        {xrpWallet.state==='failed'&&!xrpWallet.address&&
          <button className="privy-wallet-action privy-wallet-action--secondary" type="button"
            onClick={xrpWallet.retry}>{t.coinWalletRetry}</button>}
      </div>;
    }
    if(asset==='DOGE'){
      return <ReadOnlyDogecoinWallet user={user} enabled={verifiedAccount} t={t}/>;
    }
    // Other unsupported wallets must never borrow another chain address.
    return <div className="mininex-coin-wallet-address" role="status">
      <div className="privy-wallet-description">{t.coinAddressPending}</div>
    </div>;
  };

  // ETH LIVE shares the existing per-coin settings window; no global technical panel.
  // Existing wallet actions appear with the selected coin, not globally.
  // EVM sends use the verified wallet signer. Swap is still preview-only.
  const renderCoinBalance = asset => {
    const record=verifiedCoinHoldings?.[asset];
    const token=({ETH:'WETH',BNB:'WBNB',POL:'WPOL',AVAX:'WAVAX'})[asset];
    const wrapped=token&&verifiedCoinHoldings?.[token];
    const prepared=wrapped?.status==='verified'&&
      typeof wrapped.balance==='string'&&Number(wrapped.balance)>0;
    const holding=token?combineVerifiedNativeAndWrapped(record,wrapped):record;
    const quote=coinMarketSnapshot(asset,marketSnapshot,syncedAt);
    const quantity=holding?.status==='verified'?Number(holding.balance):NaN;
    const amount=Number.isFinite(quantity)&&quantity>=0
      ?(quantity===0&&!holding.incomplete?0:quote?quantity*Number(quote.price_usdt):null)
      :null;
    const value=amount!==null&&Number.isFinite(amount)
      ?formatAssetMoney(amount,asset,lang):'—';
    return <span className="mininex-coin-header-balance" role="status"
      aria-label={t.privyBalancesTitle+' '+asset}>
      {record?.status==='verified' ? formatAssetQuantity(record.balance,asset,lang)+' '+asset :
       record?.status==='wallet_missing' ? t.privyBalancesMissing :
       t.privyBalancesUnavailable}
      {prepared&&<small style={{display:'block'}}>
        {formatAssetQuantity(wrapped.balance,asset,lang)} {token}
        {' · '}{lang==='de'?'verpackte '+asset:'wrapped '+asset}
      </small>}
      <small style={{display:'block'}}>
        {lang==='de'?'Wert':'Value'}: {value}
        {holding?.incomplete&&value!=='—'?(lang==='de'?' (Teilbestand)':' (partial balance)'):null}
      </small>
    </span>;
  };

  const renderCoinActions = asset => <div className="mininex-coin-wallet-actions">
    {asset==='SOL'&&<SolanaSend key={'sol-send-'+user?.id} t={t} enabled={verifiedAccount} userId={user?.id} expectedAddress={extraWallets?.solana?.address} getAccessToken={getAccessToken}/>}
    {asset==='XRP'&&<XrpSend key={'xrp-send-'+user?.id} t={t} enabled={verifiedAccount} userId={user?.id} address={xrpWallet?.address||verifiedXrp?.XRP} getAccessToken={getAccessToken}/>}
    {asset==='TRX'&&<TrxSend key={'trx-send-'+user?.id} t={t} enabled={verifiedAccount} userId={user?.id} address={extraWallets?.tron?.address} getAccessToken={getAccessToken}/>}
    {asset==='DOGE'&&<NativeSendEntry key={'native-send-'+asset} t={t} asset={asset} enabled={verifiedAccount}/>}
    {asset==='BTC'&&<BtcSendEntry key={'btc-send-'+user?.id}
      t={t} lang={lang} userId={user?.id}
      wallet={btcWallet.wallet} enabled={verifiedAccount}/>}
    {['ETH','BNB','POL','AVAX','LINK','UNI','ARB','QNT'].includes(asset)&&
      <WalletSend key={'send-'+asset} initialCoin={asset} lockedCoin
        t={t} enabled={verifiedAccount} userId={user?.id}/>}
    {
      <ManualSwapPreview key={'swap-'+asset} initialCoin={asset} lockedCoin
        holdings={verifiedCoinHoldings} expectedAddress={address}
        t={t} lang={lang} getAccessToken={getAccessToken}
        enabled={verifiedAccount} userId={user?.id}/>}
  </div>;

  const renderLiveControls = (asset,stable) => asset==='ETH' ?
    <LiveEthControls compact t={t} user={user} address={address}
      stable={stable} lang={lang} getAccessToken={getAccessToken}
      enabled={verifiedAccount}/> :
    ['BNB','POL','AVAX','LINK','QNT','UNI','ARB'].includes(asset) ?
      <div className="mininex-coin-live-permissions">
        <EvmLiveOwnerControls key={'live-'+user?.id+'-'+asset}
          asset={asset} stable={stable} lang={lang}
          address={address} userId={user?.id}
          getAccessToken={getAccessToken} enabled={verifiedAccount}/>
        <details className="mininex-coin-fee-legacy">
          <summary>{lang==='de'?'Bestehende separate Gebührenfreigabe (erweitert)':'Existing separate fee authorization (advanced)'}</summary>
          <EvmFeeAutoOwnerConsent key={'fee-auto-'+user?.id+'-'+asset}
            asset={asset} stable={stable} lang={lang}
            address={address} userId={user?.id}
            getAccessToken={getAccessToken} enabled={verifiedAccount}/>
        </details>
      </div> : null;

  const renderSessionControls = asset =>
    <AssetPaperControl key={user?.id+':'+asset} asset={asset} t={t} getAccessToken={getAccessToken}
      enabled={identityStatus==='verified' && databaseStatus==='stored'}/>;

  return <section className="panel privy-panel">
    <div className="privy-panel-header"><h2>{t.privyTitle}</h2></div>
    <div className="privy-panel-body privy-wallet-layout">
      {!ready ? <div className="privy-wallet-description">{t.privyLoading}</div> :
        !authenticated ? <p className="privy-wallet-description">{t.homeAccountRequired}</p> : <>
          {identityStatus==='verified' && databaseStatus==='stored' && address &&
            <div className="mininex-main-address" style={{display:'flex',alignItems:'center',gap:'8px',padding:'8px 0'}}>
              <span style={{fontFamily:'monospace',fontSize:'14px'}}>
                {address.slice(0,6)}...{address.slice(-4)}
              </span>
              <button type="button" onClick={()=>navigator.clipboard.writeText(address)}
                style={{background:'none',border:'none',cursor:'pointer',padding:'4px'}}
                aria-label="Adresse kopieren">
                <Copy size={16}/>
              </button>
            </div>}
          {identityStatus==='verified' && databaseStatus==='stored' &&
            <WalletBalances t={t} getAccessToken={getAccessToken} userId={user?.id}
              onSnapshot={setVerifiedCoinHoldings}/>}

          {(identityStatus==='failed' || identityStatus==='setup' || databaseStatus==='failed' || databaseStatus==='setup') &&
            <div className="privy-wallet-description" role="alert">{t.privyConnectionIssue}</div>}
          {(identityStatus==='failed' || identityStatus==='setup' ||
              (identityStatus==='verified' && databaseStatus!=='stored' && databaseStatus!=='checking')) &&
            <button type="button" className="privy-wallet-action privy-wallet-action--secondary"
              onClick={()=>setRetryNonce(n=>n+1)}>{t.privyRetryConnection}</button>}

          <TradingSetupPreview t={t} getAccessToken={getAccessToken}
             paperAvailable={paperAvailable}
             userId={user?.id}
            enabled={identityStatus==='verified' && databaseStatus==='stored'}
            renderBudget={renderBudget} renderSessionControls={renderSessionControls}
            renderCoinAddress={renderCoinAddress} renderLiveControls={renderLiveControls}
            renderCoinActions={renderCoinActions} renderCoinBalance={renderCoinBalance}
            renderLiveBudget={coin=><LiveBudgetTopup key={'budget-'+user?.id+'-'+coin}
              asset={coin} address={address} userId={user?.id} enabled={verifiedAccount}
              getAccessToken={getAccessToken} lang={lang}/>}
            renderWrappedControls={coin=><WrappedSpotOwnerControls key={user?.id+'-'+coin}
              asset={coin} address={address} userId={user?.id} enabled={verifiedAccount}
              getAccessToken={getAccessToken} t={t} lang={lang}/>}
            marketSnapshot={marketSnapshot} syncedAt={syncedAt} lang={lang}/>

        </>}
    </div>
  </section>;
}
// Logged-out sessions must never mount native-wallet creation hooks.
// They belong to the signed-in wallet subtree only.
function WalletAuthGate({t,lang,marketSnapshot,syncedAt,paperAvailable,onGoHome}) {
  const {ready,authenticated,user} = usePrivy();
  if(!ready || (authenticated&&!user?.id))return <section className="panel privy-panel">
    <div className="privy-panel-header"><h2>{t.privyTitle}</h2></div>
    <div className="privy-panel-body"><p className="privy-wallet-description">{t.privyLoading}</p></div>
  </section>;
  if(!authenticated)return <section className="panel privy-panel">
    <div className="privy-panel-header"><h2>{t.privyTitle}</h2><Wallet size={19}/></div>
    <div className="privy-panel-body">
      <p className="privy-wallet-description">{t.homeAccountRequired}</p>
      <button className="privy-wallet-action" type="button"
        onClick={()=>onGoHome?.()}>{t.overview}</button>
    </div>
  </section>;
  return <WalletRenderBoundary key={user.id} t={t} onGoHome={onGoHome}>
    <ConnectedPrivyWallet t={t} lang={lang} marketSnapshot={marketSnapshot}
      syncedAt={syncedAt} paperAvailable={paperAvailable}/>
  </WalletRenderBoundary>;
}

function WalletRecovery({t,onGoHome}) {
  return <section className="panel privy-panel">
    <div className="privy-panel-header"><h2>{t.privyTitle}</h2><Wallet size={19}/></div>
    <div className="privy-panel-body">
      <p role="alert" className="privy-wallet-description">
        Wallet konnte nicht geladen werden. / Wallet could not be displayed.
      </p>
      <button type="button" className="privy-wallet-action"
        onClick={()=>onGoHome?.()}>{t.overview||'Startseite / Home'}</button>

    </div>
  </section>;
}

// A transient wallet hook/SDK render error must not turn the entire app black.
class WalletRenderBoundary extends React.Component {
  constructor(props){super(props);this.state={crashed:false};}
  static getDerivedStateFromError(){return {crashed:true};}
  componentDidCatch(){console.error('MiniNex wallet UI recovery activated');}
  render(){
    if(this.state.crashed)return <WalletRecovery t={this.props.t} onGoHome={this.props.onGoHome}/>;
    return this.props.children;
  }
}

export default function PrivyWalletPanel({t,lang,marketSnapshot,syncedAt,paperAvailable=true,onGoHome}) {
  if(!PRIVY_APP_ID) return <section className="panel privy-panel">
    <div className="privy-panel-header"><h2>{t.privyTitle}</h2><Wallet size={19}/></div>
    <div className="privy-panel-body"><strong>{t.privyUnavailable}</strong></div>
  </section>;
  return <WalletAuthGate t={t} lang={lang} marketSnapshot={marketSnapshot}
    syncedAt={syncedAt} paperAvailable={paperAvailable} onGoHome={onGoHome}/>;
}
