'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem('co2.' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('co2.' + k, JSON.stringify(v)); } catch {} },
};
const STAGES = ['P0', 'P1', 'P2', 'P3', 'P4', 'P5', 'P6', 'P7'];
const PRE_CPU = s => s === 'P0' || s === 'P1' || s === 'P2';
const STATUS_NAME = {AC: '通过', WA: '答案错误', TLE: '超时', CE: '编译错误', RE: '运行错误'};
const KIND_NAME = {alu: '运算', alui: '运算', load: '访存', store: '存储', branch: '跳转', mdu: '乘除', custom: '新指令', hazard: '冒险矩阵', user: '我的题库', base: '基础', asm: '汇编', verilog: 'Verilog', logisim: 'Logisim'};
const BACKEND_SHORT = {icarus: 'Icarus', 'icarus-native': 'Icarus 本机', isim: 'ISim', 'ise-icarus': 'ISE+Icarus', logisim: 'Logisim'};
const S = {problems: {}, status: null, stage: store.get('stage', 'P6'), key: null, poll: null, sel: null};

function toast(msg, ms = 2600) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), ms); }
async function api(path, body) {
  const opt = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)};
  const r = await fetch(path, opt);
  const ct = r.headers.get('content-type') || '';
  const data = ct.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error(data.error || data || r.statusText);
  return data;
}

/* ---------------- 导航 */
function showPage(name) {
  $$('#nav button').forEach(b => b.classList.toggle('on', b.dataset.page === name));
  $$('.page').forEach(p => p.classList.toggle('on', p.id === 'page-' + name));
  if (name === 'history') loadHistory();
  if (name === 'settings') renderSettings();
  if (name === 'isefix') renderIseFix();
  if (name === 'ta') renderTa();
  if (name === 'gen' && store.get('gSrcTab', 'code') === 'rtl') renderRtl();
  if (name === 'endless') endlessEnter(); else clearTimeout(E.timer);
}
$$('#nav button').forEach(b => b.onclick = () => { if (b.classList.contains('on')) return; uiVT(() => showPage(b.dataset.page)); history.replaceState(null, '', '#/' + b.dataset.page + (b.dataset.page === 'judge' && S.key ? '/' + S.key : '')); });
$('#tcPill').onclick = () => { showPage('settings'); history.replaceState(null, '', '#/settings'); };



/* ---------------- 题面翻译 */
const RT = {answers: {}, parsed: null, result: null, timer: null, inited: false, stage: store.get('rtStage', 'P5')};
const RT_SNIPPETS = [
  ['GPR[rs]', 'GPR[rs]'], ['GPR[rt]', 'GPR[rt]'], ['memory[…]', 'memory[vAddr]'], ['取位 x_{31..0}', '_{31..0}'], ['拼接 ||', ' || '],
  ['重复 0^{n}', '0^{2}'], ['sign_extend()', 'sign_extend(offset)'], ['zero_extend()', 'zero_extend(immediate)'],
  ['if … endif', 'if  then\n    \nendif'], ['for … endfor', 'for i in 0 .. 31\n    \nendfor'],
  ['分支目标', 'PC ← PC + 4 + sign_extend(offset || 0^{2})'], ['链接 $31', 'GPR[31] ← PC + 8'], ['清空延迟槽', 'NullifyCurrentInstruction()'],
  ['33 位相加判溢出', 'temp ← (GPR[rs]_{31} || GPR[rs]) + (GPR[rt]_{31} || GPR[rt])\nif temp_{32} ≠ temp_{31} then\n    \nendif'],
];
const RT_EXAMPLE = `# 题目：bovall
## 格式
bovall rs, rt, offset
## 编码
| 31..26 | 25..21 | 20..16 | 15..0 |
| --- | --- | --- | --- |
| 011001 | rs | rt | offset |
## 描述
若 rs 与 rt 按有符号数相加溢出，则跳转并把 PC + 8 写入 $31；否则不跳转并清空延迟槽。
## 操作
temp ← (GPR[rs]_{31} || GPR[rs]) + (GPR[rt]_{31} || GPR[rt])
GPR[31] ← PC + 8
if temp_{32} ≠ temp_{31} then
    PC ← PC + 4 + sign_extend(offset || 0^{2})
else
    NullifyCurrentInstruction()
endif`;

function renderRtl() {
  if (RT.inited) return;
  RT.inited = true;
  $('#rtPalette').innerHTML = RT_SNIPPETS.map(([l, t], i) => `<button data-i="${i}">${esc(l)}</button>`).join('');
  $$('#rtPalette button').forEach(b => b.onclick = () => rtInsert(RT_SNIPPETS[+b.dataset.i][1]));
  $('#rtText').value = store.get('rtText', '');
  $('#rtText').oninput = () => { store.set('rtText', $('#rtText').value); if (RT.parsed) rtSchedule(); };
  $('#rtParse').onclick = () => rtParse();
  $('#rtExample').onclick = () => { $('#rtText').value = RT_EXAMPLE; store.set('rtText', RT_EXAMPLE); rtParse(); };
  ['#rtSyntax', '#rtPattern'].forEach(id => $(id).oninput = () => rtSchedule());
  // 改指令名时写法里的名字跟着改
  $('#rtName').onfocus = () => { RT.lastName = $('#rtName').value.trim(); };
  $('#rtName').oninput = () => {
    const nm = $('#rtName').value.trim(), sy = $('#rtSyntax').value;
    if (nm && /^\w+$/.test(nm) && RT.lastName && sy.split(/\s/)[0] === RT.lastName) {
      $('#rtSyntax').value = nm + sy.slice(RT.lastName.length);
      if (RT.guessed && RT.guessed.syntax === sy) RT.guessed.syntax = $('#rtSyntax').value;
    }
    if (nm) RT.lastName = nm;
    rtSchedule();
  };
  $('#rtSuggest').onclick = () => {
    const s = RT.result && RT.result.suggest;
    if (!s) return toast('先让 RTL 翻译成功，才能按用到的字段猜写法');
    const nm = ($('#rtName').value.trim() || 'newinstr');
    $('#rtSyntax').value = s.syntax.replace(/^\S+/, nm); $('#rtPattern').value = s.pattern;
    rtTranslate();
  };
  if ($('#rtText').value.trim()) rtParse();
}
function rtInsert(t) {
  const el = $('#rtText'); const a = el.selectionStart, b = el.selectionEnd;
  el.value = el.value.slice(0, a) + t + el.value.slice(b);
  el.selectionStart = el.selectionEnd = a + t.length; el.focus();
  el.dispatchEvent(new Event('input'));
}
function rtSchedule() { clearTimeout(RT.timer); RT.timer = setTimeout(() => rtTranslate(), 500); }
async function rtParse() {
  const text = $('#rtText').value;
  if (!text.trim()) return toast('先贴题面或写几行 RTL');
  try {
    const p = await api('/api/rtl/parse', {text});
    RT.parsed = p; RT.answers = {}; RT.guessed = null;
    if (p.stage && p.stage !== G.stage) { G.stage = p.stage; store.set('gStage', p.stage); renderStageSeg($('#gStage'), G.stage, G.setStage, ['P4', 'P5', 'P6', 'P7']); genPicker.refresh(); customPicker && customPicker.refresh(); }
    $('#rtName').value = p.name || ''; $('#rtSyntax').value = p.syntax || ''; $('#rtPattern').value = p.pattern || '';
    $('#rtFieldsCard').hidden = false;
    await rtTranslate(true);
  } catch (e) { toast(e.message, 6000); }
}
async function rtTranslate(first) {
  if (!RT.parsed) return;
  if (!first) {
    try { const p = await api('/api/rtl/parse', {text: $('#rtText').value}); RT.parsed.rtl = p.rtl; RT.parsed.description = p.description; } catch (e) {}
  }
  try {
    const r = await api('/api/rtl/translate', {rtl: RT.parsed.rtl, stage: G.stage, name: $('#rtName').value, syntax: $('#rtSyntax').value,
      pattern: $('#rtPattern').value, description: RT.parsed.description || '', answers: RT.answers});
    RT.result = r;
    // 只有 RTL、没给编码：直接套上按字段猜的写法和编码，马上就能往下走；卡片上提示“是猜的”
    if (r.ok && r.suggest && !$('#rtPattern').value.trim()) {
      const nm = $('#rtName').value.trim() || 'newinstr';
      $('#rtName').value = nm;
      $('#rtSyntax').value = r.suggest.syntax.replace(/^\S+/, nm); $('#rtPattern').value = r.suggest.pattern;
      RT.guessed = {syntax: $('#rtSyntax').value, pattern: r.suggest.pattern, name: nm};
      return rtTranslate();
    }
    rtRender();
  } catch (e) { toast(e.message, 6000); }
}
function rtRender() {
  const r = RT.result, p = RT.parsed;
  const todo = [];
  if (p.operands_guessed) todo.push('题面没写指令格式，写法是按编码里的字段猜的，请核对操作数顺序');
  if ((p.todo || []).includes('opcode') || (p.todo || []).includes('funct')) todo.push('题面没给 opcode / funct（xxxxxx），点“按 RTL 猜写法和编码”会自动选一个不冲突的，也可以自己填');
  const g = RT.guessed;
  if (g) {
    const left = [];
    if ($('#rtName').value.trim() === 'newinstr') left.push('指令名先叫 newinstr，改成题目里的名字');
    if ($('#rtSyntax').value.trim() === g.syntax) left.push(`写法是按 RTL 用到的字段猜的（${g.syntax}），核对操作数顺序`);
    if ($('#rtPattern').value.trim() === g.pattern) left.push(`编码是猜的（${g.pattern}，opcode/funct 选了基础指令和课程 MARS 都没用的），题目给了编码就照题目改`);
    if (left.length) todo.unshift('RTL 里没有指令格式和编码，已经先自动补上，可以直接往下走：' + left.join('；'));
    else RT.guessed = null;
  }
  $('#rtTodo').innerHTML = todo.length ? `<ul class="mars-warn">${todo.map(t => `<li>${esc(t)}</li>`).join('')}</ul>` : '';
  const qs = {};
  r.questions.forEach(q => (qs[q.line] = qs[q.line] || []).push(q));
  const counts = {ok: 0, ask: 0, error: 0};
  r.lines.forEach(l => { if (counts[l.status] !== undefined) counts[l.status]++; });
  $('#rtStat').textContent = `${counts.ok + counts.ask} 行已翻译` + (counts.ask ? `，${r.questions.length} 处要你确认` : '') + (counts.error ? `，${counts.error} 行翻译不了` : '');
  $('#rtLines').innerHTML = `<table class="table rt-table"><tbody>${r.lines.map(l => '<tr class="rt-' + l.status + '">'
    + `<td class="rt-no">${l.no}</td><td class="mono rt-src"><div class="rt-pre">${esc(l.rtl)}</div></td><td class="rt-py">`
    + (l.status === 'skip' ? `<span class="faint">${esc(l.msg || '跳过')}</span>` : `<div class="mono rt-pre">${esc((l.code || []).join('\n'))}</div>`)
    + (l.status === 'error' ? `<div class="rt-err">${esc(l.msg)}</div>` : (l.msg && l.status !== 'skip' ? `<div class="faint" style="font-size:12px">${esc(l.msg)}</div>` : ''))
    + (qs[l.no] || []).map(q => `<div class="rt-q"><span>${esc(q.text)}</span>` + q.options.map(o =>
        `<label><input type="radio" name="${esc(q.id)}" value="${esc(o.value)}" ${o.value === q.value ? 'checked' : ''}> ${esc(o.label)}</label>`).join('') + '</div>').join('')
    + '</td></tr>').join('')}</tbody></table>`;
  $$('#rtLines input[type=radio]').forEach(inp => inp.onchange = () => { RT.answers[inp.name] = inp.value; rtTranslate(); });
  $('#rtLinesCard').hidden = false;
  // 翻译成功、编码也齐了：同步到“出题写法”，第 2、3 步直接用
  let note = '';
  if (r.ok && !r.problems.length) {
    if ($('#gText').value !== r.decl) { $('#gText').value = r.decl; store.set('gText', r.decl); }
    note = '<div class="rt-sync">✓ 已同步到“出题写法”，可以去第 2 步生成测试点、评测，或在第 3 步检查质量、下载 .class。</div>';
  } else if (r.ok) {
    note = `<ul class="mars-warn">${r.problems.map(t => `<li>${esc(t)}</li>`).join('')}</ul>`;
  }
  $('#rtLines').insertAdjacentHTML('beforeend', note);
}

/* ---------------- 助教出题 */
const TA = {stage: store.get('taStage', 'P5'), types: store.get('taTypes', ['branch', 'alu', 'load']), level: store.get('taLevel', 2),
            count: store.get('taCount', 3), points: [], list: [], inited: false};
const TA_TYPES = {branch: '条件跳转', jump: '无条件跳转', alu: '运算', load: '读内存', store: '写内存', mdu: '乘除（P6）'};
const TA_POINTS = {
  branch: ['符号判断', '1 的个数', '溢出判断', '有符号比较', '无符号比较', '按位判断', '链接', '清空延迟槽', '前导/后导零'],
  jump: ['压栈', '跳到寄存器', '链接', '相对跳转修正', 'J 型跳转'],
  alu: ['1 的个数', '溢出判断', '有符号比较', '循环移位', '条件选择', '条件写回', '字节操作', '按位运算', '前导/后导零'],
  load: ['条件写回', '动态目的寄存器', '符号判断', '1 的个数', '按位判断'],
  store: ['条件写内存', '写内存变换', '符号判断', '按位判断'],
  mdu: ['条件乘法', '乘累加', '无符号乘法', '除法', 'HI/LO 同时写'],
};
const TA_GUIDE = `<p>课程的新指令名大多是几个缩写拼起来的，看名字就能猜出功能。助教出题按同样的规律起名：</p>
<table class="table"><tbody>
<tr><td class="mono">b / j</td><td>条件跳转 / 无条件跳转（beq、jal 的延续）；j 开头的常见花样：压栈（jap / jsp 的 p）、跳寄存器、目标再修正</td></tr>
<tr><td class="mono">l / s + w h b</td><td>读 / 写内存，后面跟宽度：字、半字、字节；末尾 u 表示零扩展</td></tr>
<tr><td class="mono">gez gtz lez ltz ez nz</td><td>和 0 比较：≥0、&gt;0、≤0、&lt;0、=0、≠0（有符号）</td></tr>
<tr><td class="mono">eq ne lt ge ltu geu</td><td>两个寄存器比较；带 u 的按无符号</td></tr>
<tr><td class="mono">ov / no</td><td>相加溢出 / 不溢出</td></tr>
<tr><td class="mono">odd ev po pe mo</td><td>奇数、偶数、1 的个数为奇 / 偶、1 比 0 多</td></tr>
<tr><td class="mono">al</td><td>And Link：把返回地址写进 $31（或 rd）</td></tr>
<tr><td class="mono">alc</td><td>只有跳转成立时才链接（不跳不写）</td></tr>
<tr><td class="mono">末尾 l</td><td>Likely：不跳转时清空延迟槽（bgezall = b + gez + al + l）</td></tr>
<tr><td class="mono">末尾 r</td><td>跳到寄存器里的地址（R 型）；读内存时表示“否则写 $31”</td></tr>
<tr><td class="mono">c… / mov… / sel…</td><td>计数（count）/ 条件传送 / 二选一</td></tr>
</tbody></table>
<p class="faint">生成的编码会避开基础指令、课程 MARS 自带指令和题库里已有的编码，名字也不会和它们重名，导入 MARS 时不会撞车。</p>`;

