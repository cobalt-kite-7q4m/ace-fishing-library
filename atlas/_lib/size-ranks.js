/* Per-fish length ranges. The provenance boundary is shown in the panel. */
(() => {
  'use strict';
  const dataURL = new URL('../size-ranks.json?v=20261028c', document.currentScript.src);
  let data = null, current = null, groups = [], active = 0, button, panel, loadError = false;
  const loading = fetch(dataURL).then(r => {
    if (!r.ok) throw new Error('length data HTTP ' + r.status);
    return r.json();
  }).then(d => { data = d; if (current) render(); }).catch(() => {
    loadError = true;
    if (button) button.textContent = '大小评级 · 数据未加载';
  });
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  function init() {
    if (button) return true;
    const hud = document.querySelector('.hud');
    if (!hud) return false;
    const style = el('style');
    style.textContent = `
      #sizeRankButton{pointer-events:auto;display:block;margin-top:8px;padding:5px 9px;
        font-size:11px;line-height:1.5;text-align:left;color:#c5d3e2;max-width:100%;
        border:1px solid #33435a;border-radius:7px;background:rgba(17,25,36,.9);cursor:pointer}
      #sizeRankButton:hover{border-color:#4cc2ff;color:#fff}
      #sizeRankPanel{z-index:9;bottom:60px;max-height:calc(100% - 100px);
        width:min(440px,calc(100% - 32px));box-sizing:border-box;color:#c8d2df}
      #sizeRankPanel .sr-body{padding:10px 12px;overflow-y:auto;max-height:calc(100vh - 250px)}
      #sizeRankPanel label{display:block;font-size:11px;color:#9aa9bc;margin-bottom:5px}
      #sizeRankPanel select{width:100%;padding:6px;color:#e7edf4;background:#1b2532;
        border:1px solid #354357;border-radius:5px;font-size:12px}
      #sizeRankPanel .sr-context{font-size:11px;color:#9aa9bc;line-height:1.65;overflow-wrap:anywhere;margin:7px 0}
      #sizeRankPanel table{width:100%;border-collapse:collapse;font-size:12px;font-variant-numeric:tabular-nums}
      #sizeRankPanel th,#sizeRankPanel td{padding:5px 8px;border-bottom:1px solid #263345;text-align:left}
      #sizeRankPanel th{font-weight:400;color:#9aa9bc;font-size:11px}
      #sizeRankPanel .sr-top{color:#f4c96d;background:rgba(215,174,75,.08)}
      #sizeRankPanel .sr-note{font-size:11px;color:#9aa9bc;line-height:1.7;margin:8px 0 0}
      #sizeRankPanel .sr-empty{padding:12px 0;font-size:12px;line-height:1.8;color:#c8d2df}
      #sizeRankPanel .sr-close{background:none;border:0;color:#c8d2df;cursor:pointer;font-size:18px}
      @media(max-width:700px){.hud{max-width:calc(100% - 36px)}
        #sizeRankButton{max-width:100%;font-size:10.5px}#sizeRankPanel{bottom:84px;max-height:calc(100% - 140px)}}`;
    document.head.appendChild(style);
    button = el('button', loadError ? '大小评级 · 数据未加载' : '大小评级 · 读取中…');
    button.id = 'sizeRankButton'; button.type = 'button';
    button.setAttribute('aria-expanded', 'false'); button.setAttribute('aria-controls', 'sizeRankPanel');
    hud.appendChild(button);
    panel = el('section', null, 'pop'); panel.id = 'sizeRankPanel';
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', '大小评级');
    document.getElementById('stage').appendChild(panel);
    button.onclick = () => {
      const open = !panel.classList.contains('on');
      document.getElementById('pop').classList.remove('on');
      panel.classList.toggle('on', open); button.setAttribute('aria-expanded', String(open));
      if (open) drawPanel();
    };
    document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });
    for (const id of ['sFreq', 'sSib', 'tabGrid']) {
      const target = document.getElementById(id); if (target) target.addEventListener('click', close);
    }
    return true;
  }
  function close() {
    if (panel) panel.classList.remove('on');
    if (button) button.setAttribute('aria-expanded', 'false');
  }
  function range(profile, index) {
    const u = profile.upperCm;
    return index === 0 ? '≤ ' + u[0] + ' cm' : u[index - 1] + ' < 长度 ≤ ' + u[index] + ' cm';
  }
  function context(g) {
    return [...new Set(g.apps.map(a => a[1] + (a[2] ? ' · ' + a[2] : '')))].join(' / ');
  }
  function render() {
    if (!data || !current || !init()) return;
    groups = [];
    const byProfile = new Map();
    for (const a of current.app || []) {
      const pi = data.fish[a[0]];
      if (pi == null) continue;
      let g = byProfile.get(pi);
      if (!g) { g = { profile: data.profiles[pi], apps: [] }; byProfile.set(pi, g); groups.push(g); }
      g.apps.push(a);
    }
    // Keep the model's principal identity first; never average gameplay variants.
    const primary = groups.findIndex(g => g.profile.status === 'valid' && g.apps.some(a => a[1] === current.kind));
    active = primary >= 0 ? primary : Math.max(0, groups.findIndex(g => g.profile.status === 'valid'));
    summary();
    if (panel.classList.contains('on')) drawPanel();
  }
  function summary() {
    const g = groups[active];
    button.textContent = g && g.profile.status === 'valid'
      ? 'SSS 参考 · ' + range(g.profile, 6) + '  ›'
      : '大小评级 · 暂无有效长度数据  ›';
    button.title = '查看 D–SSS 长度区间与适用玩法（旧版字段映射）';
  }
  function drawPanel() {
    panel.replaceChildren();
    const header = el('div', null, 'ph');
    header.append(el('b', '大小评级 · D–SSS 参考'));
    const x = el('button', '×', 'sr-close'); x.type = 'button'; x.setAttribute('aria-label', '关闭大小评级');
    x.onclick = () => { close(); button.focus(); }; header.append(x); panel.append(header);
    const body = el('div', null, 'sr-body'); panel.append(body);
    if (!data) { body.append(el('p', '长度数据未加载，请刷新页面重试。', 'sr-empty')); return; }
    body.append(el('p', '区间按旧版游戏代码解读，当前版本待复核。', 'sr-note'));
    if (groups.length > 1) {
      const label = el('label', '适用记录'); label.htmlFor = 'sizeRankProfile'; body.append(label);
      const select = el('select'); select.id = 'sizeRankProfile';
      groups.forEach((g, i) => {
        const status = g.profile.status === 'valid' ? '' : g.profile.status === 'zero' ? '（长度未配置）' : '（数据异常）';
        const option = el('option', context(g) + status); option.value = String(i); select.append(option);
      });
      select.value = String(active); select.onchange = () => { active = Number(select.value); summary(); drawDetails(body); };
      body.append(select);
    }
    drawDetails(body);
  }
  function drawDetails(body) {
    const previous = body.querySelector('.sr-details'); if (previous) previous.remove();
    const details = el('div', null, 'sr-details'); body.append(details);
    const g = groups[active];
    if (g) {
      details.append(el('div', context(g), 'sr-context'));
      const ids = el('details', null, 'sr-context');
      ids.append(el('summary', '适用编号 · ' + g.apps.length + ' 条'));
      ids.append(el('div', g.apps.map(a => a[0]).join('、'))); details.append(ids);
    }
    if (g && g.profile.status === 'valid') {
      const table = el('table'); table.setAttribute('aria-label', '鱼长度评级区间');
      const head = el('thead'), tr = el('tr'); tr.append(el('th', '大小评级'), el('th', '长度（厘米）')); head.append(tr); table.append(head);
      const tbody = el('tbody');
      data.grades.forEach((grade, i) => {
        const row = el('tr', null, i === 6 ? 'sr-top' : '');
        row.append(el('td', grade + ' / ' + data.numerals[i]), el('td', range(g.profile, i))); tbody.append(row);
      });
      for (const grade of ['R', 'SR', 'SSR']) {
        const row = el('tr'); row.append(el('td', grade), el('td', '长度区间待核实')); tbody.append(row);
      }
      table.append(tbody); details.append(table);
      details.append(el('p', '边界值归较小档；D 档下限未确认。此表不表示各档鱼的出现概率。', 'sr-note'));
    } else {
      details.append(el('p', g && g.profile.status === 'invalid'
        ? '这组原始长度阈值顺序异常，暂不计算区间。'
        : '这组记录没有配置有效长度阈值，暂不填写大小评级。', 'sr-empty'));
    }
    details.append(el('p', '长度取自已取得的游戏资源快照；D–SSS 的字段含义及边界按旧版游戏代码解读，当前客户端逻辑仍待复核。', 'sr-note'));
    details.append(el('p', '表中另有 SSSR 名称，其当前启用情况及长度规则待核实。', 'sr-note'));
    details.append(el('p', '世界纪录：尚未取得可核实的榜单数据。地区 Boss 纪录已改为赛季制，需附赛季和查询日期。', 'sr-note'));
    const source = el('a', '官方世界纪录赛制说明（版本记录）', 'sr-note');
    source.href = 'https://apps.apple.com/us/app/ace-fishing-wild-catch/id694972182';
    source.target = '_blank'; source.rel = 'noopener noreferrer'; details.append(source);
  }
  window.__ACSizeRanks = { select(r) { current = r; init(); close(); if (data) render(); else void loading; } };
})();
