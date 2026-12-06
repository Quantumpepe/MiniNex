import test from 'node:test';
import assert from 'node:assert/strict';
import {recipientNetwork,readRecipients,saveRecipient,validRecipient} from '../src/addressBook.js';
const address='0x'+'ab'.repeat(20);
const store=()=>{const data=new Map();return {getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v)};};
test('named recipients survive reopening and stay isolated by account and network',()=>{
 const storage=store(),user='did:privy:alice',network=recipientNetwork('ETH');
 saveRecipient(user,network,{name:'Savings',address},storage);
 assert.deepEqual(readRecipients(user,network,storage),[{name:'Savings',address}]);
 assert.deepEqual(readRecipients('did:privy:bob',network,storage),[]);
 assert.deepEqual(readRecipients(user,recipientNetwork('BNB'),storage),[]);
 assert.equal(readRecipients(user,recipientNetwork('LINK'),storage).length,1);
 assert.equal(recipientNetwork('BTC'),'bitcoin');
 assert.equal(recipientNetwork('DOGE'),null);
});
test('renaming an EVM address does not duplicate it and storage failures are explicit',()=>{
 const storage=store(),user='did:privy:alice';
 saveRecipient(user,'evm:1',{name:'First',address},storage);
 saveRecipient(user,'evm:1',{name:' Updated ',address:'0x'+address.slice(2).toUpperCase()},storage);
 assert.equal(readRecipients(user,'evm:1',storage).length,1);
 assert.equal(readRecipients(user,'evm:1',storage)[0].name,'Updated');
 assert.throws(()=>saveRecipient(user,'evm:1',{name:' ',address},storage));
 assert.throws(()=>saveRecipient(null,'evm:1',{name:'One',address},storage));
 assert.throws(()=>saveRecipient(user,'evm:1',{name:'One',address},{getItem:()=>null,setItem:()=>{throw Error('full');}}));
 assert.throws(()=>readRecipients(user,'evm:1',{getItem:()=>'{invalid'}));
});
test('native recipient validation rejects typos and incompatible networks',async()=>{
 assert.equal(await validRecipient('ETH',address),true);
 assert.equal(await validRecipient('ETH','0x'+'0'.repeat(40)),false);
 assert.equal(await validRecipient('SOL',address),false);
 assert.equal(await validRecipient('SOL','11111111111111111111111111111111'),true);
 assert.equal(await validRecipient('XRP','rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTh'),true);
 assert.equal(await validRecipient('XRP','rHb9CJAWyB4rj91VRWn96DkukG4bwdtyTi'),false);
 assert.equal(await validRecipient('TRX','TLa2f6VPqDgRE67v1736s7bJ8Ray5wYjU7'),true);
 assert.equal(await validRecipient('TRX','TLa2f6VPqDgRE67v1736s7bJ8Ray5wYjU8'),false);
});