function taSeg(el, items, value, onPick) {
  el.innerHTML = items.map(([v, l]) => `<button data-v="${v}" class="${String(v) === String(value) ? 'on' : ''}">${l}</button>`).join('');
  el.querySelectorAll('button').forEach(b => b.onclick = () => { el.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); onPick(b.dataset.v); });
}
function taChips(el, items, chosen, onChange) {
  el.innerHTML = items.map(([v, l]) => `<button data-v="${esc(v)}" class="${chosen.includes(v) ? 'on' : ''}">${esc(l)}</button>`).join('');
  el.querySelectorAll('button').forEach(b => b.onclick = () => { b.classList.toggle('on'); onChange([...el.querySelectorAll('button.on')].map(x => x.dataset.v)); });
}
function taRenderPoints() {
  const pts = [...new Set(TA.types.flatMap(t => TA_POINTS[t] || []))];
  TA.points = TA.points.filter(p => pts.includes(p));
  taChips($('#taPoints'), pts.map(p => [p, p]), TA.points, v => { TA.points = v; });
}
function renderTa() {
  if (TA.inited) return;
  TA.inited = true;
  taSeg($('#taStage'), ['P4', 'P5', 'P6'].map(s => [s, s]), TA.stage, v => { TA.stage = v; store.set('taStage', v); taTypesUi(); });
  taSeg($('#taLevel'), [[1, '简单'], [2, '中等'], [3, '难']], TA.level, v => { TA.level = +v; store.set('taLevel', +v); });
  taSeg($('#taCount'), [1, 2, 3, 4, 6].map(n => [n, n + ' 道']), TA.count, v => { TA.count = +v; store.set('taCount', +v); });
  taTypesUi();
  $('#taGuide').innerHTML = TA_GUIDE;
  $('#taGo').onclick = () => taGenerate();
  TA.mix = store.get('taMix', 'ramp');
  taSeg($('#taMix'), [['ramp', '由易到难'], ['mid', '都中等'], ['hard', '都难']], TA.mix, v => { TA.mix = v; store.set('taMix', v); });
  $('#taSetGo').onclick = () => taGenerateSet();
  if (!TA.list.length) $('#taList').innerHTML = '<div class="card"><div class="bd faint">选好条件后点“生成题目”。每次生成都不一样，不满意就再点一次，或者在单道题上点“换一道”。</div></div>';
}
async function taGenerateSet() {
  const btn = $('#taSetGo');
  btn.disabled = true;
  $('#taList').innerHTML = '<div class="card"><div class="bd row"><span class="spin"></span> 正在组一套考题…</div></div>';
  try {
    const r = await api('/api/ta/set', {stage: TA.stage, mix: TA.mix, with_mdu: TA.stage === 'P6' && $('#taMdu').checked});
    TA.list = r.problems;
    TA.isSet = true;
    TA.setTitle = `${TA.stage} 上机模拟题`;
    taRenderList();
  } catch (e) { toast(e.message, 6000); }
  finally { btn.disabled = false; }
}
function taTypesUi() {
  $('#taMduWrap').style.display = TA.stage === 'P6' ? '' : 'none';
  const avail = Object.keys(TA_TYPES).filter(t => t !== 'mdu' || TA.stage === 'P6');
  TA.types = TA.types.filter(t => avail.includes(t));
  if (!TA.types.length) TA.types = ['branch'];
  taChips($('#taTypes'), avail.map(t => [t, TA_TYPES[t]]), TA.types, v => { TA.types = v.length ? v : ['branch']; store.set('taTypes', TA.types); taRenderPoints(); });
  taRenderPoints();
}
async function taGenerate(replaceIndex) {
  const btn = $('#taGo');
  btn.disabled = true;
  if (replaceIndex === undefined) $('#taList').innerHTML = '<div class="card"><div class="bd row"><span class="spin"></span> 正在组合指令…</div></div>';
  try {
    const avoid = TA.list.map(p => p.name), avoid_patterns = TA.list.map(p => p.pattern);
    const req = {stage: TA.stage, types: replaceIndex === undefined ? TA.types : [TA.list[replaceIndex].type], level: TA.level,
                 count: replaceIndex === undefined ? TA.count : 1, points: TA.points,
                 avoid: replaceIndex === undefined ? [] : avoid, avoid_patterns: replaceIndex === undefined ? [] : avoid_patterns};
    const r = await api('/api/ta/generate', req);
    if (replaceIndex === undefined) { TA.list = r.problems; TA.isSet = false; }
    else if (r.problems.length) TA.list[replaceIndex] = r.problems[0];
    taRenderList();
  } catch (e) { toast(e.message, 6000); }
  finally { btn.disabled = false; }
}
function taEncTable(p) {
  const W = {rs: 5, rt: 5, rd: 5, base: 5, shamt: 5, imm16: 16, offset16: 16, target26: 26};
  let hi = 31, head = '', body = '';
  for (const tok of p.pattern.split(' ')) {
    const w = /^[01x]+$/.test(tok) ? tok.length : W[tok];
    head += `<th>${w > 1 ? `${hi}..${hi - w + 1}` : hi}</th>`;
    body += `<td class="mono">${esc({imm16: 'imm', offset16: 'offset', target26: 'instr_index'}[tok] || tok)}</td>`;
    hi -= w;
  }
  return `<table class="table ta-enc"><thead><tr>${head}</tr></thead><tbody><tr>${body}</tr></tbody></table>`;
}
function taRenderList() {
  const bar = TA.isSet ? `<div class="card ta-setbar"><div class="bd">
      <div class="row" style="gap:10px;flex-wrap:wrap"><b>整套考题</b>
        <input id="taSetTitle" class="ta-title" value="${esc(TA.setTitle || '')}" placeholder="试卷标题">
        <button class="btn" id="taCheckAll">全部检查质量</button>
        <button class="btn" id="taExport">整套导出</button>
        <button class="btn primary" id="taSaveAll">整套存进模拟题</button></div>
      <div class="faint" style="font-size:12.5px;margin-top:8px">导出得到一个压缩包：学生版 / 助教版 Word 题面、每题的 .class、测试程序（汇编、机器码、标准输出）和出题写法。
        每道题都还能单独微调或“换一道”，换出来的题会避开这套里其他题的名字和编码。</div></div></div>`
    : TA.list.length > 1 ? `<div class="row ta-bar"><span class="faint">共 ${TA.list.length} 道。逐道看题面，满意的送去新指令页存进题库；不满意的点“换一道”。</span>
      <button class="btn" id="taCheckAll" style="margin-left:auto">全部检查质量</button></div>` : '';
  $('#taList').innerHTML = bar + TA.list.map((p, i) => `
    <div class="card ta-card" data-i="${i}">
      <div class="hd"><h3><span class="mono">${esc(p.name)}</span> <span class="faint" style="font-weight:500">${esc(p.title.split('：').slice(1).join('：'))}</span></h3>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <span class="tag">${esc(p.stage)} · ${esc(p.type_name)}</span>
          <span class="tag">${['', '简单', '中等', '难'][p.level] || ''}</span>
          ${p.points.map(x => `<span class="tag ta-pt">${esc(x)}</span>`).join('')}
          ${p.twins && p.twins.length ? `<span class="tag" style="color:var(--tle);background:var(--tle-bg)" title="随机输入下和这些题的写入、跳转完全一致">语义和 ${p.twins.map(t => esc(t.key + ' ' + t.name)).join('、')} 相同</span>` : ''}
        </div></div>
      <div class="bd">
        <div class="ta-sec"><b>编码</b>${taEncTable(p)}</div>
        <div class="ta-sec"><b>格式</b><div class="mono ta-fmt">${esc(p.syntax.replace('label', 'offset').replace(/\bimm\b/, 'immediate'))}</div></div>
        <div class="ta-sec"><b>描述</b><div>${esc(p.description)}</div></div>
        <div class="ta-sec"><b>操作（RTL）</b><pre class="ta-rtl">${esc(p.rtl)}</pre>
          ${p.funcs.length ? `<div class="faint" style="font-size:12.5px">${p.funcs.map(esc).join('<br>')}</div>` : ''}
          ${p.note ? `<div class="faint" style="font-size:12.5px;margin-top:4px">${esc(p.note)}</div>` : ''}</div>
        ${p.examples && p.examples.length ? `<div class="ta-sec"><b>示例</b><ol class="ta-ex">${p.examples.map(e =>
          `<li>执行前 ${esc(e.given)}；指令 <span class="mono">${esc(e.asm)}</span> 位于 <span class="mono">${esc(e.pc)}</span>。<br>执行后：${esc(e.result)}。</li>`).join('')}</ol></div>` : ''}
        ${p.impl && p.impl.length ? `<div class="ta-sec ta-impl"><b>助教备注：实现要点（${p.stage === 'P4' ? '单周期' : '流水线'}，不发给学生）</b>
          <ul>${p.impl.map(([h, t]) => `<li><span class="ta-impl-h">${esc(h)}</span>${esc(t)}</li>`).join('')}</ul></div>` : ''}
        <details class="ta-sec"><summary>判题语义（出题写法）</summary><pre class="ta-rtl">${esc(p.decl)}</pre></details>
        ${p.knobs && p.knobs.length ? `<div class="ta-knobs"><span class="ta-lab">微调</span>${p.knobs.map(k => `
          <label class="ta-knob">${esc(k.label)}<select data-key="${esc(k.key)}">${k.options.map(o =>
            `<option value='${esc(JSON.stringify(o.value))}' ${JSON.stringify(o.value) === JSON.stringify(k.value) ? 'selected' : ''}>${esc(o.label)}</option>`).join('')}</select></label>`).join('')}
          <span class="faint" style="font-size:12px">改了马上重新拼这道题，编码尽量不变</span></div>` : ''}
        <div class="ta-check" id="taCheck${i}"></div>
        <div class="row ta-actions">
          <button class="btn" data-act="check">检查质量</button>
          <button class="btn primary" data-act="open">送去新指令页加入题库</button>
          <button class="btn" data-act="md">下载题面</button>
          <button class="btn" data-act="class">下载 .class</button>
          <button class="btn ghost" data-act="again">换一道</button>
        </div>
      </div>
    </div>`).join('');
  $$('#taList .ta-card').forEach(card => {
    const i = +card.dataset.i;
    card.querySelectorAll('[data-act]').forEach(b => b.onclick = () => taAction(i, b.dataset.act, b));
    card.querySelectorAll('.ta-knobs select').forEach(sel => sel.onchange = () => taTweak(i, sel.dataset.key, JSON.parse(sel.value)));
  });
  if ($('#taSetTitle')) $('#taSetTitle').oninput = e => { TA.setTitle = e.target.value; };
  if ($('#taExport')) $('#taExport').onclick = async () => {
    const btn = $('#taExport');
    btn.disabled = true; const old = btn.textContent; btn.textContent = '正在打包（编译 class、生成测试）…';
    try { await downloadFile('/api/ta/export', {problems: TA.list, title: TA.setTitle}, `${TA.setTitle || '模拟题'}.zip`); }
    catch (e) { toast(e.message, 6000); }
    finally { btn.disabled = false; btn.textContent = old; }
  };
  if ($('#taSaveAll')) $('#taSaveAll').onclick = async () => {
    const btn = $('#taSaveAll');
    btn.disabled = true; const old = btn.textContent; btn.textContent = '正在检查质量并保存…';
    try {
      const r = await api('/api/ta/save', {problems: TA.list, group: 'mock'});
      S.problems = await api('/api/problems');
      toast('已存进模拟题：' + r.saved.map(x => `${x.id} ${x.name}`).join('、') + (r.saved.some(x => x.moved) ? '（有编码冲突的已自动换位）' : ''), 7000);
    } catch (e) { toast(e.message, 7000); }
    finally { btn.disabled = false; btn.textContent = old; }
  };
  if ($('#taCheckAll')) $('#taCheckAll').onclick = async () => {
    const btn = $('#taCheckAll');
    btn.disabled = true;
    for (let i = 0; i < TA.list.length; i++) {
      const b = $(`#taList .ta-card[data-i="${i}"] [data-act=check]`);
      if (b) await taAction(i, 'check', b);
    }
    btn.disabled = false;
  };
}
async function taTweak(i, key, value) {
  const p = TA.list[i];
  const card = $(`#taList .ta-card[data-i="${i}"]`);
  if (card) card.classList.add('ta-busy');
  try {
    const others = TA.list.filter((_, j) => j !== i);
    const r = await api('/api/ta/generate', {stage: p.stage, types: [p.type], level: TA.level, count: 1, points: [],
      seed: p.seed, opts: {...p.opts, [key]: value}, avoid: others.map(x => x.name), avoid_patterns: others.map(x => x.pattern)});
    if (r.problems.length) TA.list[i] = r.problems[0];
    taRenderList();
    const c2 = $(`#taList .ta-card[data-i="${i}"]`);
    if (c2) { c2.classList.add('ta-flash'); setTimeout(() => c2.classList.remove('ta-flash'), 900); }
  } catch (e) { toast(e.message, 6000); if (card) card.classList.remove('ta-busy'); }
}
async function taAction(i, act, btn) {
  const p = TA.list[i];
  if (act === 'again') return taGenerate(i);
  if (act === 'md') {
    const blob = new Blob([p.statement], {type: 'text/markdown;charset=utf-8'});
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `${p.stage}_${p.name}.md`; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    return;
  }
  if (act === 'class') {
    try { await downloadFile('/api/class', {decl: p.decl, name: p.name, kind: 'class'}, `${p.name}.class`); }
    catch (e) { toast(e.message, 6000); }
    return;
  }
  if (act === 'open') {
    G.stage = p.stage; store.set('gStage', p.stage);
    $('#gText').value = p.decl; store.set('gText', p.decl);
    renderStageSeg($('#gStage'), G.stage, s => { G.stage = s; store.set('gStage', s); genPicker.refresh(); }, ['P4', 'P5', 'P6', 'P7']);
    G.editing = null; G.quality = null;
    uiVT(() => { showPage('gen'); genTab('src', 'code'); });
    history.replaceState(null, '', '#/gen');
    $('#gQualityCard').hidden = true;
    bankOpenForm({group: 'mock', id: '', title: p.title, source: '助教出题（CO Card 自动生成）', description: p.description,
                  note: '操作（RTL）：\n' + p.rtl + (p.funcs.length ? '\n' + p.funcs.join('\n') : '') + (p.note ? '\n' + p.note : '')
                    + (p.impl && p.impl.length ? '\n\n助教备注（实现要点）：\n' + p.impl.map(([h, t]) => `· ${h}：${t}`).join('\n') : '')});
    bankGroupChanged();
    toast('已填好新指令页：确认题号后点“保存到题库”，会先自动检查质量。', 5000);
    return;
  }
  if (act === 'check') {
    const el = $('#taCheck' + i);
    btn.disabled = true;
    el.innerHTML = '<div class="row"><span class="spin"></span> 正在检查：生成测试点、跑分支覆盖和变异测试、核对题面 RTL（一般 5–20 秒）…</div>';
    try {
      const r = await api('/api/ta/check', {stage: p.stage, name: p.name, syntax: p.syntax, pattern: p.pattern, decl: p.decl, rtl: p.rtl});
      el.innerHTML = taCheckHtml(r);
    } catch (e) { el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; }
    finally { btn.disabled = false; }
  }
}
function taCheckHtml(r) {
  const good = 'color:var(--ac);background:var(--ac-bg)', warn = 'color:var(--tle);background:var(--tle-bg)';
  const c = r.coverage || {covered: 0, total: 0}, m = r.mutation || {killed: 0, total: 0};
  const rtl = r.rtl || {};
  let h = `<div class="row" style="gap:8px;flex-wrap:wrap;margin-bottom:10px">
    <span class="tag" style="${r.ok ? good : warn}">${r.ok ? '可以直接用' : '有问题，看下面'}</span>
    <span class="tag">${r.points} 个测试点</span>
    <span class="tag" style="${c.covered === c.total ? good : warn}">${c.total ? `分支覆盖 ${c.covered} / ${c.total}` : '没有分支'}</span>
    <span class="tag" style="${m.killed === m.total ? good : warn}">能抓住 ${m.killed} / ${m.total} 种常见写错</span>
    <span class="tag" style="${rtl.ok ? good : warn}">${rtl.ok ? '题面 RTL 与判题一致' : rtl.ok === false ? '题面 RTL 与判题不一致' : 'RTL 未能核对'}</span>
    <span class="tag" style="${(r.mars || []).length ? warn : good}">${(r.mars || []).length ? 'MARS 有提醒' : 'MARS 兼容'}</span></div>`;
  if ((r.problems || []).length) h += `<ul class="mars-warn">${r.problems.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`;
  if (m.survivors && m.survivors.length) h += `<div class="faint" style="font-size:12.5px">还测不出来的写错：${m.survivors.map(esc).join('；')}（多半和原语义等价）</div>`;
  if (r.probe && r.probe.length) h += `<details style="margin-top:8px"><summary>边界探测（${r.probe.length} 组典型输入）</summary>
    <table class="table probe"><thead><tr><th>情况</th><th>指令</th><th>结果</th></tr></thead><tbody>`
    + r.probe.map(p => `<tr><td>${esc(p.case)}</td><td class="mono">${esc(p.asm_line.replace(/PROBE_T/g, 'label'))}</td><td class="mono">${esc(p.result)}</td></tr>`).join('')
    + '</tbody></table></details>';
  return h;
}

