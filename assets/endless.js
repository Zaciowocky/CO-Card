'use strict';
/* 无尽模式的对局界面：小丑牌风格（漩涡背景、CRT、滚动计分、震动、bug 卡牌）。
   只在无尽模式页面生效：body.bal。依赖 app.js 里的 E / api / esc / $ / $$ / toast / fmtDur / watchShrink / loadWave / saveAsCustom。 */

const BLIND_COLOR = ['#2f7dd1', '#d9932b', '#c8384b'];
const REDUCED = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ---------------- 漩涡背景（自己写的 WebGL 着色器，低分辨率渲染再放大，得到像素感） */
const Swirl = {
  gl: null, raf: 0, t0: performance.now(), heat: 0, tint: [0, 0, 0],
  init() {
    const cv = document.getElementById('balBg');
    const gl = cv.getContext('webgl', {antialias: false, premultipliedAlpha: false});
    if (!gl) return;
    const vs = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
    const fs = `precision mediump float;
uniform vec2 res;uniform float t;uniform float heat;uniform vec3 tint;
void main(){
  vec2 uv=(gl_FragCoord.xy-0.5*res)/length(res)*2.2;
  float r=length(uv);float a=atan(uv.y,uv.x);
  a+= 1.6*r - 0.06*t;                       // 越外圈转得越多
  uv=vec2(cos(a),sin(a))*r*14.;
  vec2 q=uv;
  for(int i=0;i<5;i++){                    // 颜料流动：几次三角函数扰动
    q+=vec2(sin(q.y*0.55+t*0.13+float(i)),cos(q.x*0.5-t*0.11+float(i)*1.7))*1.25;
  }
  float v=0.5+0.5*sin(length(q)*0.32+t*0.05);
  float w=0.5+0.5*sin(q.x*0.21-q.y*0.17);
  vec3 dark=vec3(0.10,0.15,0.17);
  vec3 c1=vec3(0.86,0.27,0.27);            // 倍率红
  vec3 c2=vec3(0.05,0.47,0.80);            // 筹码蓝
  vec3 col=mix(c2,c1,smoothstep(0.25,0.75,w));
  col=mix(dark,col,smoothstep(0.15,0.95,v)*0.85);
  col=mix(col,col+tint,0.35*heat);
  gl_FragColor=vec4(col,1.);
}`;
    const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; };
    const pr = gl.createProgram();
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(pr);
    if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) return;
    gl.useProgram(pr);
    const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    this.u = {res: gl.getUniformLocation(pr, 'res'), t: gl.getUniformLocation(pr, 't'), heat: gl.getUniformLocation(pr, 'heat'), tint: gl.getUniformLocation(pr, 'tint')};
    this.gl = gl; this.cv = cv;
    const size = () => { cv.width = Math.max(64, Math.round(innerWidth / 5)); cv.height = Math.max(48, Math.round(innerHeight / 5)); gl.viewport(0, 0, cv.width, cv.height); };
    size(); addEventListener('resize', size);
  },
  pulse(rgb, amount = 1) { this.tint = rgb; this.heat = Math.min(1.4, this.heat + amount); },
  frame() {
    const gl = this.gl; if (!gl) return;
    const t = (performance.now() - this.t0) / 1000 * (REDUCED ? 0 : 1);
    this.heat *= 0.96;
    gl.uniform2f(this.u.res, this.cv.width, this.cv.height); gl.uniform1f(this.u.t, t + 40);
    gl.uniform1f(this.u.heat, this.heat); gl.uniform3fv(this.u.tint, this.tint);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    this.raf = REDUCED ? 0 : requestAnimationFrame(() => this.frame());
  },
  start() { if (!this.gl) this.init(); cancelAnimationFrame(this.raf); this.frame(); },
  stop() { cancelAnimationFrame(this.raf); this.raf = 0; },
};
const CARD = () => document.body.classList.contains('bal');
const CARD_PAGES = ['judge', 'endless'];
function setCardMode(on, fromClick) {
  store.set('cardMode', on);
  document.body.classList.toggle('bal', on);
  $('#cardToggle').classList.toggle('on', on);
  if (on) {
    Swirl.start();
    if (fromClick) { Sound.ensure(); Sound.startMusic(); }
    else if (Sound.ctx && Sound.ctx.state === 'running') Sound.startMusic();
    audioCtl($('#sideAudio'));
    const cur = ($('#nav button.on') || {}).dataset;
    if (cur && !CARD_PAGES.includes(cur.page)) { location.hash = '#/judge'; }
  } else {
    Swirl.stop(); Sound.stopMusic(0.3); Flames.list.forEach(f => { f.target = 0; f.level = 0; f.cv.classList.remove('on'); });
  }
  if (E.q && E.lastSnap) { E.q = null; renderArena(E.lastSnap); }      // 无尽模式对局界面按新风格重画
}
function balEnter() {}       // 兼容旧调用：风格只由 Card Mode 决定
function audioCtl(el) {
  if (!el) return;
  el.innerHTML = `<button data-s="sfx" class="${Sound.on ? '' : 'off'}">🔊 音效</button><button data-s="music" class="${Sound.musicOn ? '' : 'off'}">🎵 音乐</button><input type="range" min="0" max="1" step="0.05" value="${Sound.vol}" title="音量">`;
  el.querySelector('[data-s="sfx"]').onclick = e => { Sound.on = !Sound.on; store.set('e.sfx', Sound.on); e.target.classList.toggle('off', !Sound.on); Sound.play('click'); };
  el.querySelector('[data-s="music"]').onclick = e => {
    Sound.musicOn = !Sound.musicOn; store.set('e.music', Sound.musicOn); e.target.classList.toggle('off', !Sound.musicOn);
    if (Sound.musicOn) Sound.startMusic(); else Sound.stopMusic();
  };
  el.querySelector('input').oninput = e => { Sound.ensure(); Sound.setVol(+e.target.value); };
}
$('#cardToggle').onclick = () => setCardMode(!CARD(), true);

