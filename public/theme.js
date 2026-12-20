(() => {
  const root = document.documentElement;
  let mode = 'dark';
  try { if (localStorage.getItem('ocenka-theme') === 'light') mode = 'light'; } catch {}
  root.dataset.theme = mode;
  document.addEventListener('DOMContentLoaded',()=>{
    const button=document.querySelector('#theme');
    if (!button) return;
    function apply() {
      root.dataset.theme=mode;
      const light=mode==='light';
      button.setAttribute('aria-label',light?'Включить тёмную тему':'Включить светлую тему');
      button.title=button.getAttribute('aria-label');
      const meta=document.querySelector('meta[name="theme-color"]');
      if(meta) meta.content=light?'#f8f6f1':'#0a0c10';
    }
    button.onclick=()=>{
      mode=mode==='dark'?'light':'dark';
      try {localStorage.setItem('ocenka-theme',mode)} catch {}
      apply();
    };
    apply();
  });
})();