/* ---------------- 工具链 */
async function loadStatus() {
  S.status = await api('/api/status');
  const cur = S.status.backends.find(b => b.id === S.status.config.backend) || S.status.backends[0];
  $('#tcName').textContent = ({icarus: 'Icarus', 'ise-icarus': 'ISE 检查 + Icarus'}[cur.id] || cur.name);
  $('#tcDot').classList.toggle('off', !cur.available);
  $('#foot').textContent = 'v' + S.status.version + ' · 只监听本机';
  fillBackendSelect($('#cBackend'));
  fillBackendSelect($('#jBackend'));
  fillBackendSelect($('#gBackend'));
}
function fillBackendSelect(sel, value) {
  if (!sel || !S.status) return;
  const v = value || S.status.config.backend;
  sel.innerHTML = S.status.backends.map(b => `<option value="${b.id}" ${b.available ? '' : 'disabled'}>${esc(b.name)}${b.available ? '' : '（不可用）'}</option>`).join('');
  const ok = S.status.backends.find(b => b.id === v && b.available) || S.status.backends.find(b => b.available);
  if (ok) sel.value = ok.id;
}

/* ---------------- 源码选择器（本机路径 / 上传） */
function sourcePicker(root, getStage) {
  root.innerHTML = `
    <div class="src-mode row"><div class="seg"><button data-m="path">本机路径</button><button data-m="upload">上传文件</button></div><span class="faint" style="font-size:12.5px" data-r="hint"></span></div>
    <div data-r="path"><label class="lb">工程目录 / ZIP / .v 文件路径</label><input class="input" style="width:100%" data-r="pathInput"></div>
    <div data-r="upload" hidden>
      <div class="drop" data-r="drop"><b>把 ZIP、.v/.vh 文件或整个工程文件夹拖到这里</b><br><span>或者 </span>
        <a href="#" data-r="pickFiles">选择文件</a> · <a href="#" data-r="pickDir">选择工程文件夹</a>
        <div class="faint" style="font-size:12px;margin-top:4px">选文件夹时，对话框里只显示文件夹、看不到 .v 文件是正常的：进入工程文件夹后直接点“上传”即可</div></div>
      <input type="file" multiple hidden data-r="files"><input type="file" webkitdirectory multiple hidden data-r="dir">
      <div class="files" data-r="list"></div>
    </div>`;
  const q = r => root.querySelector(`[data-r="${r}"]`);
  let mode = store.get('srcMode', 'path'), picked = [], files = [];
  const stageKey = () => 'path.' + getStage();
  const setMode = m => { mode = m; store.set('srcMode', m); root.querySelectorAll('.seg button').forEach(b => b.classList.toggle('on', b.dataset.m === m)); q('path').hidden = m !== 'path'; q('upload').hidden = m !== 'upload'; };
  root.querySelectorAll('.seg button').forEach(b => b.onclick = () => setMode(b.dataset.m));
  q('pathInput').oninput = () => store.set(stageKey(), q('pathInput').value.trim());
  const accept = () => ['P0', 'P3'].includes(getStage()) ? ['.circ'] : getStage() === 'P2' ? ['.asm', '.s', '.txt'] : ['.v', '.vh', '.zip'];
  const relOf = f => f._rel || f.webkitRelativePath || f.name;
  // 原始选择保存在 picked 里，切换阶段时只重新过滤，不会把已选的文件丢掉
  const setFiles = (list, fresh) => {
    if (fresh) picked = [...list];
    const ok = accept();
    files = picked.filter(f => (ok.some(e => f.name.toLowerCase().endsWith(e)) || (getStage() === 'P2' && !f.name.includes('.'))) && !/(^|\/)(isim|_xmsgs|iseconfig|xst|\.git)\//.test(relOf(f)));
    const skipped = picked.length - files.length;
    q('list').innerHTML = files.length
      ? `已选择 ${files.length} 个文件：` + files.slice(0, 40).map(f => esc(relOf(f))).join('、') + (files.length > 40 ? '…' : '') + (skipped ? `<span class="faint">（另有 ${skipped} 个无关文件已忽略）</span>` : '')
      : picked.length ? `<span class="status-WA">选中的 ${picked.length} 个文件里没有 ${ok.join(' / ')} 文件</span>` : '';
  };
  // 不设置 accept：部分 Windows 环境会把 .v 映射成别的文件类型，导致对话框里时有时无地看不到 .v 文件
  q('pickFiles').onclick = e => { e.preventDefault(); q('files').click(); };
  q('pickDir').onclick = e => { e.preventDefault(); q('dir').click(); };
  const onPick = e => { setFiles(e.target.files, true); e.target.value = ''; };   // 清空，才能重复选择同一个文件
  q('files').onchange = onPick;
  q('dir').onchange = onPick;
  // 拖入文件夹：逐层展开读取里面的文件
  const readEntry = (entry, prefix) => new Promise(res => {
    if (entry.isFile) entry.file(f => { f._rel = prefix + f.name; res([f]); }, () => res([]));
    else if (entry.isDirectory) {
      const reader = entry.createReader(), all = [];
      const next = () => reader.readEntries(async batch => {
        if (!batch.length) { const nested = await Promise.all(all.map(x => readEntry(x, prefix + entry.name + '/'))); res(nested.flat()); }
        else { all.push(...batch); next(); }
      }, () => res([]));
      next();
    } else res([]);
  });
  const drop = q('drop');
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = e => { if (!drop.contains(e.relatedTarget)) drop.classList.remove('over'); };
  drop.ondrop = async e => {
    e.preventDefault(); drop.classList.remove('over');
    const items = [...(e.dataTransfer.items || [])].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
    if (items.length) setFiles((await Promise.all(items.map(x => readEntry(x, '')))).flat(), true);
    else setFiles(e.dataTransfer.files, true);
  };
  drop.onclick = e => { if (e.target === drop) q('pickFiles').click(); };
  setMode(mode);
  return {
    refresh() {
      q('pathInput').value = store.get(stageKey(), '');
      const st = getStage();
      const circ = st === 'P0' || st === 'P3';
      q('hint').textContent = circ ? st + ' 提交一个 Logisim .circ 文件' : st === 'P2' ? 'P2 提交一个 .asm 汇编文件' : st === 'P1' ? '建议只交这道题的 .v 文件；testbench 会被自动忽略' : '工程自带的 testbench 会被自动忽略';
      q('pathInput').placeholder = st === 'P3' ? '例如 D:\\co\\p3\\CPU.circ' : st === 'P0' ? '例如 D:\\co\\p0\\crc.circ' : st === 'P2' ? '例如 D:\\co\\p2\\josef.asm' : st === 'P1' ? '例如 D:\\co\\p1\\ALU.v' : '例如 D:\\co\\' + st.toLowerCase() + '\\my_cpu';
      root.querySelector('[data-r="path"] .lb').textContent = st === 'P2' ? '.asm 文件路径' : circ ? '.circ 文件路径' : st === 'P1' ? '.v 文件 / 目录 / ZIP 路径' : '工程目录 / ZIP / .v 文件路径';
      root.querySelector('[data-r="drop"] b').textContent = st === 'P2' ? '把 .asm 文件拖到这里' : circ ? '把 .circ 文件拖到这里' : '把 ZIP、.v/.vh 文件或整个工程文件夹拖到这里';
      setFiles(picked);
    },
    async payload() {
      if (mode === 'path') {
        const p = q('pathInput').value.trim().replace(/^"|"$/g, '');
        if (!p) throw new Error('请填写源码路径，或切换到“上传文件”');
        return {source_path: p};
      }
      if (!files.length) throw new Error('请先选择要上传的文件');
      const out = [];
      for (const f of files) {
        const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1] || ''); r.onerror = rej; r.readAsDataURL(f); });
        const full = f._rel || f.webkitRelativePath || '';
        const rel = full.includes('/') ? full.split('/').slice(1).join('/') : f.name;
        out.push({name: rel || f.name, data});
      }
      return {files: out};
    },
  };
}

// 文件没拖准落在页面别处时，不要让浏览器直接打开它
window.addEventListener('dragover', e => e.preventDefault());
window.addEventListener('drop', e => e.preventDefault());

/* ---------------- 题库 */
const FIELD_BITS = {rs: 5, rt: 5, rd: 5, shamt: 5, sa: 5, base: 5, imm: 16, imm16: 16, offset: 16, offset16: 16, label: 16, target: 26, target26: 26, instr_index: 26};
function encodingHtml(bits) {
  if (!bits) return '';
  const parts = bits.trim().split(/\s+/).map(t => /^[01x]+$/i.test(t) ? {t, w: t.length, f: false} : {t, w: FIELD_BITS[t.toLowerCase()] || 5, f: true});
  if (parts.reduce((a, p) => a + p.w, 0) !== 32) return `<div class="fmt">${esc(bits)}</div>`;
  let hi = 31;
  return '<div class="enc">' + parts.map(p => { const lo = hi - p.w + 1; const h = `<div class="${p.f ? 'f f-' + p.t.toLowerCase() : ''}" style="flex:${p.w}" title="[${hi}:${lo}]">${esc(p.t)}<small>${hi}${p.w > 1 ? ':' + lo : ''}</small></div>`; hi = lo - 1; return h; }).join('') + '</div>';
}
function groupOf(spec) {
  if (spec.kind === 'hazard') return '0 生成测试';
  if (spec.kind === 'user') return spec.pack ? '5 ' + (spec.bank_group || '往年题') : '6 我的题库';
  if (spec.group) return {practice: PRE_CPU(spec.stage) ? '2 课下练习' : '2 加指令练习', exam: '3 课上真题', past: '3 往年题', base: '1 基础'}[spec.group] || '4 ' + spec.group;
  const seg = (spec.path || '').split('/')[1] || '';
  return '5 ' + (seg.replace(/^\d+_/, '') || '题库');
}
const bestOf = key => store.get('best.' + key, null);
function renderStageSeg(el, value, onPick, stages = STAGES) {
  const split = stages.some(PRE_CPU) && stages.some(s => !PRE_CPU(s));
  el.innerHTML = stages.map((s, i) => `<button data-s="${s}" class="${s === value ? 'on' : ''}${split && i && PRE_CPU(stages[i - 1]) && !PRE_CPU(s) ? ' gap' : ''}" title="${PRE_CPU(s) ? '课前预习阶段' : 'CPU 设计阶段'}">${s}</button>`).join('');
  el.querySelectorAll('button').forEach(b => b.onclick = () => { el.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); onPick(b.dataset.s); });
}
function renderList() {
  renderStageSeg($('#stageSeg'), S.stage, s => {
    S.stage = s; store.set('stage', s);
    const last = store.get('last.' + s); const first = Object.values(S.problems).find(p => p.stage === s);
    selectProblem(last && S.problems[last] ? last : first && first.key);
  });
  const q = $('#search').value.trim().toLowerCase();
  const items = Object.values(S.problems).filter(p => p.stage === S.stage && (!q || [p.key, p.id, p.name, p.description, p.format].join(' ').toLowerCase().includes(q)));
  const groups = {};
  items.forEach(p => (groups[groupOf(p)] = groups[groupOf(p)] || []).push(p));
  $('#plist').innerHTML = Object.keys(groups).sort().map(g => `<div class="grp">${esc(g.replace(/^\d /, ''))}</div>` + groups[g].map(p => {
    const b = bestOf(p.key); const st = b ? (b.passed === b.total ? 'ac' : 'part') : '';
    return `<div class="pitem ${p.key === S.key ? 'on' : ''}" data-k="${p.key}"><span class="id">${esc(p.id)}</span><span class="nm">${esc(p.name)}</span><span class="st ${st}" title="${b ? `最好成绩 ${b.passed}/${b.total}` : ''}"></span></div>`;
  }).join('')).join('') || '<div class="empty">没有匹配的题目</div>';
  $$('#plist .pitem').forEach(el => el.onclick = () => { if (el.dataset.k !== S.key) { selectProblem(el.dataset.k); } });
}
$('#search').oninput = renderList;
let judgePicker;
function selectProblem(key) {
  if (!key || !S.problems[key]) return;
  S.key = key; const p = S.problems[key];
  S.stage = p.stage; store.set('stage', p.stage); store.set('last.' + p.stage, key);
  if ($('#page-judge').classList.contains('on')) history.replaceState(null, '', '#/judge/' + key);
  renderList();
  const cases = p.cases || [];
  $('#stmt').innerHTML = `
    <div class="eyebrow">${esc(p.key)}</div>
    <h2>${esc(p.name)}${p.kind ? `<span class="tag accent">${esc(KIND_NAME[p.pack ? 'custom' : p.kind] || p.kind)}</span>` : ''}${p.latency ? `<span class="tag">延迟 ${esc(p.latency)} 周期</span>` : ''}</h2>
    ${p.format ? `<div class="fmt">${esc(p.format)}</div>` : ''}
    ${encodingHtml(p.encoding_bits)}
    ${p.encoding_note ? `<div class="muted" style="margin-bottom:8px">${esc(p.encoding_note)}</div>` : ''}
    <div class="desc">${esc(p.description || '')}</div>
    ${p.io ? `<div class="label-sm">输入输出</div><pre class="code" style="white-space:pre-wrap">${esc(p.io)}</pre>` : ''}
    ${p.sample_in !== undefined ? `<div class="sample2"><div><div class="label-sm">样例输入</div><pre class="code">${esc(p.sample_in)}</pre></div><div><div class="label-sm">样例输出</div><pre class="code">${esc(p.sample_out)}</pre></div></div>` : ''}
    ${p.rtl ? `<details open><summary>参考语义</summary><pre class="code" style="margin-top:8px">${esc(p.rtl)}</pre></details>` : ''}
    ${p.other ? `<details><summary>补充说明</summary><div class="desc" style="margin-top:6px">${esc(p.other)}</div></details>` : ''}
    <div class="row" style="margin-top:12px"><span class="tag">${cases.length} 个测试点</span>${p.steps ? `<span class="tag">步数上限 ${p.steps.toLocaleString()}</span>` : ''}${p.compare === 'tokens' ? '<span class="tag" title="输入输出格式是推断的，只比较空白分隔的内容">宽松比较</span>' : ''}${p.source ? `<span class="tag">${esc(p.source)}</span>` : ''}${p.original ? '<span class="tag">有原平台编码</span>' : ''}
      ${p.kind === 'user' && !p.broken ? '<span class="grow"></span><button class="btn sm" id="pEdit">编辑题目</button><button class="btn sm ghost" id="pDel">删除</button>' : ''}</div>`;
  if ($('#pEdit')) { $('#pEdit').onclick = () => bankEdit(key); $('#pDel').onclick = () => bankDelete(key); }
  $('#submitBox').innerHTML = `<div id="jSource"></div>
    ${p.stage === 'P0' ? '<div class="faint">P0 使用随包的 Logisim 2.7.1 驱动顶层引脚（需要 Java），逐步和参考模型比较</div>' : p.stage === 'P1' ? '<div class="faint">P1 按端口自动生成 testbench，用随包 Icarus 仿真，逐周期和参考模型比较</div>' : p.stage === 'P2' ? '<div class="faint">P2 使用随包的 MARS 4.5 运行（需要 Java），和参考答案逐行比较输出</div>' : p.stage !== 'P3' ? `<div><label class="lb">工具链</label><select class="input" id="jBackend" style="width:100%"></select></div>` : '<div class="faint">P3 使用随包的 Logisim 引擎（需要 Java）</div>'}
    ${p.original ? `<div><label class="lb">编码</label><select class="input" id="jEnc" style="width:100%"><option value="practice">练习编码</option><option value="original">原平台存档编码</option></select></div>` : ''}
    ${(p.kind === 'hazard' || p.kind === 'user') ? `<div><label class="lb">随机种子（换一个数字就是一套新测试）</label><input class="input" id="jSeed" type="number" value="${store.get('seed', 2026)}" style="width:100%"></div>` : ''}
    <button class="btn primary" id="jSubmit">提交评测 <span class="kbd">Ctrl+Enter</span></button>`;
  if ((p.kind === 'user' && !p.broken) || p.has_class) {
    $('#submitBox').insertAdjacentHTML('beforeend', '<div class="class-box" id="classBox"></div>');
    classCard($('#classBox'), {problem: key});
  }
  judgePicker = sourcePicker($('#jSource'), () => S.problems[S.key].stage);
  judgePicker.refresh();
  fillBackendSelect($('#jBackend'));
  $('#jSubmit').onclick = submitJudge;
  // 结果区跟着题目走：有上次的评测就显示它（还在评测的会接着刷新），没有就清空
  clearInterval(S.poll); S.pollOwner = null;
  const last = store.get('lastJob.' + key, null);
  if (last) watchJob(last, $('#result'), p, {quiet: true});
  else $('#result').innerHTML = '<div class="empty">提交后在这里查看逐点结果</div>';
}
async function submitJudge() {
  const p = S.problems[S.key]; const btn = $('#jSubmit');
  if (!p || btn.disabled) return;
  try {
    btn.disabled = true;
    const body = {problem: p.key, ...(await judgePicker.payload())};
    if ($('#jBackend')) body.backend = $('#jBackend').value;
    if ($('#jEnc')) body.encoding = $('#jEnc').value;
    if ($('#jSeed')) { body.seed = +$('#jSeed').value || 2026; store.set('seed', body.seed); }
    const {id} = await api('/api/jobs', body);
    history.replaceState(null, '', '#/judge/' + p.key);
    watchJob(id, $('#result'), p);
  } catch (e) { toast(e.message, 5000); } finally { btn.disabled = false; }
}
document.addEventListener('keydown', e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && $('#page-judge').classList.contains('on')) submitJudge(); });

