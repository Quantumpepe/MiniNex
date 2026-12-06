import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
export const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
export const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
export function clock(){
  let next=0;
  const intervals=new Map(),deadlines=new Map(),listeners=new Set();
  const doc={hidden:false,addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)};
  const timers={setInterval:fn=>{intervals.set(++next,fn);return next;},clearInterval:id=>intervals.delete(id),
    setTimeout:fn=>{deadlines.set(++next,fn);return next;},clearTimeout:id=>deadlines.delete(id)};
  return {doc,timers,intervals,deadlines,listeners,
    tick:()=>[...intervals.values()].forEach(fn=>fn()),
    visible(value){doc.hidden=!value;[...listeners].forEach(fn=>fn());}};
}

// Exercise the actual effect bodies with hook dependencies supplied explicitly.
// No React renderer, credentials, network, or JSX build is needed for these races.
export function effect(file,bindings,index=0){
  const source=readFileSync(new URL('../../src/'+file,import.meta.url),'utf8');
  let offset=-1;
  for(let i=0;i<=index;i++)offset=source.indexOf('useEffect(()=>{',offset+1);
  assert.ok(offset>=0);
  const start=offset+'useEffect(()=>{'.length,end=source.indexOf('\n  },[',start);
  assert.ok(end>start);
  return new Function(...Object.keys(bindings),source.slice(start,end))(...Object.values(bindings));
}