/* ---------------- 小工具：滚动数字、震动、弹字 */
function rollNumber(el, to, ms = 650) {
  const from = +(el.dataset.v || 0);
  el.dataset.v = to;
  if (from === to || REDUCED) { el.textContent = fmtNum(to); return; }
  const t0 = performance.now();
  cancelAnimationFrame(el._raf);
  const step = now => {
    const k = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - k, 3);
    el.textContent = fmtNum(Math.round(from + (to - from) * e));
    if (k < 1) el._raf = requestAnimationFrame(step);
  };
  el._raf = requestAnimationFrame(step);
  bump(el);
}
const fmtNum = n => n >= 1e9 ? (n / 1e9).toFixed(2) + 'e9' : n.toLocaleString('en-US');
function bump(el, cls = 'bump') { el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); }
function shake(level) {
  if (REDUCED || !CARD()) return;
  const root = $('#eArena');
  ['shake-s', 'shake-m', 'shake-l'].forEach(c => root.classList.remove(c));
  void root.offsetWidth;
  root.classList.add({1: 'shake-s', 2: 'shake-m', 3: 'shake-l'}[level] || 'shake-s');
}
function flash(color) {
  if (!CARD()) return;
  const f = $('#balFlash'); f.style.background = color; bump(f, 'go');
}
function popText(html, cls = '') {
  if (!CARD()) return;
  const layer = $('#balPop');
  const d = document.createElement('div');
  d.className = 'pop ' + cls; d.innerHTML = html;
  layer.appendChild(d);
  setTimeout(() => d.remove(), 2300);
}