/* ---------------- 结果 */
function watchJob(id, el, spec, opts = {}) {
  clearInterval(S.poll); S.sel = null;
  // 每道题记住自己最近一次评测，切走再切回来还能看到
  if (spec && spec.key && S.problems[spec.key] && el.id === 'result') store.set('lastJob.' + spec.key, id);
  el.innerHTML = `<div class="row"><span class="spin"></span> ${opts.quiet ? '正在载入这道题上次的评测结果…' : '已提交，等待评测…'}</div>`;
  if (!opts.quiet) el.scrollIntoView({behavior: 'smooth', block: 'nearest'});
  const myPoll = {};
  const tick = async () => {
    let job;
    try { job = await api('/api/jobs/' + id); } catch (e) {
      clearInterval(S.poll);
      if (opts.quiet) { store.set('lastJob.' + spec.key, null); el.innerHTML = '<div class="empty">提交后在这里查看逐点结果（上次的评测记录已经不在了）</div>'; }
      else el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`;
      return;
    }
    if (S.pollOwner !== myPoll) return;          // 已经切到别的题，丢弃迟到的结果
    if (opts.quiet) job.quiet = true;   // 载入旧结果时不播音效、不弹字
    renderJob(el, job, spec);
    if (typeof cardJudgeTick === 'function') cardJudgeTick(job, el);
    if (job.state === 'done' || job.state === 'error' || job.restored) {
      clearInterval(S.poll);
      if (job.state === 'done' && job.summary && job.kind !== 'custom' && !job.restored && !opts.quiet) {
        const prev = bestOf(job.problem);
        if (!prev || job.summary.passed > prev.passed) store.set('best.' + job.problem, {passed: job.summary.passed, total: job.summary.total});
        renderList();
      }
    }
  };
  S.pollOwner = myPoll;
  tick(); S.poll = setInterval(tick, 700);
}
function renderJob(el, job, spec) {
  const sum = job.summary || {};
  const results = (job.results && job.results.length ? job.results : sum.results) || [];
  const final = sum.results && sum.results.length ? sum.results : results;
  const byId = Object.fromEntries(final.map(r => [r.id, r]));
  const ids = job.kind === 'problem' && spec && spec.cases && spec.cases.length ? spec.cases.map(c => c.id) : final.map(r => r.id);
  const total = sum.total || ids.length;
  const counts = {}; final.forEach(r => counts[r.status] = (counts[r.status] || 0) + 1);
  const passed = counts.AC || 0;
  const running = job.state === 'queued' || job.state === 'running';
  const bar = ['AC', 'WA', 'TLE', 'RE', 'CE'].map(k => counts[k] ? `<i style="width:${100 * counts[k] / Math.max(total, 1)}%;background:var(--${k.toLowerCase()})"></i>` : '').join('');
  const backend = sum.backend || job.backend;
  let html = `<div class="summary">
    <div class="score ${passed === total && total ? 'status-AC' : ''}">${passed}<small> / ${total || '?'}</small></div>
    <div class="grow"><div class="row" style="margin-bottom:6px;gap:8px">
      ${running ? '<span class="spin"></span>' : ''}<b>${esc(job.state === 'error' ? '评测出错' : job.message || '')}</b>
      <span class="tag">${esc(job.problem || '')}</span>${backend ? `<span class="tag">${esc(BACKEND_SHORT[backend] || backend)}</span>` : ''}
      ${sum.seconds ? `<span class="faint">${sum.seconds} 秒</span>` : ''}${job.restored ? '<span class="faint">（历史记录，只保留了摘要）</span>' : ''}</div>
      <div class="bar">${bar}</div></div></div>`;
  if (job.state === 'error') html += `<div class="err-box" style="margin-top:12px">${esc(job.message)}</div>`;
  if (sum.compile && sum.compile.ignored && sum.compile.ignored.length) html += `<div class="faint" style="font-size:12.5px;margin-top:8px">未参与编译：${esc(sum.compile.ignored.join('、'))}</div>`;
  if (sum.compile && sum.compile.ok === false) html += compileErrorsHtml(sum.compile);
  html += '<div class="points' + (running ? ' running' : '') + '" style="--ph:-' + (Date.now() % 1400) + 'ms">' + ids.map(id => {
    const r = byId[id]; const st = r ? r.status : 'pending';
    // 卡牌模式下多显示几项（简洁模式用 CSS 隐藏）：出错指令、简短说明、底部标签
    const where = r && r.where && r.where[0] ? (r.where[0].asm || '').trim().split(/\s+/)[0] : '';
    const art = !r ? '?' : st === 'AC' ? '✓' : (where || st);
    const label = {AC: '通过', WA: '答案错误', TLE: '超时', RE: '运行错误', CE: '编译错误', pending: '等待中'}[st] || st;
    const msg = r ? (st === 'AC' ? (r.title || '') : (r.message || '')) : '评测中…';
    const i = ids.indexOf(id);
    return `<div class="pt ${st} ${S.sel === id ? 'sel' : ''}" data-id="${esc(id)}" style="--rot:${((i * 7) % 5 - 2) * 0.9}deg" title="${esc(r ? (r.title || '') + '：' + (r.message || '') : '等待')}"><div class="pt-in"><span class="pt-id">${esc(id)}</span><small class="pt-st">${r ? st : '…'}</small><span class="pt-art">${esc(art.length > 7 ? art.slice(0, 7) : art)}</span><span class="pt-msg">${esc(msg.length > 16 ? msg.slice(0, 16) + '…' : msg)}</span><span class="pt-rar">${esc(label)}</span></div></div>`;
  }).join('') + '</div><div id="ptDetail"></div>';
  if (sum.lint) html += lintSummaryHtml(sum.lint);
  if (sum.generated) html += generatedHtml(sum.generated, false);
  if (job.kind === 'custom' && sum.custom && !sum.generated) html += customInfoHtml(sum.custom);
  const prevSt = {}; el.querySelectorAll('.pt').forEach(x => prevSt[x.dataset.id] = x.classList.contains('pending'));
  el.innerHTML = html;
  el.querySelectorAll('.pt').forEach(x => { if (prevSt[x.dataset.id] && !x.classList.contains('pending')) x.classList.add('pop'); });
  const first = final.find(r => r.status !== 'AC');
  if (!S.sel && first && !running) S.sel = first.id;
  const show = id => {
    S.sel = id; $$('.pt', el).forEach(x => x.classList.toggle('sel', x.dataset.id === id));
    const r = byId[id]; $('#ptDetail', el).innerHTML = r ? pointDetailHtml(r, job) : ''; if (r) bindDetail(el, r, job);
  };
  $$('.pt', el).forEach(x => x.onclick = () => show(x.dataset.id));
  if (S.sel && byId[S.sel]) show(S.sel);
  $$('[data-toggle]', el).forEach(b => b.onclick = () => { const t = $('#' + b.dataset.toggle, el); t.hidden = !t.hidden; b.textContent = t.hidden ? '展开' : '收起'; });
}
function pointDetailHtml(r, job) {
  let h = `<div class="detail"><h4><span class="status-${r.status}">${r.status} · ${STATUS_NAME[r.status] || ''}</span>　测试点 ${esc(r.id)}　<span class="muted" style="font-weight:500">${esc(r.title || '')}</span></h4>`;
  const unit = job.stage === 'P2' ? '步' : '周期';
  h += `<div>${esc(r.message || '')}${r.cycles ? `<span class="faint">　用时 ${r.cycles.toLocaleString()} ${unit}${r.budget ? ' / 上限 ' + r.budget.toLocaleString() : ''}</span>` : ''}</div>`;
  if (r.expected !== undefined) h += `<div class="diff"><span class="k">期望</span><span class="exp">${esc(r.expected)}</span><span class="k">实际</span><span class="act">${esc(r.actual)}</span>${r.index ? `<span class="k">位置</span><span>${PRE_CPU(job.stage) ? esc(r.message) : (r.stream === '*' ? '内存写入' : r.stream === '$' ? '寄存器写入' : '写入') + '第 ' + r.index + ' 条'}</span>` : ''}</div>`;
  if (r.where && r.where.length) h += '<div class="muted" style="font-size:13px">' + r.where.map(w => `${w.role}：<span class="mono">@${esc(w.pc)}</span>　${esc(w.asm || '（不在程序清单中）')}`).join('<br>') + '</div>';
  if (r.hints && r.hints.length) h += '<ul class="hints">' + r.hints.map(x => `<li>${esc(x)}</li>`).join('') + '</ul>';
  if (r.window && r.window.length) h += '<div class="lb" style="margin-top:10px">出错位置附近的程序</div><div class="window">' + r.window.map(w => `<div class="${w.focus ? 'focus' : ''}"><span>${esc(w.pc)}</span><span>${esc(w.asm)}</span></div>`).join('') + '</div>';
  if (r.detail) h += `<details style="margin-top:10px" ${r.status === 'CE' ? '' : ''}><summary class="muted">${job.stage === 'P2' && r.status !== 'CE' && r.status !== 'RE' ? '你的程序的输出' : PRE_CPU(job.stage) && r.status === 'WA' ? '出错位置的输入' : '原始输出'}</summary><pre class="code" style="margin-top:8px">${esc(r.detail)}</pre></details>`;
  if (job.stage !== 'P3' && !PRE_CPU(job.stage) && r.status !== 'CE' && job.state === 'done') h += `<div class="row" style="margin-top:12px"><button class="btn sm primary" data-wave="1">查看波形 / 流水线时间线</button>${r.status !== 'AC' ? '<button class="btn sm" data-shrink="1">缩到最小</button>' : ''}<span class="faint" style="font-size:12px">都会用你当前的源码重新仿真</span></div><div data-r="shrink"></div><div data-r="wave" class="wave-box"></div>`;
  if (job.kind === 'problem' && PRE_CPU(job.stage))
    h += `<div class="row" style="margin-top:12px"><button class="btn sm" data-view="input">查看输入</button><button class="btn sm" data-view="expected">查看期望输出</button></div><div data-r="view" style="margin-top:10px"></div>`;
  else if (job.kind === 'problem' && job.stage !== 'P3' && !(S.problems[job.problem] || {}).generated)
    h += `<div class="row" style="margin-top:12px"><button class="btn sm" data-view="asm">查看测试程序</button><button class="btn sm" data-view="expected">查看期望输出</button><button class="btn sm" data-view="code">下载 code.txt</button></div><div data-r="view" style="margin-top:10px"></div>`;
  return h + '</div>';
}
function bindDetail(el, r, job) {
  $$('[data-wave]', el).forEach(b => b.onclick = () => { b.disabled = true; loadWave($('[data-r="wave"]', el), job, r); });
  $$('[data-shrink]', el).forEach(b => b.onclick = () => { b.disabled = true; startShrink($('[data-r="shrink"]', el), job, r); });
  $$('[data-view]', el).forEach(b => b.onclick = async () => {
    const url = `/api/code?problem=${encodeURIComponent(job.problem)}&case=${encodeURIComponent(r.id)}&kind=${b.dataset.view}&encoding=${job.encoding || 'practice'}`;
    if (b.dataset.view === 'code') { const a = document.createElement('a'); a.href = url; a.download = `${job.problem}_${r.id}_code.txt`; a.click(); return; }
    try { const t = await api(url); $('[data-r="view"]', el).innerHTML = `<pre class="code">${esc(t)}</pre>`; } catch (e) { toast(e.message); }
  });
}
function compileErrorsHtml(comp) {
  let h = '<div style="margin-top:14px"><div class="lb">编译失败</div>';
  (comp.errors || []).slice(0, 8).forEach(e => {
    h += `<div class="cerr"><div class="t">${esc(e.tool)}　${esc(e.file || '')}${e.line ? ' 第 ' + e.line + ' 行' : ''}：${esc(e.message)}</div>
      ${e.hint ? `<div style="padding:6px 12px" class="muted">💡 ${esc(e.hint)}</div>` : ''}
      ${e.snippet ? '<div class="s">' + e.snippet.map(([n, t]) => `<div class="${n === e.line ? 'hit' : ''}">${String(n).padStart(4)}  ${esc(t)}</div>`).join('') + '</div>' : ''}</div>`;
  });
  if (comp.diagnostics) h += `<details ${comp.errors && comp.errors.length ? '' : 'open'}><summary class="muted">完整输出</summary><pre class="code" style="margin-top:8px">${esc(comp.diagnostics)}</pre></details>`;
  return h + '</div>';
}
function lintItemsHtml(items) {
  return '<div class="lint-list">' + items.map(i => `<div class="lint-item"><span class="lv ${i.level}">${{error: 'ISE 报错', warning: '警告', info: '提示'}[i.level]}</span><div>
    <div class="loc">${esc(i.file || '')}${i.line ? ':' + i.line : ''}<span class="src-badge">${esc({static: '静态规则', ise: 'ISE', icarus: 'Icarus'}[i.source] || i.source)}${i.code ? ' · ' + esc(i.code) : ''}</span></div>
    <div class="msg">${esc(i.message)}</div>${i.hint ? `<div class="fix">${esc(i.hint)}</div>` : ''}</div></div>`).join('') + '</div>';
}
function lintSummaryHtml(lint) {
  const c = lint.counts || {};
  if (!lint.items || !lint.items.length) return `<div class="row" style="margin-top:16px"><span class="tag" style="color:var(--ac)">✓ ISE 兼容检查没有发现问题${lint.ise_checked ? '（含 ISE 编译）' : ''}</span></div>`;
  return `<div style="margin-top:16px;border-top:1px solid var(--line);padding-top:14px"><div class="row"><b>ISE 兼容检查</b>
    <div class="counts">${c.error ? `<span class="cnt error">${c.error} 处 ISE 会报错</span>` : ''}${c.warning ? `<span class="cnt warning">${c.warning} 个警告</span>` : ''}${c.info ? `<span class="cnt info">${c.info} 个提示</span>` : ''}</div>
    <button class="btn sm ghost" data-toggle="lintAll">展开</button></div>
    <div id="lintAll" hidden style="margin-top:10px">${lintItemsHtml(lint.items)}</div></div>`;
}
function customInfoHtml(infos) {
  return '<div style="margin-top:16px;border-top:1px solid var(--line);padding-top:14px"><b>参考模型</b><div class="muted" style="font-size:13px;margin-top:4px">' + infos.map(i => `${esc(i.name)}：执行 ${i.steps} 条指令，寄存器写 ${i.writes} 次，内存写 ${i.stores} 次${i.exceptions && i.exceptions.length ? `，异常 ${i.exceptions.length} 次` : ''}${i.custom_hits && Object.keys(i.custom_hits).length ? '，新指令执行 ' + Object.entries(i.custom_hits).map(([k, v]) => k + '×' + v).join('、') : ''}`).join('<br>') + '</div></div>';
}

function generatedHtml(rep, full) {
  const p = rep.profile || {};
  let h = `<div style="margin-top:16px;border-top:1px solid var(--line);padding-top:14px">
    <div class="row"><b>自动生成的测试</b><span class="tag">${esc(p.syntax || p.name || '')}</span></div>
    <div class="diff" style="grid-template-columns:110px 1fr">
      <span class="k">读取</span><span>${esc(p.reads)}</span>
      <span class="k">可能写回</span><span>${esc(p.writes)}${p.declared ? `（声明 writes="${esc(p.declared)}"）` : '（由采样推断）'}</span>
      <span class="k">类型</span><span>${esc(p.kinds)}</span>
      <span class="k">采样</span><span>${p.samples} 组成功${p.failures ? `，${p.failures} 组因越界/未对齐等被跳过` : ''}</span></div>`;
  if (rep.examples && rep.examples.length) h += `<div class="lb" style="margin-top:10px">参考模型算出的样例${full ? '（请和题目给的例子核对，语义写错时期望也会跟着错）' : ''}</div><pre class="code" style="white-space:pre">${esc(rep.examples.join('\n'))}</pre>`;
  if (full && rep.points) h += '<div class="lb" style="margin-top:10px">24 个测试点</div><div class="muted" style="font-size:13px;columns:2">' + rep.points.map(x => `${esc(x.name)}（${x.snippets} 段）`).join('<br>') + '</div>';
  return h + '</div>';
}

/* ---------------- 自定义测试 */
const C = {stage: store.get('cStage', 'P6'), progs: store.get('cProgs', null), cur: 0, tpl: null};
let customPicker;
function saveProgs() { store.set('cProgs', C.progs); }
function renderProgTabs() {
  $('#progTabs').innerHTML = C.progs.map((p, i) => `<button class="${i === C.cur ? 'on' : ''}" data-i="${i}">${esc(p.name || '程序' + (i + 1))}</button>`).join('');
  $$('#progTabs button').forEach(b => b.onclick = () => { syncProg(); C.cur = +b.dataset.i; loadProg(); });
}
function syncProg() { const p = C.progs[C.cur]; if (!p) return; p.name = $('#progName').value; p.text = $('#progText').value; saveProgs(); }
function loadProg() {
  const p = C.progs[C.cur];
  $('#progName').value = p.name || ''; $('#progText').value = p.text || '';
  $$('#progKind button').forEach(b => b.classList.toggle('on', b.dataset.k === p.kind));
  $('#progText').placeholder = p.kind === 'code' ? '每行一个十六进制机器码（如 MARS 导出的 code.txt），从 0x3000 开始；结束标记会追加在最后一条非零指令之后' : '';
  renderProgTabs();
}
async function initCustom() {
  C.tpl = await api('/api/custom/template');
  if (!C.progs || !C.progs.length) C.progs = [{name: '样例', kind: 'asm', text: C.tpl.asm}];
  customPicker = sourcePicker($('#cSource'), () => G.stage); customPicker.refresh();
  $('#progName').oninput = () => { syncProg(); renderProgTabs(); };
  $('#progText').oninput = syncProg;
  const tab = e => { if (e.key === 'Tab') { e.preventDefault(); const t = e.target, s = t.selectionStart; t.setRangeText('    ', s, t.selectionEnd, 'end'); t.dispatchEvent(new Event('input')); } };
  $('#progText').onkeydown = tab;
  $$('#progKind button').forEach(b => b.onclick = () => { C.progs[C.cur].kind = b.dataset.k; saveProgs(); loadProg(); });
  $('#progAdd').onclick = () => { syncProg(); C.progs.push({name: '程序' + (C.progs.length + 1), kind: 'asm', text: '.text\n    \n'}); C.cur = C.progs.length - 1; loadProg(); saveProgs(); };
  $('#progDel').onclick = () => { if (C.progs.length <= 1) return toast('至少保留一个程序'); C.progs.splice(C.cur, 1); C.cur = Math.max(0, C.cur - 1); loadProg(); saveProgs(); };
  $('#progLoad').onclick = () => $('#progFile').click();
  $('#progFile').onchange = async e => {
    syncProg();
    for (const f of e.target.files) {
      const text = await f.text();
      const isCode = text.trim().split(/\r?\n/).filter(Boolean).every(l => /^\s*(0x)?[0-9a-f]{1,8}\s*$/i.test(l));
      C.progs.push({name: f.name.replace(/\.\w+$/, ''), kind: isCode ? 'code' : 'asm', text});
    }
    C.cur = C.progs.length - 1; loadProg(); saveProgs(); e.target.value = '';
  };
  $('#previewBtn').onclick = previewCustom; $('#customRun').onclick = runCustom;

  loadProg();
}
function customBody() {
  syncProg();
  // 新指令的语义就用第 1 步写的那份；程序里没用到新指令也没关系
  return {stage: G.stage, customs: $('#gText').value, programs: C.progs.map(p => p.kind === 'code' ? {name: p.name, code: p.text} : {name: p.name, asm: p.text})};
}
async function previewCustom() {
  const el = $('#cResult');
  try {
    el.innerHTML = '<div class="row"><span class="spin"></span> 汇编并运行参考模型…</div>';
    const r = await api('/api/custom/preview', customBody());
    el.innerHTML = r.programs.map(p => `<div style="margin-bottom:18px"><div class="row"><b>${esc(p.name)}</b><span class="tag">${p.steps} 条指令</span><span class="tag">期望 ${p.expected.length} 条写入</span>${p.exceptions.length ? `<span class="tag">异常 ${p.exceptions.length} 次</span>` : ''}<span class="tag">结束标记 @${esc(p.finish_pc)}</span></div>
      <div class="two" style="margin-top:10px"><div><div class="lb">汇编结果</div><div class="window" style="max-height:440px;overflow:auto">${p.listing.map(l => `<div><span>${esc(l.pc)}</span><span>${esc(l.asm)}</span></div>`).join('')}</div></div>
      <div><div class="lb">期望输出（参考模型）</div><pre class="code" style="max-height:440px">${esc(p.expected.join('\n'))}</pre>
      ${p.exceptions.length ? `<div class="lb" style="margin-top:10px">异常</div><pre class="code">${esc(p.exceptions.map(x => `@${x.victim_pc}  ExcCode=${x.code}  BD=${x.bd}  EPC=${x.epc}`).join('\n'))}</pre>` : ''}</div></div></div>`).join('');
  } catch (e) { el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; }
}
async function runCustom() {
  const btn = $('#customRun');
  try {
    btn.disabled = true;
    const body = {...customBody(), backend: $('#cBackend').value, ...(await customPicker.payload())};
    const {id} = await api('/api/custom', body); watchJob(id, $('#cResult'), null);
  }  catch (e) { $('#cResult').innerHTML = `<div class="err-box">${esc(e.message)}</div>`; }
  finally { btn.disabled = false; }
}



/* ---------------- 波形 */
function pcColor(pc) { const h = (pc * 2654435761 >>> 0) % 360; return `hsl(${h} 70% 92%)`; }
async function loadWave(box, job, r, opt = {}) {
  const st = box._wave || (box._wave = {signals: null, stages: {}, count: 40});
  Object.assign(st, opt);
  const pcs = (r.where || []).map(w => w.pc);
  box.innerHTML = '<div class="row"><span class="spin"></span> 正在重新仿真这个测试点并记录波形…</div>';
  let w;
  try {
    w = await api('/api/wave', {job: job.id, case: r.id, shrink: st.shrink || null, endless: st.endless || null, bug: st.bug, round: st.round, pc: st.start == null ? (pcs[0] || null) : null, start: st.start, count: st.count, signals: st.signals, stages: st.stages});
  } catch (e) {
    const old = /地址不存在/.test(e.message);
    box.innerHTML = `<div class="err-box">${old ? '评测机后台还是旧版本，没有波形功能。请关掉 CO Card 窗口，重新双击“启动CO-Card.cmd”，再提交一次后查看。' : esc(e.message)}</div>`;
    return;
  }
  st.data = w; st.start = w.start; st.focus = w.focus ?? st.focus; st.signals = w.selected;
  renderWave(box, job, r);
}
function renderWave(box, job, r) {
  const st = box._wave, w = st.data;
  const n = w.end - w.start;
  const stages = ['F', 'D', 'E', 'M', 'W'].filter(s => w.pipe[s]);
  const focusRow = st.focus != null ? st.focus - w.start : -1;
  let h = `<div class="wave-bar row"><b>流水线时间线</b><span class="faint">周期 ${w.cycles[0] ?? '-'}–${w.cycles[n - 1] ?? '-'}（共 ${w.total} 个时钟沿）</span><span class="grow"></span>
    <button class="btn sm" data-w="prev">◀ 前 20 周期</button><button class="btn sm" data-w="next">后 20 周期 ▶</button>
    ${st.focus != null ? '<button class="btn sm" data-w="focus">跳到出错的指令</button>' : ''}</div>`;
  if (w.ran_off != null && w.ran_off === st.focus) h += '<div class="hint-box" style="margin-bottom:8px">红框所在周期，F 级第一次取到了程序之外的地址，也就是程序从这里开始“跑飞”。往上看是哪条跳转或返回把 PC 带偏了。</div>';
  if (!stages.length) h += '<div class="hint-box">没有自动识别出各级 PC 信号。可以在下面的“信号”里自己挑选要看的信号。</div>';
  else {
    h += `<div class="pipe-wrap"><table class="pipe"><tr><th>周期</th>${stages.map(s => `<th>${s}<small>${esc((w.stages[s] || '').replace(/^dut\./, ''))}</small></th>`).join('')}</tr>`;
    for (let i = 0; i < n; i++) {
      h += `<tr class="${i === focusRow ? 'focus' : ''}"><td class="cyc">${w.cycles[i] || '复位'}</td>`;
      for (const s of stages) {
        const pc = w.pipe[s][i];
        const valid = w.valid_values[s] ? w.valid_values[s][i] : '1';
        const prev = i > 0 ? w.pipe[s][i - 1] : null;
        if (pc == null) { h += '<td class="x">X</td>'; continue; }
        const hex = pc.toString(16).padStart(8, '0');
        if (valid === '0') { h += `<td class="bubble">气泡</td>`; continue; }
        const stall = (s === 'F' || s === 'D') && prev === pc && i > 0;
        const asm = w.asm[hex] || '';
        h += `<td style="background:${pcColor(pc)}" title="@${hex} ${esc(asm)}"><span class="mono">${hex.slice(4)}</span> ${esc(asm.split('#')[0].slice(0, 26))}${stall ? '<span class="stall">阻塞</span>' : ''}</td>`;
      }
      h += '</tr>';
    }
    h += '</table></div><div class="faint" style="font-size:12px;margin-top:4px">同一条指令同一颜色，沿对角线向右下移动；“阻塞”表示该级本周期和上周期是同一条指令；红框是出错指令到达写回的周期。</div>';
  }
  // 信号表
  h += `<div class="wave-bar row" style="margin-top:14px"><b>信号</b><span class="faint">时钟上升沿前一刻的值（十六进制）</span><span class="grow"></span><button class="btn sm" data-w="pick">选择信号（${w.signals.length} 个可选）</button></div>
    <div class="sig-pick" hidden><input class="input" data-w="q" placeholder="搜索信号名，例如 Fwd、stall、alu" style="width:100%"><div class="sig-list"></div>
      <div class="row" style="margin-top:8px"><button class="btn sm primary" data-w="apply">显示选中的信号</button><button class="btn sm" data-w="clear">清空</button></div></div>
    <div class="wave-wrap"><table class="wave"><tr><th class="nm">信号</th>${w.cycles.slice(0, n).map((c, i) => `<th class="${i === focusRow ? 'focus' : ''}">${c || '-'}</th>`).join('')}</tr>`;
  for (const path of w.selected) {
    const vals = w.values[path]; if (!vals) continue;
    const width = (w.signals.find(x => x.path === path) || {}).width || 1;
    h += `<tr><th class="nm" title="${esc(path)}">${esc(path.replace(/^dut\./, ''))}</th>`;
    vals.forEach((v, i) => {
      const changed = i > 0 && v !== vals[i - 1];
      const cls = width === 1 ? (v === '1' ? 'b1' : v === '0' ? 'b0' : 'bx') : (v === 'x' || v === 'z' ? 'bx' : '');
      h += `<td class="${cls} ${changed ? 'chg' : ''} ${i === focusRow ? 'focus' : ''}">${width === 1 ? '' : esc(v)}</td>`;
    });
    h += '</tr>';
  }
  h += '</table></div>';
  box.innerHTML = h;
  const q = s => box.querySelector(`[data-w="${s}"]`);
  q('prev').onclick = () => loadWave(box, job, r, {start: Math.max(0, w.start - 20)});
  q('next').onclick = () => loadWave(box, job, r, {start: Math.min(w.total - 1, w.start + 20)});
  if (q('focus')) q('focus').onclick = () => loadWave(box, job, r, {start: Math.max(0, st.focus - 12)});
  const pick = box.querySelector('.sig-pick'), list = box.querySelector('.sig-list');
  const chosen = new Set(w.selected);
  const fill = () => {
    const kw = q('q').value.trim().toLowerCase();
    const items = w.signals.filter(s => !kw || s.path.toLowerCase().includes(kw)).slice(0, 300);
    list.innerHTML = items.map(s => `<label><input type="checkbox" value="${esc(s.path)}" ${chosen.has(s.path) ? 'checked' : ''}> ${esc(s.path.replace(/^dut\./, ''))} <span class="faint">[${s.width}]</span></label>`).join('') || '<div class="faint">没有匹配的信号</div>';
    list.querySelectorAll('input').forEach(c => c.onchange = () => c.checked ? chosen.add(c.value) : chosen.delete(c.value));
  };
  q('pick').onclick = () => { pick.hidden = !pick.hidden; if (!pick.hidden) fill(); };
  q('q').oninput = fill;
  q('clear').onclick = () => { chosen.clear(); fill(); };
  q('apply').onclick = () => loadWave(box, job, r, {signals: [...chosen]});
}



/* ---------------- 无尽模式 */
const E = {stage: store.get('e.stage', 'P6'), mode: store.get('e.mode', 'endurance'), level: store.get('e.level', 'normal'),
           pools: store.get('e.pools', ['random', 'hazard']), instr: store.get('e.instr', []), id: store.get('e.id', null), timer: null, src: null, last: null};
const POOL_DEF = [['random', '🎲 随机指令流', '随机拼接的指令段：转发、阻塞、跳转、乘除、访存混在一起'],
                  ['hazard', '🧩 冒险矩阵抽样', '从“生产者 × 消费者 × 距离”矩阵里随机抽若干组'],
                  ['instr', '✨ 新指令', '下面勾选的新指令题，每关换一个模板程序']];
const LEVEL_HINT = {easy: '低赌注：小盲注 / 大盲注 / Boss = 简单 / 简单 / 普通。简单约 40 条指令一关、寄存器多相关稀疏。',
                    normal: '标准赌注：小盲注 / 大盲注 / Boss = 简单 / 普通 / 困难。普通约 100 条、8 个寄存器；困难约 220 条、只用 5 个寄存器；P7 普通以上会故意触发异常。',
                    hard: '高赌注：小盲注 / 大盲注 / Boss = 普通 / 困难 / 困难。适合考前最后确认。'};
function initEndless() {
  E.src = sourcePicker($('#eSource'), () => E.stage);
  const paint = () => {
    renderStageSeg($('#eStage'), E.stage, s => { E.stage = s; store.set('e.stage', s); paint(); }, ['P4', 'P5', 'P6', 'P7']);
    $$('#eMode button').forEach(b => { b.classList.toggle('on', b.dataset.m === E.mode); b.onclick = () => { E.mode = b.dataset.m; store.set('e.mode', E.mode); paint(); }; });
    $$('#eLevel button').forEach(b => { b.classList.toggle('on', b.dataset.l === E.level); b.onclick = () => { E.level = b.dataset.l; store.set('e.level', E.level); paint(); }; });
    $('#eLevelHint').textContent = LEVEL_HINT[E.level];
    const users = Object.values(S.problems).filter(p => p.kind === 'user' && p.stage === E.stage);
    const gen = ($('#gText') && $('#gText').value.trim()) ? 1 : 0;
    let h = POOL_DEF.map(([k, name, tip]) => {
      const dis = (k === 'hazard' && E.stage === 'P4') || (k === 'instr' && !users.length && !gen);
      return `<label class="${dis ? 'dis' : ''}" title="${esc(dis ? (k === 'hazard' ? 'P4 没有流水线冒险' : '还没有这个阶段的新指令题：先在“新指令”页写声明或保存到题库') : tip)}"><input type="checkbox" data-p="${k}" ${E.pools.includes(k) && !dis ? 'checked' : ''} ${dis ? 'disabled' : ''}>${name}</label>`;
    }).join('');
    if (users.length || gen) {
      h += '<div style="flex-basis:100%;height:0"></div><span class="faint" style="font-size:12.5px;align-self:center">新指令：</span>';
      h += users.map(u => `<label><input type="checkbox" data-i="${esc(u.key)}" ${E.instr.includes(u.key) ? 'checked' : ''}>${esc(u.name || u.key)}</label>`).join('');
      if (gen) h += `<label title="“新指令”页里现在写着的声明"><input type="checkbox" data-i="GEN" ${E.instr.includes('GEN') ? 'checked' : ''}>新指令页当前的声明</label>`;
    }
    $('#ePools').innerHTML = h;
    $$('#ePools [data-p]').forEach(c => c.onchange = () => { E.pools = $$('#ePools [data-p]:checked').map(x => x.dataset.p); store.set('e.pools', E.pools); });
    $$('#ePools [data-i]').forEach(c => c.onchange = () => {
      E.instr = $$('#ePools [data-i]:checked').map(x => x.dataset.i); store.set('e.instr', E.instr);
      if (E.instr.length && !E.pools.includes('instr')) { E.pools.push('instr'); store.set('e.pools', E.pools); paint(); }
    });
    E.src.refresh();
  };
  E.paint = paint;
  $('#eTarget').value = store.get('e.target', 1000);
  $('#eMinutes').value = store.get('e.minutes', 10);
  $('#eTarget').onchange = () => store.set('e.target', +$('#eTarget').value || 0);
  $('#eMinutes').onchange = () => store.set('e.minutes', +$('#eMinutes').value || 0);
  $('#eStart').onclick = endlessStart;
  paint();
}
function endlessEnter() {
  E.paint && E.paint();
  if (E.id) endlessWatch(E.id, true); else endlessShowSetup();
}
function endlessShowSetup() {
  clearTimeout(E.timer);
  $('#eSetup').hidden = false; $('#eArena').hidden = true;
  E.paint && E.paint();
  api('/api/endless').then(list => {
    $('#eRecent').innerHTML = list.length ? `<div class="card"><div class="hd"><h3>本次启动以来的对局</h3></div><div class="bd" style="padding:0"><table class="tbl"><tr><th>阶段</th><th>模式</th><th>结果</th><th>关数</th><th>用时</th><th></th></tr>` +
      list.map(x => `<tr><td>${x.stage}</td><td>${x.mode === 'challenge' ? '挑战' : '耐力'} · ${esc(x.level_name)}</td><td>${esc(x.state === 'finished' ? x.reason : ({running: '进行中', paused: '暂停中', compiling: '编译中', error: '出错'}[x.state] || x.state))}</td><td>${x.played}${x.failed ? ` <span class="status-WA">（错 ${x.failed}）</span>` : ''}</td><td>${fmtDur(x.elapsed)}</td><td><a href="#" data-open="${x.id}">查看</a></td></tr>`).join('') + '</table></div></div>' : '';
    $$('[data-open]', $('#eRecent')).forEach(a => a.onclick = e => { e.preventDefault(); E.id = a.dataset.open; store.set('e.id', E.id); endlessWatch(E.id); });
  }).catch(() => {});
}
const fmtDur = s => { s = Math.floor(s || 0); const m = Math.floor(s / 60); return m >= 60 ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}` : `${m}:${String(s % 60).padStart(2, '0')}`; };
async function endlessStart() {
  const btn = $('#eStart');
  try {
    const pools = E.pools.filter(p => !(p === 'hazard' && E.stage === 'P4'));
    if (!pools.length) throw new Error('至少选一种题目来源');
    const instr = E.instr.filter(k => k !== 'GEN' && S.problems[k] && S.problems[k].stage === E.stage);
    const customs = E.instr.includes('GEN') ? ($('#gText').value || '') : '';
    if (pools.includes('instr') && !instr.length && !customs.trim()) throw new Error('选了“新指令”，但没有勾选具体的新指令题');
    btn.disabled = true; btn.textContent = '正在编译…';
    if (typeof Sound !== 'undefined') { Sound.ensure(); Sound.startMusic(); Sound.play('shuffle'); }
    const body = Object.assign(await E.src.payload(), {stage: E.stage, mode: E.mode, level: E.level, pools, instr_keys: instr, customs,
      target: +$('#eTarget').value || 0, minutes: +$('#eMinutes').value || 0, seed: $('#eSeed').value || null});
    if (!body.target && !body.minutes) throw new Error('目标关数和时间上限不能都是 0（总得有个终点）');
    const r = await api('/api/endless', body);
    E.id = r.id; store.set('e.id', r.id);
    endlessWatch(r.id);
  } catch (e) {
    toast(/地址不存在/.test(e.message) ? '评测机后台还是旧版本，请关掉评测机窗口重新启动' : e.message, 4000);
  } finally { btn.disabled = false; btn.textContent = '开始闯关'; }
}
function saveAsCustom(name, asm, customs, stage) {
  syncProg();
  C.progs.push({name, kind: 'asm', text: asm});
  C.cur = C.progs.length - 1;
  if (customs && customs.trim() && $('#gText').value.trim() !== customs.trim()) {
    if (!$('#gText').value.trim() || confirm('这个程序用到了新指令，要把它的语义也填到“新指令”第 1 步吗？（会覆盖那里现有的内容）')) {
      $('#gText').value = customs; store.set('gText', customs);
    }
  }
  if (stage && typeof G.setStage === 'function') G.setStage(stage);
  saveProgs(); loadProg();
  showPage('gen'); genTab('test', 'prog'); history.replaceState(null, '', '#/custom');
  toast('已存为自定义测试程序，改完 CPU 后点“运行”即可重测');
}

/* ---------------- 缩到最小 */
async function startShrink(box, job, r) {
  box.innerHTML = '<div class="shrink-box"><div class="row"><span class="spin"></span> <b>正在缩短</b><span class="muted" data-p="t">准备中：编译你的 CPU…</span></div><div class="bar" style="margin-top:8px"><i data-p="bar" style="width:0%;background:var(--accent)"></i></div></div>';
  let sid;
  try { sid = (await api('/api/shrink', {job: job.id, case: r.id})).id; }
  catch (e) { box.innerHTML = `<div class="err-box">${esc(/地址不存在/.test(e.message) ? '评测机后台还是旧版本，请关掉评测机窗口重新启动。' : e.message)}</div>`; return; }
  watchShrink(box, job, r, sid);
}
function watchShrink(box, job, r, sid) {
  if (!box.querySelector('[data-p="t"]')) box.innerHTML = '<div class="shrink-box"><div class="row"><span class="spin"></span> <b>正在缩短</b><span class="muted" data-p="t">准备中：编译你的 CPU…</span></div><div class="bar" style="margin-top:8px"><i data-p="bar" style="width:0%;background:var(--accent)"></i></div></div>';
  const tick = async () => {
    let it;
    try { it = await api('/api/shrink/' + sid); } catch (e) { box.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; return; }
    if (it.state === 'running') {
      if (it.original) {
        $('[data-p="t"]', box).textContent = `已尝试 ${it.tests} 次，剩 ${it.remaining} / ${it.original} 条指令`;
        $('[data-p="bar"]', box).style.width = (100 * (1 - it.remaining / it.original)).toFixed(0) + '%';
      }
      setTimeout(tick, 700); return;
    }
    if (it.state === 'error') { box.innerHTML = `<div class="err-box">${esc(it.message)}</div>`; return; }
    renderShrink(box, job, r, it);
  };
  tick();
}
function renderShrink(box, job, r, it) {
  const res = it.result || {};
  let h = `<div class="shrink-box"><div class="row"><b>🎯 缩短完成</b><span class="tag accent">${it.original} → ${it.remaining} 条指令</span><span class="faint">尝试 ${it.tests} 次，${it.seconds} 秒${it.timed_out ? '（到达时间上限，提前结束）' : ''}</span></div>
    <div class="muted" style="font-size:13px;margin:6px 0">去掉其中任何一条，这个错误都会消失或变成别的错误。地址与原测试点一致（被删掉的指令换成了 nop）。</div>
    <div class="window">${it.program.map(p => `<div class="${p.marker ? 'faint' : ''}"><span>${esc(p.pc)}</span><span>${esc(p.asm)}</span></div>`).join('')}</div>`;
  h += `<div style="margin-top:10px"><span class="status-${res.status}"><b>${esc(res.status || '')}</b></span>　${esc(res.message || '')}</div>`;
  if (res.expected != null || res.actual != null) h += `<div class="diff"><span class="k">期望</span><span class="exp">${esc(res.expected)}</span><span class="k">实际</span><span class="act">${esc(res.actual)}</span></div>`;
  else if (res.detail) h += `<pre class="window" style="white-space:pre-wrap">${esc(typeof res.detail === 'string' ? res.detail : JSON.stringify(res.detail, null, 1))}</pre>`;
  if (res.hints && res.hints.length) h += '<ul class="hints">' + res.hints.map(x => `<li>${esc(x)}</li>`).join('') + '</ul>';
  h += `<div class="row" style="margin-top:10px"><button class="btn sm primary" data-s="wave">看这个最小程序的波形</button><button class="btn sm" data-s="dl">下载 code.txt</button>${it.export ? '<button class="btn sm" data-s="save">存为自定义测试</button>' : ''}</div><div data-s="wbox" class="wave-box"></div></div>`;
  box.innerHTML = h;
  box.querySelector('[data-s="wave"]').onclick = e => { e.target.disabled = true; const wb = box.querySelector('[data-s="wbox"]'); wb._wave = {shrink: it.id, count: 40}; loadWave(wb, job, r, {shrink: it.id}); };
  box.querySelector('[data-s="dl"]').onclick = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([it.code], {type: 'text/plain'})); a.download = `${job.problem}_${r.id}_最小程序_code.txt`; a.click(); };
  const sv = box.querySelector('[data-s="save"]');
  if (sv) sv.onclick = () => saveAsCustom(`${r.id} 最小复现`, it.export.asm, it.export.customs, it.stage);
}

