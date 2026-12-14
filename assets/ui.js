/* 新界面的小部件：主题切换、滑动选中块、页面切换过渡。只在普通模式生效，Card Mode 不受影响。 */
(() => {
  const doc = document.documentElement;
  const get = k => { try { return localStorage.getItem(k); } catch { return null; } };
  const set = (k, v) => { try { localStorage.setItem(k, v); } catch {} };
  const dark = matchMedia('(prefers-color-scheme: dark)');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const card = () => document.body && document.body.classList.contains('bal');

  /* 过渡：切页面、切题目时淡入 + 轻微上移 */
  /* 切题：只让题面淡入，列表和侧栏保持不动 */
  window.uiSwap = (...els) => {
    if (reduced.matches || card()) return;
    els.filter(Boolean).forEach(el => el.animate([{opacity: 0, transform: 'translateY(6px)'}, {opacity: 1, transform: 'none'}], {duration: 300, easing: 'cubic-bezier(.16,1,.3,1)'}));
  };
  window.uiVT = fn => (document.startViewTransition && !reduced.matches && !card()) ? document.startViewTransition(fn) : fn();

  /* 主题：浅色 / 深色 / 跟随系统 */
  const apply = (mode, animate) => {
    const real = mode === 'auto' ? (dark.matches ? 'dark' : 'light') : mode;
    const go = () => { doc.dataset.theme = real; };
    animate ? uiVT(go) : go();
    document.querySelectorAll('#themeSeg button').forEach(b => b.classList.toggle('on', b.dataset.t === mode));
  };
  const mode = () => get('ui.theme') || 'auto';
  apply(mode(), false);
  dark.addEventListener('change', () => mode() === 'auto' && apply('auto', true));

  const ICON = {
    light: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>',
    dark: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401"/></svg>',
    auto: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8M12 17v4"/></svg>'
  };
  const TITLE = {light: '浅色', dark: '深色', auto: '跟随系统'};

  /* 滑动选中块：分段控件、左侧导航、题目列表 */
  const last = new WeakMap();
  function place(box) {
    const on = box.matches('.plist .bd') ? box.querySelector(':scope > .pitem.on') : box.querySelector(':scope > button.on');
    let ind = box.querySelector(':scope > .ui-ind');
    if (card() || !on || !box.isConnected || !box.offsetParent) { if (ind) ind.style.opacity = 0; return; }
    const fresh = !ind;
    if (fresh) { ind = document.createElement('i'); ind.className = 'ui-ind'; box.prepend(ind); box.classList.add('has-ind'); }
    const c = box.getBoundingClientRect(), r = on.getBoundingClientRect();
    const pos = {x: r.left - c.left + box.scrollLeft - box.clientLeft, y: r.top - c.top + box.scrollTop - box.clientTop, w: r.width, h: r.height};
    const prev = last.get(box);
    const put = p => { ind.style.width = p.w + 'px'; ind.style.height = p.h + 'px'; ind.style.transform = `translate(${p.x}px,${p.y}px)`; };
    if (fresh || ind.style.opacity !== '1') {
      ind.style.transition = 'none'; put(prev || pos); ind.style.opacity = 1; ind.offsetWidth; ind.style.transition = '';
      if (prev && !reduced.matches) requestAnimationFrame(() => put(pos)); else put(pos);
    } else put(pos);
    last.set(box, pos);
  }
  const boxes = () => document.querySelectorAll('.seg, .nav, .plist .bd');
  const queued = new Set(); let raf = 0;
  const queue = box => { queued.add(box); if (!raf) raf = requestAnimationFrame(() => { raf = 0; queued.forEach(place); queued.clear(); }); };
  const placeAll = () => boxes().forEach(queue);

  function init() {
    // 主题切换放在侧栏底部
    const foot = document.querySelector('.side .foot');
    if (foot && !document.getElementById('themeSeg')) {
      foot.insertAdjacentHTML('afterbegin', '<div class="seg theme-seg" id="themeSeg">' + ['light', 'dark', 'auto'].map(t => `<button data-t="${t}" title="${TITLE[t]}" aria-label="${TITLE[t]}">${ICON[t]}</button>`).join('') + '</div>');
      document.getElementById('themeSeg').onclick = e => { const b = e.target.closest('button'); if (b) { set('ui.theme', b.dataset.t); apply(b.dataset.t, true); } };
      apply(mode(), false);
    }
    new MutationObserver(list => {
      // 在同一帧里（浏览器绘制前）直接摆好选中块，避免列表重绘后空一帧
      const now = new Set();
      const queue = box => now.add(box);
      for (const m of list) {
        const t = m.target.nodeType === 1 ? m.target : m.target.parentElement;
        if (!t) continue;
        if ((t === document.body || t.classList.contains('page')) && m.attributeName === 'class') { placeAll(); continue; }
        const box = t.closest('.seg, .nav, .plist .bd') || (t.matches('.plist .bd') ? t : null);
        if (box) queue(box);
        if (m.type === 'childList') m.addedNodes.forEach(n => n.nodeType === 1 && n.querySelectorAll && n.querySelectorAll('.seg').forEach(queue));
      }
      now.forEach(place);
    }).observe(document.body, {subtree: true, childList: true, attributes: true, attributeFilter: ['class', 'hidden']});
    addEventListener('resize', placeAll);
    placeAll();
  }
  document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', init) : init();
})();