/* ---------------- 对局 */
async function endlessWatch(id, quiet) {
  clearTimeout(E.timer);
  let s;
  try { s = await api('/api/endless/' + id); }
  catch (e) { E.id = null; store.set('e.id', null); if (!quiet) toast(e.message); endlessShowSetup(); return; }
  $('#eSetup').hidden = true; $('#eArena').hidden = false;
  E.lastSnap = s;
  renderArena(s);
  if (['compiling', 'running', 'paused'].includes(s.state) && $('#page-endless').classList.contains('on'))
    E.timer = setTimeout(() => endlessWatch(id, true), s.state === 'paused' ? 1500 : 600);
}
function buildArena(s) {
  const box = $('#eArena');
  box.innerHTML = `
  <div class="bt-grid">
    <aside class="bt-side">
      <div class="bt-blind" data-a="blind"><div class="chip-disc" data-a="disc"></div><div><div class="nm" data-a="bname"></div><div class="sub" data-a="bsub"></div></div></div>
      <div class="bt-boss" data-a="boss"></div>
      <div class="bt-panel">
        <div class="lbl">本局得分</div>
        <div class="flame-host" data-a="scorehost"><div class="bt-score" data-a="scorebox"><span class="px" data-a="score">0</span></div></div>
        <div class="bt-handname" data-a="handname">等待第一关…</div>
        <div class="bt-hand flame-host" data-a="hand"><span class="chips px" data-a="chips">0</span><b>×</b><span class="mult px" data-a="mult">1</span></div>
        <div class="faint-w" data-a="handnote">每关得分 = 执行的指令条数 × 连胜倍率（每连胜 10 关 +1）</div>
      </div>
      <div class="bt-stats">
        <div><div class="lbl">底注</div><div class="px v" data-a="ante">1</div></div>
        <div><div class="lbl">关卡</div><div class="px v" data-a="played">0</div></div>
        <div><div class="lbl" data-a="tlabel">用时</div><div class="px v" data-a="time">0:00</div></div>
        <div><div class="lbl">连胜</div><div class="px v" data-a="streak">0</div></div>
      </div>
      <div class="bt-ctl" data-a="ctl"></div>
    </aside>
    <main class="bt-main">
      <div class="bt-top"><span data-a="chips-top"></span><span class="grow"></span><span class="tag-w" data-a="rate"></span></div>
      <div class="bt-banner" data-a="banner"></div>
      <div class="bt-track"><div class="lbl" data-a="tracklbl"></div><div class="bt-blinds" data-a="track"></div></div>
      <div class="bt-tiles" data-a="tiles"></div>
      <div class="bt-jokers-hd"><b>捕获的 bug</b><span data-a="jokernote">还没有，继续闯关</span></div>
      <div class="bt-jokers" data-a="jokers"></div>
      <div data-a="detail"></div>
    </main>
  </div>`;
  box.dataset.sid = s.id;
  E.seq = Math.max(0, ...s.events.map(e => e.seq), 0);   // 打开时不重放旧事件
  E.bugsig = null; E.seen = new Set(); E.open = null; E.lastHand = null;
  const q = k => box.querySelector(`[data-a="${k}"]`);
  E.q = q;
  if (s.score) { q('score').dataset.v = s.score; q('score').textContent = fmtNum(s.score); }
  Flames.clear();
  E.fl = {score: Flames.add(q('scorehost'), q('scorebox'), 'gold', 1.7),
          chips: Flames.add(q('hand'), q('chips'), 'blue', 0.3), mult: Flames.add(q('hand'), q('mult'), 'red', 4.1)};
  E.prevState = s.state;
}
function renderArena(s) {
  const box = $('#eArena');
  if (box.dataset.sid !== s.id || !E.q) buildArena(s);
  const q = E.q;
  const live = ['compiling', 'running', 'paused'].includes(s.state);
  // 盲注
  const bi = s.blind, color = BLIND_COLOR[bi];
  const blind = q('blind');
  blind.style.setProperty('--bc', color);
  q('disc').textContent = ['小', '大', '★'][bi];
  q('bname').textContent = bi === 2 ? s.boss.name : s.blind_name;
  q('bsub').textContent = `${s.blind_name} · ${s.blind_levels[bi]} · ${s.blind_pos}/${s.blind_size}`;
  q('boss').innerHTML = bi === 2
    ? `<b>Boss 限制</b>${esc(s.boss.desc)}`
    : `<b>本底注 Boss：${esc(s.boss.name)}</b>${esc(s.boss.desc)}`;
  // 计分
  rollNumber(q('score'), s.score);
  const h = s.last_hand;
  if (h && E.lastHand !== h.n) {
    E.lastHand = h.n;
    q('handname').textContent = h.fail ? `第 ${h.n} 关 · 出错` : `第 ${h.n} 关 · +${fmtNum(h.gain)}`;
    bump(q('handname'));
    q('chips').textContent = h.fail ? '✗' : fmtNum(h.chips); q('mult').textContent = h.fail ? '0' : h.mult;
    q('chips').parentElement.classList.toggle('fail', !!h.fail);
    if (!h.fail) { Flames.flare(E.fl.chips, 0.25); Flames.flare(E.fl.mult, 0.3); Flames.flare(E.fl.score, 0.15); }
    bump(q('chips')); bump(q('mult'));
  }
  const lv = CARD() && ['running', 'paused', 'finished'].includes(s.state) ? flameLevel(s.streak) : 0;
  Flames.set(E.fl.chips, lv); Flames.set(E.fl.mult, lv); Flames.set(E.fl.score, s.streak >= 100 ? lv * 0.75 : 0);
  q('scorebox').classList.toggle('hot', lv > 0); q('chips').classList.toggle('hot', lv > 0); q('mult').classList.toggle('hot', lv > 0);
  Sound.setMood({boss: s.blind === 2 && live, paused: s.state === 'paused'});
  E.liveState = s.state;
  q('ante').textContent = s.antes_target ? `${s.ante}/${s.antes_target}` : s.ante;
  q('played').textContent = s.target ? `${s.played}/${s.target}` : s.played;
  const left = s.minutes ? Math.max(0, s.minutes * 60 - s.elapsed) : null;
  q('tlabel').textContent = left != null && live ? '剩余' : '用时';
  q('time').textContent = fmtDur(left != null && live ? left : s.elapsed);
  q('streak').textContent = s.streak;
  q('streak').classList.toggle('hot', s.streak >= 50);
  q('rate').textContent = `${s.workers} 路并行 · ${s.rate} 关/秒`;
  q('chips-top').innerHTML = [s.stage, s.mode === 'challenge' ? '⚔ 挑战' : '🏃 耐力', '种子 ' + s.seed,
    ...s.pools.map(p => `${p.name} ${p.played}${p.failed ? ' / 错 ' + p.failed : ''}`)].map(x => `<span class="tag-w">${esc(x)}</span>`).join('');
  // 底注进度条（三个盲注）
  q('tracklbl').textContent = `底注 ${s.ante} · 下一个底注的 Boss：${s.next_boss.name}`;
  const sizes = [15, 15, 20];
  const inAnte = (s.blind === 0 ? 0 : s.blind === 1 ? 15 : 30) + s.blind_pos - (live ? 1 : 0);
  q('track').innerHTML = sizes.map((n, i) => {
    const start = [0, 15, 30][i];
    const done = Math.max(0, Math.min(n, inAnte - start + (s.state === 'finished' ? 1 : 0)));
    return `<div class="seg-b ${i === s.blind ? 'cur' : ''}" style="flex:${n};--bc:${BLIND_COLOR[i]}"><i style="width:${(100 * done / n).toFixed(1)}%"></i><span>${['小盲注', '大盲注', 'Boss'][i]}</span></div>`;
  }).join('');
  // 格子：只追加新出结果的关
  const tiles = q('tiles');
  const anim = E.seen.size > 0;
  let newOk = 0, newBad = 0;
  for (const t of s.tiles.slice(-500)) {
    if (E.seen.has(t[0])) continue;
    E.seen.add(t[0]);
    if (anim) { if (t[1] === 'AC') newOk++; else newBad++; }
    const i = document.createElement('i');
    i.className = (t[1] === 'AC' ? '' : 'bad ' + t[1]) + (anim ? ' new' : '');
    i.style.setProperty('--bc', BLIND_COLOR[t[3] ?? 0]);
    i.title = `第 ${t[0]} 关 · ${t[1]}`;
    tiles.appendChild(i);
  }
  while (tiles.children.length > 500) tiles.firstChild.remove();
  for (let k = 0; k < Math.min(newOk, 5); k++) setTimeout(() => Sound.play('chip', s.streak - newOk + k), k * 90);
  const hasBugEv = s.events.some(e => e.seq > E.seq && e.type === 'bug');
  if (newBad && !hasBugEv) Sound.play('fail');
  // 事件：动效
  for (const ev of s.events.filter(e => e.seq > E.seq)) {
    E.seq = ev.seq;
    if (ev.type !== 'fail') Sound.play({blind_clear: 'clear', ante_up: 'ante', streak: 'streak', bug: 'bug'}[ev.type]);
    if (ev.type === 'blind_clear') { shake(2); Swirl.pulse([0.3, 0.3, 0.05], 0.8); popText(`${esc(ev.blind === 2 ? 'Boss 盲注' : ev.name)} <b>通过！</b>`, 'win'); }
    else if (ev.type === 'ante_up') { shake(3); Swirl.pulse([0.35, 0.25, 0.0], 1.2); setTimeout(() => popText(`底注 ${ev.ante}<small>Boss：${esc(ev.boss.name)}</small>`, 'ante'), 600); }
    else if (ev.type === 'streak') { shake(2); Swirl.pulse([0.45, 0.2, 0.0], 1); popText(`🔥 连胜 ${ev.streak}`, 'fire'); }
    else if (ev.type === 'bug') { shake(3); flash('rgba(254,95,85,.35)'); Swirl.pulse([0.5, -0.1, -0.1], 1.3); popText(`抓到 bug <b>${esc(ev.bug)}</b><small>${esc(ev.status)} · ${esc(ev.what)}</small>`, 'lose'); }
    else if (ev.type === 'fail') { shake(1); }
  }
  if (E.prevState !== s.state) {
    if (s.state === 'finished') Sound.play(s.failed ? 'lose' : 'win');
    if (s.state === 'running' && E.prevState === 'compiling') Sound.play('shuffle');
    E.prevState = s.state;
  }
  // 横幅（编译 / 结束 / 出错）
  const win = s.state === 'finished' && !s.failed && !/手动/.test(s.reason);
  const lose = s.state === 'finished' && s.failed;
  let ban = '';
  if (s.state === 'compiling') ban = `<div class="bt-msg"><span class="spin"></span> 正在编译你的 CPU…</div>`;
  else if (s.state === 'paused') ban = `<div class="bt-msg">⏸ 已暂停</div>`;
  else if (s.state === 'error') ban = `<div class="bt-end lose"><h2>${esc(s.reason)}</h2><p>${esc(s.message)}</p>${s.compile && s.compile.diagnostics ? `<pre class="code" style="max-height:260px">${esc(s.compile.diagnostics)}</pre>` : ''}</div>`;
  else if (s.state === 'finished') {
    const stat = (k, v) => `<div><div class="lbl">${k}</div><div class="px v">${v}</div></div>`;
    ban = `<div class="bt-end ${win ? 'win' : lose ? 'lose' : ''}"><h2>${win ? '胜利！' : lose ? (s.mode === 'challenge' ? '游戏结束' : '跑完了') : '已结束'}</h2><p>${esc(s.reason)}${lose ? `，共抓到 ${s.bugs.length} 种 bug（${s.failed} 关出错）` : win ? `，${s.played} 关全部通过` : ''}</p>
      <div class="bt-endstats">${stat('得分', fmtNum(s.score))}${stat('最佳一手', s.best_hand ? `${fmtNum(s.best_hand.chips)}×${s.best_hand.mult}` : '-')}${stat('到达底注', s.ante)}${stat('最长连胜', s.best_streak)}${stat('关卡', s.played)}${stat('用时', fmtDur(s.elapsed))}</div>
      ${medalsOf(s).length ? `<div class="medals">${medalsOf(s).map(m => `<span>${m}</span>`).join('')}</div>` : ''}</div>`;
  }
  if (q('banner')._h !== ban) { q('banner').innerHTML = ban; q('banner')._h = ban; }
  // 控制按钮
  const ctl = live
    ? `${s.state === 'running' ? '<button class="bbtn blue" data-c="pause">暂停</button>' : ''}${s.state === 'paused' ? '<button class="bbtn orange" data-c="resume">继续</button>' : ''}<button class="bbtn red" data-c="stop">结束这一局</button>`
    : `<button class="bbtn orange" data-c="again">再来一局</button><button class="bbtn" data-c="setup">回到设置</button>`;
  if (q('ctl')._h !== ctl) {
    q('ctl').innerHTML = ctl; q('ctl')._h = ctl;
    $$('[data-c]', q('ctl')).forEach(b => b.onclick = async () => {
      const c = b.dataset.c;
      if (c === 'setup') { E.id = null; store.set('e.id', null); endlessShowSetup(); return; }
      if (c === 'again') { E.id = null; store.set('e.id', null); endlessShowSetup(); $('#eSeed').value = ''; endlessStart(); return; }
      if (c === 'stop' && !confirm('结束这一局？已经跑完的结果会保留。')) return;
      try { const r = await api(`/api/endless/${s.id}/control`, {action: c}); q('ctl')._h = null; renderArena(r); endlessWatch(s.id, true); } catch (e) { toast(e.message); }
    });
  }
  renderJokers(s);
}
function medalsOf(s) {
  const m = [];
  if (s.ante > 1) m.push(`🃏 到达底注 ${s.ante}`);
  if (s.played >= 1000) m.push('🥇 千关');
  if (s.best_streak >= 100) m.push(`🔥 最长连胜 ${s.best_streak}`);
  if (s.played >= 100 && !s.failed) m.push('💎 零失误');
  if (s.level === 'hard' && s.played >= 200 && !s.failed) m.push('🛡 高赌注无伤');
  return m;
}

