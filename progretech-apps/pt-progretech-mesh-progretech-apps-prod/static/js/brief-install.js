(() => {
  const status=document.getElementById('brief-ready');
  if (!status) return;
  function report(state,text) {
    status.dataset.state=state;
    status.textContent=text;
  }
  function checkWorker(worker) {
    if (!worker || worker.state!=='activated') return Promise.resolve(false);
    const channel=new MessageChannel();
    return new Promise(resolve=>{
      const done=ready=>{
        channel.port1.close();
        clearTimeout(timer);
        resolve(ready);
      };
      const timer=setTimeout(()=>done(false),1800);
      channel.port1.onmessage=event=>done(event.data==='MESH_BRIEF_READY');
      worker.postMessage('MESH_BRIEF_STATUS',[channel.port2]);
    });
  }
  function installed(worker) {
    if (!worker) return Promise.resolve();
    return new Promise((resolve,reject)=>{
      function check() {
        if (worker.state==='redundant') reject(Error('Install failed'));
        if (['installed','activating','activated'].includes(worker.state)) resolve();
      }
      worker.addEventListener('statechange',check);
      check();
    });
  }
  async function install() {
    if (!('serviceWorker' in navigator)) {
      report('unsupported','Offline reopening requires a supported browser.');
      return;
    }
    try {
      const reg=await navigator.serviceWorker.register('/sw.js',{scope:'/',updateViaCache:'none'});
      const initial=reg.installing;
      await installed(initial);
      // Never force an upgrade during an active owner session.
      if (reg.waiting && reg.active) {
        report('waiting','Update saved. Close all Mesh windows to enable the offline editor.');
        return;
      }
      const active=(await navigator.serviceWorker.ready).active;
      if (active?.state==='activating') await new Promise(resolve=>active.addEventListener('statechange',resolve,{once:true}));
      if (await checkWorker(active)) {
        report('ready','Brief editor ready offline.');
        return;
      }
    } catch {
      if (await checkWorker(navigator.serviceWorker.controller).catch(()=>false)) {
        report('ready','Brief editor ready offline.');
        return;
      }
    }
    report('failed','Reconnect and reload to finish offline setup.');
  }
  install();
})();
