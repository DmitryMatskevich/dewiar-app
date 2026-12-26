// Follow the desktop appearance without changing any saved preferences or artwork.
(()=>{
  const root=document.documentElement;
  const system=matchMedia('(prefers-color-scheme: light)');
  let selected=new URLSearchParams(location.search).get('skin');
  function apply(settings){
    selected=settings?.ui?.skin||selected;
    const light=selected?window.dewiarSkin(selected).light:system.matches;
    root.dataset.tone=light?'light':'dark';
  }
  try{selected ||= localStorage.getItem('studio_skin');}catch{}
  apply();
  system.addEventListener('change',()=>apply());
  addEventListener('DOMContentLoaded',()=>{
    const connection=window.core;
    if(connection?.snapshot?.settings)apply(connection.snapshot.settings);
    for(const event of ['hello','settings'])connection?.on?.(event,e=>apply(e?.settings));
  });
})();