/* ---------------- bug 卡牌（像小丑牌的小丑栏） */
const RARITY = {TLE: ['legend', '传说'], RE: ['legend', '传说'], WA: ['rare', '稀有']};
function rarityOf(b) {
  if (b.status !== 'WA') return RARITY[b.status] || ['rare', '稀有'];
  return b.count >= 20 ? ['common', '常见'] : b.count >= 5 ? ['uncommon', '少见'] : ['rare', '稀有'];
}
function renderJokers(s) {
  const q = E.q;
  const sig = JSON.stringify(s.bugs.map(b => [b.key, b.count, b.shrink]));
  q('jokernote').textContent = s.bugs.length ? `按“出错指令 + 错误类型”合并；同一根源有时会表现成两种（比如 sb 写错导致后面的 lw 读错）。点卡片看详情` : (s.state === 'finished' ? '一个都没有，干净！' : '还没有，继续闯关');
  if (E.bugsig === sig) return;
  const firstTime = E.bugsig === null;
  E.bugsig = sig;
  const row = q('jokers');
  const had = new Set($$('.joker', row).map(c => c.dataset.key));
  row.innerHTML = '';
  s.bugs.forEach((b, i) => {
    const [cls, label] = rarityOf(b);
    const c = document.createElement('div');
    c.className = `joker ${cls}${!had.has(b.key) && !firstTime ? ' deal' : ''}${E.open === b.key ? ' sel' : ''}`;
    c.dataset.key = b.key;
    c.style.setProperty('--rot', ((i % 5) - 2) * 1.2 + 'deg');
    c.innerHTML = `<div class="jk-in"><div class="jk-top"><span class="id">${esc(b.id)}</span><span class="jk-st">${esc(b.status)}</span></div>
      <div class="jk-art px">${esc(b.what.length > 8 ? b.what.slice(0, 8) : b.what)}</div>
      <div class="jk-txt">第 ${b.first_round} 关首次出现<br>共 <b>${b.count}</b> 次</div>
      <div class="jk-rar">${label}${b.shrink ? ' · 已缩短' : ''}</div></div>`;
    tilt(c);
    c.onclick = () => openBug(s, b.key);
    row.appendChild(c);
  });
  if (E.open) openBug(s, E.open, true);
  else if (s.mode === 'challenge' && s.state === 'finished' && s.bugs.length && s.bugs[0].shrink) openBug(s, s.bugs[0].key);
}
function tilt(card) {
  if (REDUCED) return;
  card.onmousemove = e => {
    const r = card.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
    card.style.setProperty('--rx', (-y * 14).toFixed(1) + 'deg'); card.style.setProperty('--ry', (x * 16).toFixed(1) + 'deg');
  };
  card.onmouseleave = () => { card.style.setProperty('--rx', '0deg'); card.style.setProperty('--ry', '0deg'); };
}
function openBug(s, key, refresh) {
  const bug = s.bugs.find(b => b.key === key);
  const box = E.q('detail');
  if (!bug) { box.innerHTML = ''; return; }
  if (refresh && box.dataset.key === key) return;
  E.open = key;
  $$('.joker', E.q('jokers')).forEach(c => c.classList.toggle('sel', c.dataset.key === key));
  box.dataset.key = key;
  const r = bug.result || {};
  box.innerHTML = `<div class="bt-detail"><div class="row" style="gap:10px;flex-wrap:wrap"><b class="id">${esc(bug.id)}</b><span class="status-${bug.status}"><b>${bug.status}</b></span><span class="tag">${esc(bug.what)}</span>
      <span>出现 <b>${bug.count}</b> 次，第一次在第 ${bug.first_round} 关</span><span class="faint">${esc(bug.title)} · 种子 ${bug.seed}</span><span class="grow"></span>
      <button class="btn sm primary" data-b="shrink">${bug.shrink ? '查看最小复现' : '缩到最小'}</button><button class="btn sm" data-b="wave">原程序波形</button><button class="btn sm" data-b="save">存为自定义测试</button><button class="btn sm ghost" data-b="close">收起</button></div>
    <div style="margin-top:8px">${esc(r.message || '')}</div>
    ${r.expected != null || r.actual != null ? `<div class="diff"><span class="k">期望</span><span class="exp">${esc(r.expected)}</span><span class="k">实际</span><span class="act">${esc(r.actual)}</span></div>` : ''}
    ${r.hints && r.hints.length ? '<ul class="hints">' + r.hints.map(x => `<li>${esc(x)}</li>`).join('') + '</ul>' : ''}
    <div data-b="extra"></div></div>`;
  const extra = box.querySelector('[data-b="extra"]');
  const job = {id: null, problem: `无尽模式_${s.stage}_${bug.id}`}, rr = {id: bug.id, where: r.where || []};
  box.querySelector('[data-b="close"]').onclick = () => { E.open = null; box.innerHTML = ''; box.dataset.key = ''; $$('.joker', E.q('jokers')).forEach(c => c.classList.remove('sel')); };
  box.querySelector('[data-b="shrink"]').onclick = async () => {
    if (bug.shrink) { watchShrink(extra, job, rr, bug.shrink); return; }
    try { const it = await api(`/api/endless/${s.id}/shrink`, {bug: bug.key}); bug.shrink = it.id; watchShrink(extra, job, rr, it.id); } catch (e) { toast(e.message); }
  };
  box.querySelector('[data-b="wave"]').onclick = () => { extra._wave = null; loadWave(extra, job, rr, {endless: s.id, bug: bug.key}); };
  box.querySelector('[data-b="save"]').onclick = async () => {
    try { const x = await api(`/api/endless/${s.id}/export`, {bug: bug.key}); saveAsCustom(`无尽 ${bug.id} 第${x.round}关`, x.asm, x.customs, s.stage); } catch (e) { toast(e.message); }
  };
  if (bug.shrink) watchShrink(extra, job, rr, bug.shrink);
}

