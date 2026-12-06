// One active read per poller. Hidden views stop work and resume immediately.
export function startPolling(task, interval, {doc=globalThis.document,
  timers=globalThis, timeout=30000, immediate=true, enabled=()=>true}={}) {
  let stopped=false, controller=null, resume=false;
  const tick=async(queue=false)=>{
    if(stopped||doc.hidden||!enabled())return;
    if(controller){if(queue)resume=true;return;}
    const current=new AbortController();controller=current;
    const deadline=timers.setTimeout(()=>current.abort(new DOMException('Read deadline exceeded','TimeoutError')),timeout);
    try{await task(current.signal);}catch{/* caller owns display/error state */}
    finally{
      timers.clearTimeout(deadline);controller=null;
      if(resume&&!stopped&&!doc.hidden){resume=false;void tick();}
    }
  };
  const visibility=()=>{
    if(doc.hidden){resume=false;controller?.abort();}
    else void tick(true);
  };
  const timer=timers.setInterval(()=>{if(!controller)void tick();},interval);
  doc.addEventListener('visibilitychange',visibility);
  if(immediate)void tick();
  const stop=()=>{stopped=true;resume=false;controller?.abort();
    timers.clearInterval(timer);doc.removeEventListener('visibilitychange',visibility);};
  // Confirmed transfers queue one follow-up; focus events can opt out of queuing.
  stop.refresh=({queue=true}={})=>tick(queue);
  return stop;
}