/* ---------------- 新指令出题 */
const GEN_TEMPLATES = {
  'R 型运算': `# 题面：统计 rs 与 rt 按位与后 1 的个数，写入 rd
@instr("cco rd, rs, rt", "000000 rs rt rd 00000 110000")
def cco(cpu, rd, rs, rt):
    cpu.set_reg(rd, ones(R[rs] & R[rt]))
`,
  'I 型运算': `# 题面：rs 与零扩展立即数按位异或后取反，写入 rt
@instr("xnori rt, rs, imm", "111100 rs rt imm16")
def xnori(cpu, rt, rs, imm):
    cpu.set_reg(rt, ~(R[rs] ^ imm))
`,
  '条件写回 load': `# 题面：读出整字；读数大于旧 rt（无符号）写 rt，否则写 31 号寄存器
@instr("lwgt rt, offset(base)", "110101 base rt offset16", writes="rt|31")
def lwgt(cpu, rt, base, offset):
    word = cpu.load(u32(R[base] + offset) & ~3, 4)
    cpu.set_reg(rt if word > R[rt] else 31, word)
`,
  '条件跳转并链接': `# 题面：rs 按有符号数 <= 0 时跳到 PC 相对目标，并把 PC+8 写入 $31
@instr("blezalc rs, label", "110000 rs 00000 offset16")
def blezalc(cpu, rs, label):
    if signed(R[rs]) <= 0:
        cpu.link(31)
        cpu.jump(label)
`,
  '寄存器跳转': `# 题面：rt 为零时跳到 rs 指定的地址，并把 PC+8 写入 $31
@instr("bezal rs, rt", "000000 rs rt 00000 00000 110110")
def bezal(cpu, rs, rt):
    if R[rt] == 0:
        cpu.link(31)
        cpu.jump(R[rs])
`,
  '乘除': `# 题面：{HI,LO} 减去 rs*rt 的 64 位有符号积
@instr("msub rs, rt", "000000 rs rt 00000 00000 110010")
def msub(cpu, rs, rt):
    v = ((cpu.hi << 32) | cpu.lo) - signed(R[rs]) * signed(R[rt])
    cpu.set_hilo(bits(v, 63, 32), bits(v, 31, 0))
`,
  '条件存储': `# 题面：rt 为奇数时把 rt 的低 16 位写到有效地址处的半字
@instr("shodd rt, offset(base)", "110011 base rt offset16")
def shodd(cpu, rt, base, offset):
    if R[rt] & 1:
        cpu.store(R[base] + offset, 2, R[rt])
`,
};
const GEN_DOC = `
<h4>1. 基本结构</h4>
<p>每条新指令由两部分组成：第一行 <code>@instr(...)</code> 说明<b>怎么写、怎么编码</b>，下面的函数说明<b>它做了什么</b>。</p>
<pre class="code">@instr("cco rd, rs, rt", "000000 rs rt rd 00000 110000")
def cco(cpu, rd, rs, rt):
    cpu.set_reg(rd, ones(R[rs] &amp; R[rt]))</pre>
<p>一次可以声明多条指令；出题时会让你选为哪一条生成。</p>

<h4>2. @instr("汇编写法", "编码", writes=...)</h4>
<table><tr><th>部分</th><th>写法</th></tr>
<tr><td>汇编写法</td><td>助记符 + 操作数，如 <code>clz rd, rs</code>、<code>lwer rt, offset(base)</code>、<code>blezalc rs, label</code>、<code>jap target</code>、<code>shl</code>（无操作数）</td></tr>
<tr><td>编码</td><td>照抄题目册：0/1 常量与字段名用空格隔开，总共 32 位。字段：<code>rs rt rd shamt</code>（5 位）、<code>imm</code>/<code>offset</code>/<code>imm16</code>/<code>offset16</code>（16 位）、<code>target</code>/<code>target26</code>（26 位）</td></tr>
<tr><td>writes（可选）</td><td>目的寄存器由数据决定时，列出所有可能：<code>"rt|31"</code>、<code>"rd"</code>、<code>"0..31"</code>、<code>"none"</code>。语义写了没声明的寄存器会直接报错</td></tr></table>

<h4>3. 函数参数（按需列出，名字必须用下面这些）</h4>
<table><tr><th>参数</th><th>得到的值</th></tr>
<tr><td>rs rt rd</td><td>寄存器<b>编号</b>（0–31），要读值用 <code>R[rs]</code></td></tr>
<tr><td>base</td><td>同 rs（写 offset(base) 时用）</td></tr>
<tr><td>shamt</td><td>移位量</td></tr>
<tr><td>imm / uimm</td><td>16 位立即数，零扩展</td></tr>
<tr><td>simm / offset</td><td>16 位立即数，符号扩展</td></tr>
<tr><td>label</td><td>分支目标地址，已算好：PC + 4 + offset×4</td></tr>
<tr><td>target</td><td>J 型跳转目标地址，已算好：{(PC+4)[31:28], target, 00}</td></tr></table>

<h4>4. 读写处理器状态</h4>
<table><tr><th>写法</th><th>作用</th></tr>
<tr><td>R[i]</td><td>读寄存器 i（读到的是本条指令执行前的值）</td></tr>
<tr><td>cpu.set_reg(i, v)</td><td>写寄存器 i；写 $0 自动忽略；也可写成 <code>R[i] = v</code></td></tr>
<tr><td>cpu.hi / cpu.lo</td><td>读 HI / LO</td></tr>
<tr><td>cpu.set_hilo(hi, lo)</td><td>同时写 HI、LO</td></tr>
<tr><td>cpu.load(addr, size)</td><td>读内存，size 为 1/2/4，零扩展；<code>sign=True</code> 符号扩展</td></tr>
<tr><td>cpu.store(addr, size, v)</td><td>写内存（只写 v 的低 size 字节）</td></tr>
<tr><td>cpu.jump(addr)</td><td>跳转；P5–P7 先执行延迟槽，P4 立即跳</td></tr>
<tr><td>cpu.link(31)</td><td>写链接地址：有延迟槽时 PC+8，P4 为 PC+4</td></tr>
<tr><td>cpu.annul()</td><td>不执行延迟槽（likely 类分支）</td></tr>
<tr><td>cpu.exception(code)</td><td>触发异常，仅 P7</td></tr>
<tr><td>cpu.pc</td><td>本条指令的地址</td></tr></table>

<h4>5. 工具函数（对应题目册里的 Verilog 写法）</h4>
<table><tr><th>写法</th><th>含义</th></tr>
<tr><td>bits(x, 31, 16)</td><td>x[31:16]；<code>bits(x, 31)</code> 即 x[31]</td></tr>
<tr><td>sext(x, 16)</td><td>把 16 位的 x 符号扩展到 32 位</td></tr>
<tr><td>zext(x, 16)</td><td>只保留低 16 位</td></tr>
<tr><td>cat(a, 16, b, 16)</td><td>{a[15:0], b[15:0]}，可以拼任意多段</td></tr>
<tr><td>signed(x)</td><td>按 32 位有符号数理解 x（$signed）；<code>signed(x, 16)</code> 按 16 位</td></tr>
<tr><td>u32(x)</td><td>截成 32 位无符号数（加减后用）</td></tr>
<tr><td>ones(x) clz(x) ctz(x)</td><td>1 的个数、前导零个数、末尾零个数</td></tr></table>

<h4>6. 执行规则</h4>
<ul>
<li><b>先读后写</b>：函数里所有的读都看到执行前的状态；写在函数结束后才生效。所以先 <code>set_reg</code> 再读 <code>R[]</code>，读到的仍是旧值。</li>
<li><b>不写就是不改</b>：“条件不满足不写回”直接用 <code>if</code> 包起来。</li>
<li><b>数值是 Python 整数</b>：不会自动截断。比较大小前想清楚有符号还是无符号（<code>signed()</code>），算地址时用 <code>u32()</code>。</li>
<li><b>访存要合法</b>：地址越界或未对齐，生成器会换一组输入；如果题目要求的行为本身就是“未对齐”，在 P5/P6 里没法测。</li>
</ul>

<h4>7. 生成的 24 个测试点</h4>
<ul>
<li>01–04 功能与边界值；05–08 源操作数由运算产生（间隔 0–3 条）；09–12 由 load 产生（间隔 0–3 条）</li>
<li>13–14 寄存器重合；15 目的或源为 $0；16 涉及 $31；17–18 源操作数由 mflo 产生</li>
<li>19–20 结果马上被 sw / 分支使用；21–22 位于延迟槽；23 随机组合；24 与基础指令混合回归</li>
<li>边界值会自动加入你语义里出现的常数及其 ±1（比如写了 <code>0x3000</code> 就会测 0x2fff、0x3000、0x3001）。</li>
</ul>

<h4>8. 常见错误</h4>
<ul>
<li>忘了 <code>R[...]</code>：直接写 <code>rs + rt</code> 算的是寄存器<b>编号</b>之和。</li>
<li>有符号比较忘了 <code>signed()</code>：<code>R[rs] &lt; 0</code> 永远不成立。</li>
<li>链接地址自己写成 <code>cpu.pc + 4</code>：有延迟槽时应为 PC+8，直接用 <code>cpu.link(31)</code>。</li>
<li>编码位数不是 32：生成时会报错并告诉你算出来是几位。</li>
</ul>`;