/* ---------------- 像素火焰（模仿小丑牌计分框着火：蓝色筹码火、红色倍率火） */
const PAL = {
  blue: [[10, 40, 120, 0.55], [20, 90, 220, 0.85], [40, 150, 255, 1], [120, 210, 255, 1], [230, 250, 255, 1]],
  red: [[110, 10, 10, 0.55], [200, 35, 25, 0.9], [255, 90, 40, 1], [255, 170, 60, 1], [255, 245, 200, 1]],
  gold: [[120, 40, 0, 0.5], [220, 90, 10, 0.85], [255, 150, 30, 1], [255, 210, 80, 1], [255, 250, 220, 1]],
};
const Flames = {
  list: [], raf: 0, t0: performance.now(),
  add(host, anchor, pal, seed) {
    const cv = document.createElement('canvas');
    cv.className = 'flame';
    host.prepend(cv);
    const f = {cv, ctx: cv.getContext('2d'), host, anchor, pal: PAL[pal], seed, level: 0, target: 0, flare: 0};
    this.list.push(f);
    return f;
  },
  clear() { this.list = []; cancelAnimationFrame(this.raf); this.raf = 0; },
  set(f, target) { f.target = target; this.kick(); },
  flare(f, amt) { if (f.target > 0) { f.flare = Math.min(0.6, f.flare + amt); this.kick(); } },
  kick() { if (!this.raf && !REDUCED) this.raf = requestAnimationFrame(() => this.frame()); },
  frame() {
    this.raf = 0;
    const t = (performance.now() - this.t0) / 1000;
    let busy = false;
    for (const f of this.list) {
      if (!f.cv.isConnected) continue;
      f.level += (f.target - f.level) * 0.06;
      f.flare *= 0.92;
      const lv = Math.min(1.25, f.level + f.flare);
      f.cv.classList.toggle('on', lv > 0.02);
      if (lv <= 0.02) { if (f.target > 0) busy = true; continue; }
      busy = true;
      // 尺寸：宽度跟着锚点，高度 = 锚点高度的 3 倍
      const a = f.anchor, hostR = f.host.getBoundingClientRect(), r = a.getBoundingClientRect();
      const cssW = r.width * 1.16, cssH = r.height * 3.2;
      f.cv.style.width = cssW + 'px'; f.cv.style.height = cssH + 'px';
      f.cv.style.left = (r.left - hostR.left - r.width * 0.08) + 'px';
      f.cv.style.top = (r.top - hostR.top + r.height * 0.4 - cssH) + 'px';
      const W = Math.max(24, Math.round(cssW / 3.2)), H = Math.max(24, Math.round(W * cssH / cssW));
      if (f.cv.width !== W || f.cv.height !== H) { f.cv.width = W; f.cv.height = H; f.img = f.ctx.createImageData(W, H); }
      drawFlame(f, W, H, t, lv);
    }
    if (busy) this.kick();
  },
};
function hash2(x, y) { const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return s - Math.floor(s); }
function noise2(x, y) {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi;
  const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
  const a = hash2(xi, yi), b = hash2(xi + 1, yi), c = hash2(xi, yi + 1), d = hash2(xi + 1, yi + 1);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}
function drawFlame(f, W, H, t, lv) {
  const data = f.img.data, pal = f.pal, s = f.seed;
  for (let x = 0; x < W; x++) {
    const nx = x / (W - 1) * 2 - 1;
    const taper = Math.max(0, 1 - Math.pow(Math.abs(nx), 2.6));
    // 几条火舌：不同频率的正弦叠加，向上跳动
    const k1 = 0.5 + 0.5 * Math.sin(x * 0.5 + t * 4.2 + s), k2 = 0.5 + 0.5 * Math.sin(x * 0.83 - t * 5.7 + s * 2.3);
    const peaks = Math.max(k1 * k1 * k1, 0.8 * k2 * k2 * k2);
    const tongue = 0.22 + 0.7 * peaks + 0.25 * noise2(x * 0.18 + s, t * 2.4);
    const colH = H * lv * 0.9 * taper * tongue;
    for (let y = 0; y < H; y++) {
      const yy = H - 1 - y;                       // 0 = 底部
      const i = (y * W + x) * 4;
      if (colH < 3.5 || yy > colH + 3) { data[i + 3] = 0; continue; }
      const lean = Math.sin(yy * 0.18 + t * 3.1 + s) * (yy / H) * 2.2;    // 越往上越摇摆
      const n = noise2(x * 0.3 + lean, yy * 0.26 - t * 7 + s);
      let v = (colH - yy) / colH + (n - 0.5) * (0.45 + 0.6 * yy / Math.max(1, colH));
      v *= 0.65 + 0.5 * taper;
      if (v <= 0.04) { data[i + 3] = 0; continue; }
      const k = v > 0.9 ? 4 : v > 0.68 ? 3 : v > 0.45 ? 2 : v > 0.22 ? 1 : 0;   // 分档上色：像素画的硬边
      const c = pal[k];
      data[i] = c[0]; data[i + 1] = c[1]; data[i + 2] = c[2]; data[i + 3] = 255 * c[3];
    }
  }
  f.ctx.putImageData(f.img, 0, 0);
}
function flameLevel(streak) {
  if (streak < 20) return 0;
  return Math.min(1, 0.3 + (streak - 20) / 260);
}