const G = {stage: store.get('gStage', 'P6'), seed: store.get('gSeed', 2026), name: null, report: null, quality: null, editing: null};
let genPicker;
function genNames() { return [...$('#gText').value.matchAll(/@instr\(\s*["'](\w+)/g)].map(m => m[1]); }
function genTab(which, t) {
  const key = which === 'src' ? 'gSrcTab' : 'gTestTab';
  store.set(key, t);
  $$(`#${key} button`).forEach(b => b.classList.toggle('on', b.dataset.t === t));
  if (which === 'src') {
    $('#gPaneRtl').hidden = t !== 'rtl'; $('#gPaneCode').hidden = t !== 'code';
    if (t === 'rtl') renderRtl();
  } else {
    $('#gPaneAuto').hidden = t !== 'auto'; $('#gPaneProg').hidden = t !== 'prog';
  }
}
function genTabs() {
  $$('#gSrcTab button').forEach(b => b.onclick = () => genTab('src', b.dataset.t));
  $$('#gTestTab button').forEach(b => b.onclick = () => genTab('test', b.dataset.t));
  genTab('src', store.get('gSrcTab', 'code'));
  genTab('test', store.get('gTestTab', 'auto'));
}
function initGen() {
  $('#gDoc').innerHTML = GEN_DOC;
  $('#gText').value = store.get('gText', GEN_TEMPLATES['R 型运算']);
  $('#gText').oninput = () => store.set('gText', $('#gText').value);
  $('#gText').onkeydown = e => { if (e.key === 'Tab') { e.preventDefault(); const t = e.target, s = t.selectionStart; t.setRangeText('    ', s, t.selectionEnd, 'end'); t.dispatchEvent(new Event('input')); } };
  $('#gTpl').innerHTML = Object.keys(GEN_TEMPLATES).map(k => `<button class="btn sm" data-t="${esc(k)}">${esc(k)}</button>`).join('');
  $$('#gTpl button').forEach(b => b.onclick = () => {
    const cur = $('#gText').value.trim();
    if (cur && !confirm('用模板替换当前内容？（取消则追加在后面）')) $('#gText').value = cur + '\n\n' + GEN_TEMPLATES[b.dataset.t];
    else $('#gText').value = GEN_TEMPLATES[b.dataset.t];
    store.set('gText', $('#gText').value);
  });
  $('#gSeed').value = G.seed;
  $('#gSeed').onchange = () => { G.seed = +$('#gSeed').value || 2026; store.set('gSeed', G.seed); };
  G.setStage = s => { G.stage = s; store.set('gStage', s); renderStageSeg($('#gStage'), G.stage, G.setStage, ['P4', 'P5', 'P6', 'P7']);
    genPicker.refresh(); customPicker && customPicker.refresh(); if (RT.parsed) rtTranslate(); };
  renderStageSeg($('#gStage'), G.stage, G.setStage, ['P4', 'P5', 'P6', 'P7']);
  genPicker = sourcePicker($('#gSource'), () => G.stage); genPicker.refresh();
  genTabs();
  fillBackendSelect($('#gBackend'));
  $('#gGen').onclick = genGenerate;
  $('#gRun').onclick = genRun;
  $('#gSave').onclick = () => bankOpenForm();
  $('#gQualityBtn').onclick = () => genQuality();
  $('#gClassBtn').onclick = () => {
    const names = genNames();
    if (!names.length) { toast('先写好新指令声明'); return; }
    const box = $('#gClassCard'); box.hidden = false;
    classCard($('#gClass'), {decl: $('#gText').value, name: names.includes(G.name) ? G.name : names[0]});
    box.scrollIntoView({behavior: 'smooth', block: 'nearest'});
  };
  initBankForm();
}
async function genGenerate() {
  const el = $('#gResult'), btn = $('#gGen');
  const names = genNames();
  if (!names.length) { toast('先写好新指令声明，或点上面的模板'); return; }
  const name = names.includes(G.name) ? G.name : names[0];
  try {
    btn.disabled = true;
    el.innerHTML = '<div class="row"><span class="spin"></span> 正在探测语义并生成 24 个测试程序（约 5–10 秒）…</div>';
    const rep = await api('/api/custom/generate', {stage: G.stage, customs: $('#gText').value, name, seed: G.seed});
    G.report = rep; G.name = name;
    el.innerHTML = (names.length > 1 ? `<div class="row" style="margin-bottom:8px"><span class="muted">为哪条指令生成：</span>${names.map(n => `<button class="btn sm ${n === name ? 'primary' : ''}" data-gn="${esc(n)}">${esc(n)}</button>`).join('')}</div>` : '')
      + `<div class="row" style="margin-bottom:6px"><b>${esc(G.stage)} · ${esc(rep.profile.syntax)}</b><span class="tag">种子 ${G.seed}</span><span class="grow"></span><button class="btn sm" id="gAgain">换一套（种子 +1）</button></div>`
      + generatedHtml(rep, true).replace('margin-top:16px;border-top:1px solid var(--line);padding-top:14px', '');
    $$('[data-gn]', el).forEach(b => b.onclick = () => { G.name = b.dataset.gn; genGenerate(); });
    $('#gAgain').onclick = () => { G.seed += 1; $('#gSeed').value = G.seed; store.set('gSeed', G.seed); genGenerate(); };
    $('#gRunCard').hidden = false;
  } catch (e) { el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; $('#gRunCard').hidden = true; }
  finally { btn.disabled = false; }
}
async function genRun() {
  const btn = $('#gRun');
  try {
    btn.disabled = true;
    const names = genNames();
    const body = {stage: G.stage, customs: $('#gText').value, programs: [], backend: $('#gBackend').value,
                  generate: {name: names.includes(G.name) ? G.name : names[0], seed: G.seed}, ...(await genPicker.payload())};
    const {id} = await api('/api/custom', body);
    $('#gJobCard').hidden = false;
    watchJob(id, $('#gJob'), null);
  } catch (e) { toast(e.message, 5000); } finally { btn.disabled = false; }
}

/* ---------------- 检查质量 & 加入题库 */
const GROUP_NAME = {past: '往年题', mock: '模拟题', mine: '我的题库'};
function qualityFresh() { return G.quality && G.quality.text === $('#gText').value && G.quality.stage === G.stage; }
async function genQuality(silent) {
  const card = $('#gQualityCard'), el = $('#gQuality'), btn = $('#gQualityBtn');
  if (!genNames().length) { toast('先写好新指令声明'); return null; }
  card.hidden = false; btn.disabled = true;
  el.innerHTML = '<div class="row"><span class="spin"></span> 正在检查：跑分支覆盖、补测试点、做变异测试（一般 5–20 秒）…</div>';
  try {
    const text = $('#gText').value;
    const rep = await api('/api/quality', {stage: G.stage, customs: text, seed: G.seed});
    G.quality = {text, stage: G.stage, report: rep};
    el.innerHTML = qualityHtml(rep);
    bankSummary();
    return rep;
  } catch (e) { el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; G.quality = null; return null; }
  finally { btn.disabled = false; }
}
function qualityHtml(r) {
  const c = r.coverage, m = r.mutation;
  const full = c.covered === c.total, all = m.killed === m.total;
  const mark = ok => ok ? '<span style="color:var(--ac)">✓</span>' : '<span style="color:var(--wa)">✗</span>';
  let h = `<div class="row" style="gap:8px;margin-bottom:14px">
      <span class="tag" style="${full ? 'color:var(--ac);background:var(--ac-bg)' : 'color:var(--tle);background:var(--tle-bg)'}">分支覆盖 ${c.covered} / ${c.total}</span>
      <span class="tag" style="${all ? 'color:var(--ac);background:var(--ac-bg)' : 'color:var(--tle);background:var(--tle-bg)'}">能抓住 ${m.killed} / ${m.total} 种常见写错</span>
      <span class="tag">共 ${r.points} 个测试点${r.added.length ? `（自动补充 ${r.added.length} 个）` : ''}</span></div>`;
  if (c.items.length) {
    h += `<table class="table" style="margin-bottom:14px"><thead><tr><th>条件</th><th style="width:70px">为真</th><th style="width:70px">为假</th></tr></thead><tbody>`
      + c.items.map(it => `<tr><td class="mono">${esc(it.cond)}</td><td>${it.guard ? '<span class="faint">不需要</span>' : mark(it.true)}</td><td>${mark(it.false)}</td></tr>`).join('')
      + '</tbody></table>';
    if (c.items.some(it => it.guard)) h += '<div class="faint" style="font-size:12.5px;margin:-6px 0 12px">“不需要”：分支里只有 raise，表示题目保证不会出现这种输入。</div>';
  } else h += '<div class="faint" style="margin-bottom:12px">语义里没有 if / while 判断，不需要分支覆盖。</div>';
  if (r.added.length) h += `<div style="margin-bottom:12px"><b>自动补充的测试点</b><ul style="margin:6px 0 0 18px">${r.added.map(a => `<li>${esc(a.title)}</li>`).join('')}</ul>
      <div class="faint" style="font-size:12.5px;margin-top:4px">加入题库时一起保存（文件里的 AUTO_TESTS）。</div></div>`;
  if (m.survivors.length) h += `<div><b>这些写错还测不出来</b><ul style="margin:6px 0 0 18px">${m.survivors.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
      <div class="faint" style="font-size:12.5px;margin-top:4px">已经搜过能区分它们的输入但没找到，多半是和原语义等价的写法。确实不等价的话，可以在声明后面手写 TESTS 补一个测试。</div></div>`;
  else if (m.total) h += '<div class="faint">常见写错都能被这套测试抓出来。</div>';
  if (r.mars) {
    h += `<div style="margin-top:18px"><b>课程 MARS 兼容</b>`
      + (r.mars.length ? `<ul class="mars-warn">${r.mars.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`
                       : '<div class="faint" style="margin-top:4px">没有发现会让同学在课程 MARS 里踩坑的写法。</div>')
      + '</div>';
  }
  if (r.probe && r.probe.length) {
    h += `<div style="margin-top:18px"><b>边界探测</b>
      <div class="faint" style="font-size:12.5px;margin:4px 0 8px">拿这些典型输入单独跑一次新指令。逐行看一遍是不是你想要的结果；不是的话改语义，是的话想想题面有没有写清楚。</div>
      <table class="table probe"><thead><tr><th>情况</th><th>指令</th><th>结果</th></tr></thead><tbody>`
      + r.probe.map(p => `<tr><td>${esc(p.case)}</td><td class="mono">${esc(p.asm_line.replace(/PROBE_T/g, 'label'))}</td><td class="mono">${esc(p.result)}</td></tr>`).join('')
      + `</tbody></table><div class="faint" style="font-size:12.5px;margin-top:6px">探测时 0x100、0x104 两个字预先放着 0x80ff7f01、0x12345678${r.probe.some(p => /HI =/.test(p.result)) ? '；HI、LO 预先是 0x80000000、0xffffffff' : ''}；未写出的寄存器都是 0。</div></div>`;
  }
  return h;
}
function initBankForm() {
  $$('#bGroup button').forEach(b => b.onclick = () => { $$('#bGroup button').forEach(x => x.classList.toggle('on', x === b)); bankGroupChanged(); });
  $('#bCancel').onclick = () => { $('#gSaveCard').hidden = true; if (G.editing) { G.editing = null; bankBanner(); } };
  $('#bSave').onclick = bankSave;
  bankBanner();
}
function bankGroup() { const b = $('#bGroup button.on'); return b ? b.dataset.g : 'past'; }
async function bankGroupChanged(keepId) {
  const g = bankGroup();
  $('#bIdRow').hidden = g === 'mine';
  if (g === 'mine' || keepId) return;
  try {
    const r = await api(`/api/bank/next?stage=${G.stage}&group=${g}&key=${encodeURIComponent(G.editing || '')}`);
    $('#bId').value = r.id;
  } catch (e) { toast(e.message); }
}
function bankSummary() {
  const el = $('#bQuality'); if (!el) return;
  if (!qualityFresh()) { el.innerHTML = '<span class="faint">保存前会先自动检查一次质量（分支覆盖、变异测试），并把补充的测试点一起存进去。</span>'; return; }
  const r = G.quality.report, c = r.coverage, m = r.mutation;
  el.innerHTML = `质量：分支覆盖 ${c.covered}/${c.total}，能抓住 ${m.killed}/${m.total} 种常见写错${r.added.length ? `，会一起保存自动补充的 ${r.added.length} 个测试点` : ''}。`;
}
function bankBanner() {
  const el = $('#gEditing');
  el.hidden = !G.editing;
  if (G.editing) el.innerHTML = `正在编辑题库里的 <b class="mono">${esc(G.editing)}</b>：保存会替换原题（可以换分组），旧文件放进回收站。<span class="grow"></span><button class="btn sm" id="gEditQuit">不编辑了</button>`;
  if ($('#gEditQuit')) $('#gEditQuit').onclick = () => { G.editing = null; bankBanner(); $('#gSaveCard').hidden = true; };
}
function bankOpenForm(src) {
  const names = genNames();
  if (!names.length) { toast('先写好新指令声明'); return; }
  $('#gSaveCard').hidden = false;
  const g = src ? src.group : store.get('bGroup', 'past');
  $$('#bGroup button').forEach(x => x.classList.toggle('on', x.dataset.g === g));
  if (src) {
    $('#bId').value = src.id || ''; $('#bTitle').value = src.title || ''; $('#bSource').value = src.source || '';
    $('#bDesc').value = src.description || ''; $('#bNote').value = src.note || '';
    bankGroupChanged(true);
  } else {
    if (!$('#bTitle').value) $('#bTitle').value = names[0];
    bankGroupChanged();
  }
  bankSummary();
  $('#gSaveCard').scrollIntoView({behavior: 'smooth', block: 'start'});
}
async function bankSave() {
  const btn = $('#bSave'), g = bankGroup();
  btn.disabled = true;
  try {
    if (!qualityFresh()) {
      $('#bQuality').innerHTML = '<span class="row"><span class="spin"></span> 先检查质量…</span>';
      if (!(await genQuality())) return;
    }
    const r = await api('/api/bank/save', {stage: G.stage, group: g, customs: $('#gText').value, id: $('#bId').value.trim().toUpperCase(),
      title: $('#bTitle').value, source: $('#bSource').value, description: $('#bDesc').value, note: $('#bNote').value,
      auto_tests: G.quality.report.added, replace: G.editing});
    store.set('bGroup', g);
    S.problems = await api('/api/problems');
    G.editing = null; bankBanner();
    $('#gSaveCard').hidden = true;
    toast(`已加入 ${G.stage} ${GROUP_NAME[g]}：${r.key}` + (r.warnings.length ? `（提醒：${r.warnings.join('；')}）` : ''), 6000);
    renderList();
  } catch (e) { toast(e.message, 7000); }
  finally { btn.disabled = false; }
}
async function bankEdit(key) {
  try {
    const src = await api('/api/bank/source?key=' + encodeURIComponent(key));
    G.stage = src.stage; store.set('gStage', src.stage);
    $('#gText').value = src.decl; store.set('gText', src.decl);
    renderStageSeg($('#gStage'), G.stage, s => { G.stage = s; store.set('gStage', s); genPicker.refresh(); }, ['P4', 'P5', 'P6', 'P7']);
    G.editing = key; G.quality = null;
    uiVT(() => { showPage('gen'); genTab('src', 'code'); });
    bankBanner();
    $('#gQualityCard').hidden = true;
    bankOpenForm(src);
  } catch (e) { toast(e.message, 5000); }
}
async function bankDelete(key) {
  const p = S.problems[key];
  if (!confirm(`删除 ${key} ${p ? p.name : ''}？\n文件会移到回收站（problem_pack/_trash 或 user_problems/_trash），需要时可以拿回来。`)) return;
  try {
    const r = await api('/api/bank/delete', {key});
    S.problems = await api('/api/problems');
    const next = Object.keys(S.problems).find(k => S.problems[k].stage === (p ? p.stage : S.stage));
    toast(`已删除，文件在 ${r.trash}`, 5000);
    selectProblem(next);
  } catch (e) { toast(e.message, 5000); }
}

/* ---------------- 兼容检查 */
let lintPicker, lintStage = store.get('lStage', 'P6');
function initLint() {
  renderStageSeg($('#lStage'), lintStage, s => { lintStage = s; store.set('lStage', s); lintPicker.refresh(); }, ['P4', 'P5', 'P6', 'P7']);
  lintPicker = sourcePicker($('#lSource'), () => lintStage); lintPicker.refresh();
  $('#lintRun').onclick = async () => {
    const el = $('#lResult'), btn = $('#lintRun');
    try {
      btn.disabled = true; el.innerHTML = '<div class="card"><div class="bd row"><span class="spin"></span> 检查中（调用 ISE 时需要十几秒）…</div></div>';
      const r = await api('/api/lint', {stage: lintStage, use_ise: $('#lUseIse').checked, ...(await lintPicker.payload())});
      const c = r.counts;
      el.innerHTML = `<div class="card"><div class="hd"><h3>检查结果</h3><div class="counts"><span class="cnt error">${c.error} 处 ISE 会报错</span><span class="cnt warning">${c.warning} 个警告</span><span class="cnt info">${c.info} 个提示</span></div></div><div class="bd">
        <div class="row" style="margin-bottom:12px">${r.tools.map(t => `<span class="tag" style="color:${t.ok === true ? 'var(--ac)' : t.ok === false ? 'var(--wa)' : 'var(--muted)'}">${t.ok === true ? '✓' : t.ok === false ? '✗' : '–'} ${esc(t.message)}</span>`).join('')}<span class="faint" style="font-size:12.5px">检查了 ${r.files.length} 个文件${r.ignored.length ? '，忽略了 TB：' + esc(r.ignored.join('、')) : ''}</span></div>
        ${r.compile_errors.length ? compileErrorsHtml({errors: r.compile_errors, diagnostics: ''}) : ''}
        ${r.items.length ? lintItemsHtml(r.items) : '<div class="empty" style="color:var(--ac)">没有发现兼容性问题 🎉</div>'}</div></div>`;
    } catch (e) { el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; } finally { btn.disabled = false; }
  };
}

/* ---------------- 提交记录 */
async function loadHistory() {
  const el = $('#hList');
  try {
    const items = await api('/api/submissions');
    if (!items.length) { el.innerHTML = '<div class="empty">还没有提交</div>'; return; }
    el.innerHTML = `<table class="table"><tr><th>时间</th><th>题目</th><th>工具链</th><th>结果</th><th>来源</th></tr>` + items.map(m => {
      const s = m.summary || {}; const ok = s.total && s.passed === s.total;
      return `<tr class="click" data-id="${esc(m.id)}" data-p="${esc(m.problem)}" data-k="${esc(m.kind || 'problem')}"><td>${new Date((m.created || 0) * 1000).toLocaleString()}</td><td><b>${esc(m.problem)}</b></td><td>${esc(BACKEND_SHORT[m.backend] || m.backend || '')}</td>
        <td class="${m.state === 'error' ? 'status-RE' : ok ? 'status-AC' : s.total ? 'status-WA' : ''}">${m.state === 'done' ? `${s.passed} / ${s.total}` : esc(m.state === 'error' ? '出错：' + (m.message || '') : m.message || m.state)}</td>
        <td class="faint" style="max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(m.source_path || (m.files || []).map(f => f.name).join('、'))}</td></tr>`;
    }).join('') + '</table>';
    $$('tr.click', el).forEach(tr => tr.onclick = () => openJob(tr.dataset.id, tr.dataset.k === 'custom' ? null : tr.dataset.p));
  } catch (e) { el.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; }
}
function openJob(id, problem) {
  if (problem && S.problems[problem]) { showPage('judge'); selectProblem(problem); watchJob(id, $('#result'), S.problems[problem]); }
  else { showPage('gen'); genTab('test', 'prog'); watchJob(id, $('#cResult'), null); }
  history.replaceState(null, '', '#/job/' + id);
}

/* ---------------- 设置 */
function renderSettings() {
  if (!S.status) return;
  const st = S.status;
  $('#beList').innerHTML = st.backends.map(b => `<div class="be ${b.id === st.config.backend ? 'on' : ''} ${b.available ? '' : 'dis'}" data-id="${b.id}"><input type="radio" ${b.id === st.config.backend ? 'checked' : ''} ${b.available ? '' : 'disabled'}><div><div class="t">${esc(b.name)}</div><div class="d">${esc(b.detail || '')}</div></div></div>`).join('');
  $$('#beList .be').forEach(el => el.onclick = async () => {
    if (el.classList.contains('dis')) return toast('这个工具链当前不可用：' + (st.backends.find(b => b.id === el.dataset.id) || {}).detail);
    await api('/api/config', {backend: el.dataset.id}); await loadStatus(); renderSettings(); toast('默认工具链已切换');
  });
  $('#isePath').value = st.config.ise_path || ''; $('#workers').value = st.config.workers || 0;
  $('#iseMsg').textContent = st.ise.message; $('#iseMsg').style.color = st.ise.ok ? 'var(--ac)' : 'var(--muted)';
}
$('#iseSave').onclick = async () => { try { await api('/api/config', {ise_path: $('#isePath').value.trim().replace(/^"|"$/g, '')}); await loadStatus(); renderSettings(); toast(S.status.ise.message, 4000); } catch (e) { toast(e.message); } };
$('#wSave').onclick = async () => { try { await api('/api/config', {workers: +$('#workers').value || 0}); await loadStatus(); toast('已保存'); } catch (e) { toast(e.message); } };
$('#helpBox').innerHTML = `<div class="two"><div>
  <b>两种工具链</b><ul class="muted">
  <li><b>Icarus（随包）</b>：免安装，速度最快，适合日常调试。</li>
  <li><b>ISE 编译检查 + Icarus</b>：先用课上同款的 ISE 编译器编译一遍（不通过直接判 CE，并列出 ISE 的报错和警告），再用 Icarus 跑点。考前建议用它确认。</li>
</ul>
  <b>小技巧</b><ul class="muted"><li>“本机路径”直接读你的工程目录，改完代码不用重新上传。</li><li>加指令前先跑一遍对应阶段的“冒险矩阵”，确认基础 CPU 的转发和阻塞没问题。</li><li>课上自己写的测试可以放到“自定义测试”里，先“预览期望”核对，再对比 CPU。</li></ul></div><div>
  <b>状态含义</b><ul class="muted"><li><b class="status-AC">AC</b>：全部写入事件与期望一致</li><li><b class="status-WA">WA</b>：写入的 PC、寄存器、值或地址不一致，或者多写、少写</li><li><b class="status-TLE">TLE</b>：前面都对，但在周期上限内没跑完（常见于流水线卡死）</li><li><b class="status-CE">CE</b>：编译失败或接口不符</li><li><b class="status-RE">RE</b>：仿真器异常或环境问题</li></ul>
  <b>接口要求</b><ul class="muted"><li>P4/P5：顶层 <code>mips(clk, reset)</code>，CPU 自己 <code>$readmemh("code.txt")</code> 并按课程格式打印。</li><li>P6：外置 IM/DM，CPU 内不要打印、读文件或 <code>$finish</code>。</li><li>P7：再加 <code>interrupt</code>、<code>macroscopic_pc</code>、<code>m_int_addr/m_int_byteen</code>。</li></ul></div></div>`;

/* ---------------- 启动 */
async function boot() {
  try { await loadStatus(); S.problems = await api('/api/problems'); }
  catch (e) { document.body.innerHTML = `<div class="err-box" style="margin:40px">无法连接评测服务：${esc(e.message)}<br>请确认 CO Card 的命令行窗口还开着。</div>`; return; }
  initCustom().catch(e => toast(e.message)); initLint(); initGen(); initEndless();
  await route();
  window.addEventListener('hashchange', route);
}
async function route() {
  const h = location.hash.slice(2).split('/');
  if (h[0] === 'job' && h[1]) {
    if (!S.key) renderList();
    try { const j = await api('/api/jobs/' + h[1]); openJob(h[1], j.kind === 'custom' ? null : j.problem); } catch (e) { toast(e.message); }
    return;
  }
  if (h[0] === 'custom') { showPage('gen'); genTab('test', 'prog'); if (S.key) return; }
  else if (h[0] === 'rtl') { showPage('gen'); genTab('src', 'rtl'); if (S.key) return; }
  else if (['gen', 'endless', 'history', 'settings', 'isefix', 'ta'].includes(h[0])) { showPage(h[0]); if (S.key) return; }
  else showPage('judge');
  let key = h[0] === 'judge' && h[1] && S.problems[decodeURIComponent(h[1])] ? decodeURIComponent(h[1]) : (S.key || store.get('last.' + S.stage));
  if (!key || !S.problems[key]) { const first = Object.values(S.problems).find(p => p.stage === S.stage); key = first && first.key; }
  if (key !== S.key) { renderList(); selectProblem(key); }
}
boot();


/* ---------------- ISE Win11 修复 */
const IF_LEVEL = {ok: ['ac', '正常'], warn: ['part', '注意'], bad: ['wa', '有问题'], info: ['', '提示']};
async function renderIseFix(note) {
  const box = $('#ifPatch');
  let st;
  try { st = await api('/api/isefix/status'); } catch (e) { box.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; return; }
  $('#ifEnv').innerHTML = st.environment.map(x => `<div class="if-row"><span class="if-tag ${IF_LEVEL[x.level][0]}">${IF_LEVEL[x.level][1]}</span><div><b>${esc(x.title)}</b><div class="faint" style="font-size:12.5px;margin-top:2px">${esc(x.detail)}</div></div></div>`).join('');
  if (!st.windows) { box.innerHTML = '<div class="faint">ISE 只能在 Windows 上使用，这台电脑不需要修复。</div>'; return; }
  if (!st.ok) {
    box.innerHTML = `<div class="err-box">${esc(st.message)}</div><button class="btn" id="ifGoSettings">去填写 ISE 安装目录</button>`;
    $('#ifGoSettings').onclick = () => { showPage('settings'); history.replaceState(null, '', '#/settings'); };
    return;
  }
  const files = st.files.map(f => `<div class="if-row"><span class="if-tag ${f.state === 'patched' ? 'ac' : 'part'}">${f.state === 'patched' ? '已修复' : f.state === 'original' ? '原版' : '出错'}</span><span class="mono" style="font-size:12.5px">${esc(f.path.replace(/\//g, '\\'))}\\libPortability.dll</span></div>`).join('');
  const backups = st.files.some(f => f.backup);
  box.innerHTML = `
    <div><span class="faint">ISE 安装目录</span><div class="mono" style="margin-top:2px">${esc(st.path)}</div></div>
    <div class="if-big ${st.patched ? 'ok' : ''}">${st.patched ? '已经修复，ISE 可以正常打开文件对话框' : st.nosh ? '还没有修复' : '找不到 libPortabilityNOSH.dll，ISE 可能安装不完整'}</div>
    <div>${files || '<div class="faint">没有找到 64 位的 libPortability.dll</div>'}</div>
    <div class="row">${st.patched ? '' : `<button class="btn primary" id="ifApply" ${st.nosh ? '' : 'disabled'}>一键修复</button>`}
      ${backups ? '<button class="btn ghost" id="ifRestore">还原</button>' : ''}<button class="btn ghost" id="ifRefresh">重新检测</button></div>
    <div class="faint" style="font-size:12.5px">修复前请先关闭 ISE、ISim 和 License 管理器。</div>
    <div id="ifMsg">${note || ''}</div>`;
  const act = async (url, btn) => {
    btn.disabled = true;
    try {
      const r = await api(url, {});
      let h = `<div class="hint-box">${esc(r.message)}</div>`;
      if (r.need_admin) {
        h += `<button class="btn primary" id="ifElevate" style="margin-top:8px">用管理员权限完成</button><div class="faint" style="font-size:12.5px;margin-top:4px">会弹出 Windows 的权限确认窗口。也可以手动以管理员身份运行：<span class="mono">${esc(r.script)}</span></div>`;
      }
      await renderIseFix(h);
      if (r.need_admin) $('#ifElevate').onclick = async () => { try { const e = await api('/api/isefix/elevate', {script: r.script}); $('#ifMsg').innerHTML = `<div class="hint-box">${esc(e.message)}</div>`; } catch (e) { toast(e.message, 5000); } };
    } catch (e) { toast(e.message, 6000); btn.disabled = false; }
  };
  if ($('#ifApply')) $('#ifApply').onclick = e => act('/api/isefix/apply', e.target);
  if ($('#ifRestore')) $('#ifRestore').onclick = e => act('/api/isefix/restore', e.target);
  $('#ifRefresh').onclick = () => renderIseFix();
}
$('#ifTest').onclick = async () => {
  const btn = $('#ifTest'), out = $('#ifTestResult');
  btn.disabled = true; out.innerHTML = '<div class="row"><span class="spin"></span> 正在用 fuse 编译并运行…</div>';
  try {
    const r = await api('/api/isefix/selftest', {});
    out.innerHTML = `<div class="if-big ${r.ok ? 'ok' : 'bad'}">${r.ok ? 'ISim 正常' : 'ISim 有问题'}</div>` +
      r.steps.map(x => `<div class="if-row"><span class="if-tag ${x.ok ? 'ac' : 'wa'}">${x.ok ? '通过' : '失败'}</span><div><b>${esc(x.name)}</b>${x.ok ? '' : `<pre class="code" style="margin-top:6px;max-height:160px;overflow:auto">${esc(x.detail)}</pre>`}</div></div>`).join('') +
      `<div class="hint-box" style="margin-top:8px">${esc(r.advice)}</div>`;
  } catch (e) { out.innerHTML = `<div class="err-box">${esc(e.message)}</div>`; }
  btn.disabled = false;
};


/* ---------------- 课程 MARS 用的 .class */
async function downloadFile(url, body, filename) {
  const opt = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  const r = await fetch(url, opt);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch (e) { /* 不是 JSON */ }
    throw new Error(msg);
  }
  const blob = await r.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
async function classCard(el, src) {
  // src：{problem: key}（题库里的题）或 {decl, name}（新指令出题页里还没保存的声明）
  el.innerHTML = '<div class="faint">正在生成 .class 信息…</div>';
  const get = kind => src.problem
    ? [`/api/class?problem=${encodeURIComponent(src.problem)}&kind=${kind}`, null]
    : ['/api/class', {decl: src.decl, name: src.name, kind}];
  let info;
  try { const [u, b] = get('info'); info = await api(u, b === null ? undefined : b); }
  catch (e) { el.innerHTML = `<div class="faint">${esc(e.message)}</div>`; return; }
  if (!info.ok) { el.innerHTML = `<div class="label-sm" style="margin-top:0">课程 MARS 用的 .class</div><div class="faint" style="font-size:12.5px">${esc(info.error)}</div>`; return; }
  const canClass = info.precompiled || info.javac;
  el.innerHTML = `${el.id === 'gClass' ? '' : '<div class="label-sm" style="margin-top:0">课程 MARS 用的 .class</div>'}
    <div class="faint" style="font-size:12.5px">导入课上发的 MARS 后，就能在汇编里直接写这条新指令，用 MARS 跑出标准轨迹。</div>
    <div class="class-meta"><span class="mono">${esc(info.template)}</span><span class="mono faint">${esc(info.encoding)}</span></div>
    <div class="row"><button class="btn sm primary" data-cls="class" ${canClass ? '' : 'disabled'}>下载 ${esc(info.name)}.class</button><button class="btn sm ghost" data-cls="java">Java 源码</button></div>
    ${info.warn ? `<div class="faint" style="font-size:12.5px;color:var(--warn,#b7791f)">${esc(info.warn)}</div>` : ''}
    ${canClass ? '' : '<div class="faint" style="font-size:12.5px">这台电脑没有 JDK（javac），暂时编译不了；装好 JDK 8 或更高版本后重启 CO Card。也可以先下载 Java 源码。</div>'}
    <details><summary class="faint" style="font-size:12.5px">怎么用</summary><div class="desc" style="font-size:12.5px;margin-top:6px">${esc(info.usage)}</div></details>`;
  el.querySelectorAll('[data-cls]').forEach(btn => btn.onclick = async () => {
    const kind = btn.dataset.cls, [u, b] = get(kind);
    btn.disabled = true;
    try { await downloadFile(u, b, `${info.name}.${kind}`); }
    catch (e) { toast(e.message, 7000); }
    btn.disabled = false;
  });
}