/* ---------------- 音效与音乐（WebAudio 实时合成，原创旋律，不用任何外部音频文件） */
const Sound = {
  ctx: null, on: store.get('e.sfx', true), musicOn: store.get('e.music', true), vol: store.get('e.vol', 0.6),
  last: 0, step: 0, next: 0, timer: 0, boss: false, paused: false,
  ensure() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      const c = this.ctx = new AC();
      this.comp = c.createDynamicsCompressor(); this.comp.threshold.value = -18; this.comp.ratio.value = 4; this.comp.connect(c.destination);
      this.master = c.createGain(); this.master.gain.value = this.vol; this.master.connect(this.comp);
      this.sfx = c.createGain(); this.sfx.gain.value = 0.9; this.sfx.connect(this.master);
      this.mus = c.createGain(); this.mus.gain.value = 0; this.mus.connect(this.master);
      this.lp = c.createBiquadFilter(); this.lp.type = 'lowpass'; this.lp.frequency.value = 3800; this.lp.Q.value = 0.5; this.lp.connect(this.mus);
      // 一点点回声，让音乐像在牌桌边的小酒馆
      const d = c.createDelay(); d.delayTime.value = 0.27; const fb = c.createGain(); fb.gain.value = 0.14;
      const wet = c.createGain(); wet.gain.value = 0.16;
      this.lp.connect(d); d.connect(fb); fb.connect(d); d.connect(wet); wet.connect(this.mus);
      const n = c.sampleRate; this.noiseBuf = c.createBuffer(1, n, n);
      const ch = this.noiseBuf.getChannelData(0); for (let i = 0; i < n; i++) ch[i] = Math.random() * 2 - 1;
    }
    if (this.ctx.state === 'suspended') this.ctx.resume();
    return this.ctx;
  },
  setVol(v) { this.vol = v; store.set('e.vol', v); if (this.master) this.master.gain.value = v; },
  // ---- 合成积木
  tone(freq, dur, {type = 'sine', gain = 0.3, at = 0, attack = 0.005, dest = null, slide = null} = {}) {
    const c = this.ctx; if (!c) return;
    const t = c.currentTime + at, o = c.createOscillator(), g = c.createGain();
    o.type = type; o.frequency.setValueAtTime(freq, t);
    if (slide) o.frequency.exponentialRampToValueAtTime(slide, t + dur);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(gain, t + attack); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    o.connect(g); g.connect(dest || this.sfx); o.start(t); o.stop(t + dur + 0.05);
  },
  noise(dur, {at = 0, gain = 0.2, type = 'bandpass', freq = 2000, q = 1, dest = null, sweep = null} = {}) {
    const c = this.ctx; if (!c) return;
    const t = c.currentTime + at, src = c.createBufferSource(), f = c.createBiquadFilter(), g = c.createGain();
    src.buffer = this.noiseBuf; f.type = type; f.frequency.setValueAtTime(freq, t); f.Q.value = q;
    if (sweep) f.frequency.exponentialRampToValueAtTime(sweep, t + dur);
    g.gain.setValueAtTime(gain, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    src.connect(f); f.connect(g); g.connect(dest || this.sfx); src.start(t, Math.random() * 0.5); src.stop(t + dur + 0.05);
  },
  // ---- 音效
  play(name, arg) {
    if (!this.on || !CARD() || !this.ensure()) return;
    const S = [523.25, 587.33, 659.25, 783.99, 880, 1046.5, 1174.7, 1318.5];   // 五声音阶，连胜越长音越高
    if (name === 'chip') {           // 一关通过：筹码碰撞的“嗒”
      const now = performance.now(); if (now - this.last < 70) return; this.last = now;
      const f = S[(arg || 0) % S.length];
      this.tone(f, 0.09, {type: 'triangle', gain: 0.12});
      this.tone(f * 2, 0.05, {type: 'sine', gain: 0.05});
      this.noise(0.03, {gain: 0.05, freq: 6000, q: 2});
    } else if (name === 'fail') {    // 出错：低沉的“咚”
      this.tone(160, 0.35, {type: 'sawtooth', gain: 0.18, slide: 55});
      this.noise(0.25, {gain: 0.18, type: 'lowpass', freq: 600});
    } else if (name === 'clear') {   // 盲注通过：上行琶音
      [0, 2, 4, 7].forEach((k, i) => { this.tone(S[k] * (k === 7 ? 1 : 1), 0.35, {type: 'triangle', gain: 0.16, at: i * 0.07}); this.tone(S[k] * 2, 0.25, {gain: 0.05, at: i * 0.07}); });
    } else if (name === 'ante') {    // 新底注：和弦 fanfare
      [[261.6, 329.6, 392], [293.7, 370, 440], [329.6, 415.3, 493.9, 659.3]].forEach((ch, i) =>
        ch.forEach(f => this.tone(f, i === 2 ? 0.9 : 0.22, {type: 'square', gain: 0.05, at: i * 0.16, attack: 0.01})));
      this.noise(0.6, {gain: 0.08, type: 'highpass', freq: 5000, at: 0.32});
    } else if (name === 'bug') {     // 抓到 bug：发牌的“唰”+ 小丑笑一样的下行三音
      this.noise(0.22, {gain: 0.22, freq: 1200, sweep: 5000, q: 0.8});
      [659.3, 622.3, 587.3].forEach((f, i) => this.tone(f, 0.16, {type: 'square', gain: 0.06, at: 0.12 + i * 0.11}));
      this.tone(98, 0.4, {type: 'sine', gain: 0.25, at: 0.05, slide: 60});
    } else if (name === 'streak') {  // 连胜里程碑：上滑 + 叮
      this.tone(300, 0.4, {type: 'sawtooth', gain: 0.07, slide: 1400});
      this.tone(1568, 0.5, {type: 'sine', gain: 0.12, at: 0.3}); this.tone(2093, 0.6, {type: 'sine', gain: 0.08, at: 0.38});
    } else if (name === 'shuffle') { // 开局洗牌
      for (let i = 0; i < 7; i++) this.noise(0.05, {gain: 0.12, freq: 2500 + i * 300, q: 1.5, at: i * 0.045});
    } else if (name === 'click') {
      this.tone(900, 0.04, {type: 'square', gain: 0.04});
    } else if (name === 'win') {
      [523.3, 659.3, 784, 1046.5, 1318.5].forEach((f, i) => this.tone(f, 0.5, {type: 'triangle', gain: 0.14, at: i * 0.09}));
    } else if (name === 'lose') {
      [392, 370, 349.2, 329.6].forEach((f, i) => this.tone(f, 0.4, {type: 'triangle', gain: 0.14, at: i * 0.2}));
      this.tone(82.4, 1.2, {type: 'sine', gain: 0.25, at: 0.8});
    }
  },
  // ---- 音乐：原创的慢摇小酒馆循环（A 小调，8 小节，约 96 BPM）
  startMusic() {
    if (!this.musicOn || !CARD() || !this.ensure() || this.timer) return;
    const c = this.ctx;
    this.mus.gain.cancelScheduledValues(c.currentTime);
    this.mus.gain.setTargetAtTime(0.4, c.currentTime, 0.8);
    this.next = c.currentTime + 0.1; this.step = 0;
    this.timer = setInterval(() => this.schedule(), 25);
  },
  stopMusic(fade = 0.6) {
    if (!this.timer) return;
    clearInterval(this.timer); this.timer = 0;
    if (this.ctx) this.mus.gain.setTargetAtTime(0, this.ctx.currentTime, fade / 3);
  },
  setMood({boss, paused}) {
    this.boss = !!boss; this.paused = !!paused;
    if (this.ctx) this.lp.frequency.setTargetAtTime(paused ? 500 : 3800, this.ctx.currentTime, 0.2);
  },
  schedule() {
    const c = this.ctx, spb = 60 / (this.boss ? 104 : 96) / 4;   // 十六分音符时长
    // 和弦（根音 MIDI、三和弦+七音）
    const prog = [[57, [0, 3, 7, 10]], [62, [0, 3, 7, 10]], [55, [0, 4, 7, 10]], [60, [0, 4, 7, 11]],
                  [53, [0, 4, 7, 11]], [59, [0, 3, 6, 10]], [52, [0, 4, 7, 10]], [57, [0, 3, 7, 10]]];
    const mtof = m => 440 * Math.pow(2, (m - 69) / 12);
    while (this.next < c.currentTime + 0.12) {
      const s = this.step % 128, bar = Math.floor(s / 16), b = s % 16, t = this.next - c.currentTime;
      const [root, ch] = prog[bar];
      // 贝斯：根音-五度-八度，带切分
      const bass = {0: 0, 3: 7, 6: 12, 8: 0, 10: 7, 14: 10}[b];
      if (bass !== undefined) this.tone(mtof(root - 24 + bass), spb * 2.6, {type: 'sine', gain: 0.24, at: t, dest: this.lp, attack: 0.012});
      // 电钢琴：反拍的和弦切音
      if (b === 2 || b === 6 || b === 10 || (b === 13 && bar % 2)) ch.forEach(k => {
        this.tone(mtof(root + k), spb * 2.2, {type: 'sine', gain: 0.04, at: t, dest: this.lp, attack: 0.012});
      });
      // 旋律：每两小节一句的小动机（五声音阶），Boss 时更密
      const mel = [[0, 12], [3, 15], [6, 19], [10, 17], [14, 15]];
      if (bar % 2 === 1 || this.boss) for (const [pos, iv] of mel) if (pos === b && (bar + pos) % 3 !== 2)
        this.tone(mtof(57 + iv + (bar >= 4 ? -2 : 0)), spb * 2.5, {type: 'triangle', gain: 0.05, at: t, dest: this.lp, attack: 0.015});
      // 鼓：底鼓 1、3 拍，军鼓 2、4 拍，踩镲八分（Boss 时十六分）
      // 鼓只保留柔和的底鼓和闷军鼓，去掉持续的高频噪声（踩镲），避免“沙沙”的底噪
      if (b === 0 || b === 8 || b === 11) this.tone(110, 0.16, {type: 'sine', gain: 0.26, at: t, dest: this.lp, slide: 45, attack: 0.003});
      if (b === 4 || b === 12) { this.noise(0.07, {gain: 0.035, type: 'lowpass', freq: 1400, at: t, dest: this.lp}); this.tone(190, 0.08, {type: 'sine', gain: 0.06, at: t, dest: this.lp, slide: 120}); }
      if (this.boss && !this.paused && b % 4 === 2) this.tone(2637, 0.03, {type: 'sine', gain: 0.012, at: t, dest: this.lp});
      this.next += spb; this.step++;
    }
  },
};
// 浏览器要求先有一次点击才能出声：在无尽模式页面里的第一次点击时启动
document.addEventListener('pointerdown', () => {
  if (!CARD()) return;
  Sound.ensure(); Sound.startMusic();
}, true);
setCardMode(store.get('cardMode', false), false);

/* ---------------- Card Mode 下的题库评测：发牌动画、音效、结算弹字 */
const JT = {job: null, seen: new Map()};
function cardJudgeTick(job, el) {
  if (JT.job !== job.id) { JT.job = job.id; JT.seen = new Map(); JT.done = false; JT.first = true; JT.quietDone = job.quiet && (job.state === 'done' || job.state === 'error'); }
  if (JT.quietDone) JT.done = true;
  const sum = job.summary || {};
  const results = (sum.results && sum.results.length ? sum.results : job.results) || [];
  let k = 0;
  for (const r of results) {
    if (JT.seen.get(r.id) === r.status) continue;
    JT.seen.set(r.id, r.status);
    if (JT.first || job.restored) continue;
    const pt = el.querySelector(`.pt[data-id="${CSS.escape(r.id)}"]`);
    if (pt) pt.classList.add('new');
    if (k < 6) { const kk = k; setTimeout(() => Sound.play(r.status === 'AC' ? 'chip' : 'fail', JT.seen.size + kk), kk * 80); }
    k++;
  }
  JT.first = false;
  if (CARD()) $$('.pt', el).forEach(pt => { const inn = pt.querySelector('.pt-in'); if (!inn || pt._tilt) return; pt._tilt = 1;
    pt.onmousemove = e => { const r = pt.getBoundingClientRect(); inn.style.setProperty('--rx', (-((e.clientY - r.top) / r.height - .5) * 14).toFixed(1) + 'deg'); inn.style.setProperty('--ry', (((e.clientX - r.left) / r.width - .5) * 16).toFixed(1) + 'deg'); };
    pt.onmouseleave = () => { inn.style.setProperty('--rx', '0deg'); inn.style.setProperty('--ry', '0deg'); }; });
  if (job.state === 'done' && !JT.done && !job.restored) {
    JT.done = true;
    const total = sum.total || results.length, passed = results.filter(r => r.status === 'AC').length;
    if (sum.compile && sum.compile.ok === false) { popText('编译失败', 'lose'); Sound.play('lose'); shake(2); }
    else if (total && passed === total) { popText(`全部通过！<small>${passed} / ${total}</small>`, 'win'); Sound.play('win'); shake(2); Swirl.pulse([0.3, 0.3, 0.05], 1); }
    else { popText(`<b>${total - passed}</b> 个测试点没过<small>${passed} / ${total}</small>`, 'lose'); Sound.play('lose'); shake(3); flash('rgba(254,95,85,.3)'); }
  }
}
