/* ==========================================================================
   幻境装备台 · M3 前端交互（纯原生 JS，无框架、无构建、无依赖）
   原则：
     - 页面不连数据库，所有业务数字都来自 /api/* 的响应（见右下「接口调用流水」）
     - 战力/金币/库存/version 一律用后端返回值渲染，前端只做格式化与动画
     - 所有来自接口的字符串都经 esc() 转义后再进 innerHTML
   ========================================================================== */
(function () {
  'use strict';

  // ---------- 与后端/数据模型一致的常量（只做展示映射，不参与业务计算） ----------
  const CLASS_CN = { warrior: '战士', mage: '法师', rogue: '刺客' };
  const CLASS_GLYPH = { warrior: '战', mage: '法', rogue: '刺' };
  const SLOT_CN = { weapon: '武器', armor: '护甲', helm: '头盔', boots: '战靴', ring: '戒指' };
  const SLOT_GLYPH = { weapon: '武', armor: '甲', helm: '盔', boots: '靴', ring: '戒' };
  const SLOT_ORDER = ['weapon', 'armor', 'helm', 'boots', 'ring'];
  const AFFIX_META = {
    crit: { label: '暴击', pct: true },
    haste: { label: '急速', pct: true },
    int: { label: '智力' },
    str: { label: '力量' },
    agi: { label: '敏捷' },
    atk: { label: '攻击' },
    def: { label: '防御' },
    hp: { label: '生命' },
  };
  const ACTION_CN = { enhance: '强化', settle: '结算', discard: '删除', battle: '战斗', equip: '装备' };
  const ERROR_HINT = {
    VERSION_CONFLICT: '乐观锁冲突：你手上的 version 已过期（另一个窗口 / 另一条写入先成功了）。重新读取面板拿到最新 version 再试。',
    GOLD_NOT_ENOUGH: '金币不足：换一个更便宜的模板，或换一个金币充足的角色（比如 小七 / 冰痕）。',
    INVENTORY_FULL: '背包已满 24 格：先点装备卡片上的「删除」腾一格（删装备会掉战力），再结算；或切到没满的角色。',
    ITEM_NOT_FOUND: '装备 / 模板不存在：背包里没有这个 instance_id，或模板 id 不存在（MOCK 重启进程会复位）。',
    CHAR_NOT_FOUND: '角色不存在：换一个角色名再试。',
    BAD_PARAM: '参数不合法（例如 delta 超出 -10..10 / delta 为 0、模板与角色职业不匹配、version 为负）。',
    NOT_FOUND: '接口路径不存在：检查请求路径与网关路由（契约 v1.1 共 6 个接口）。',
    INTERNAL: '后端内部错误：看 web/server.py 终端里的 [ERROR] 日志。',
    NETWORK: '连不上网关：确认 web/server.py 还在运行、地址与端口（默认 8080）正确。',
  };
  const MAX_INV = 24;        // 背包 24 格上限（数据模型 §2）
  const DISCARD_ARM_MS = 4000; // 「删除」两段式确认：点了第一次后多少毫秒内再点才真删
  const POWER_SCALE = 10000; // 战力条满格参考值（只影响条的长度，不影响数字）

  // ---------- 小工具 ----------
  const $ = (sel, root) => (root || document).querySelector(sel);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
  const fmtNum = (n) => Number(n == null ? 0 : n).toLocaleString('en-US');
  const fmt1 = (n) => Number(n == null ? 0 : n).toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const fmtTime = (iso) => {
    const s = String(iso || '');
    return s.length >= 16 ? s.slice(5, 10) + ' ' + s.slice(11, 16) : s;
  };
  const statusClass = (st) => (st >= 200 && st < 300 ? '2xx' : st >= 400 && st < 500 ? '4xx' : st >= 500 ? '5xx' : '0');
  const decodePath = (p) => { try { return decodeURIComponent(p); } catch (e) { return p; } };

  // ---------- 状态 ----------
  const state = {
    mode: 'loading',
    health: null,
    name: '影歌',
    char: null,
    loading: false,
    slotFilter: 'all',
    logLimit: 50,
    apiLog: [],
    settleTemplate: null,
    settleBusy: false,
    pendingPowerFrom: null,
    highlightIid: null,
    highlightAt: 0,
    discardBusy: false,      // 删除请求进行中
    discardArmedIid: null,   // 「删除」两段式确认：当前待确认的 instance_id
    discardArmedAt: 0,
    discardTimer: null,
  };

  // ==========================================================================
  // 统一的 fetch 封装：计时 + 记录到「接口调用流水」
  // ==========================================================================
  async function api(method, path, body) {
    const t0 = performance.now();
    const opts = { method: method, headers: { 'Accept': 'application/json' } };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    let status = 0;
    let payload = null;
    try {
      const res = await fetch(path, opts);
      status = res.status;
      const text = await res.text();
      try {
        payload = text ? JSON.parse(text) : null;
      } catch (e) {
        payload = { ok: false, code: 'INTERNAL', msg: '响应不是合法 JSON（HTTP ' + status + '）' };
      }
    } catch (err) {
      payload = { ok: false, code: 'NETWORK', msg: '无法连接网关：' + (err && err.message ? err.message : err) };
    }
    const ms = Math.max(0, Math.round(performance.now() - t0));
    state.apiLog.unshift({ method: method, path: path, status: status, ms: ms });
    if (state.apiLog.length > 16) state.apiLog.length = 16;
    renderApiLog();
    return { status: status, payload: payload, ms: ms };
  }

  function renderApiLog() {
    const root = $('#api-log-list');
    if (!root) return;
    if (!state.apiLog.length) {
      root.innerHTML = '<li class="api-empty">还没有接口调用记录。</li>';
      return;
    }
    root.innerHTML = state.apiLog.map((r) => {
      const stCls = r.status ? 's-' + statusClass(r.status) : 's-0';
      const mCls = r.method === 'POST' ? 'm-POST' : 'm-GET';
      const shownPath = decodePath(r.path);
      return '<li class="api-row">' +
        '<span class="m ' + mCls + '">' + esc(r.method) + '</span>' +
        '<span class="api-path" title="' + esc(shownPath) + '">' + esc(shownPath) + '</span>' +
        '<span class="api-status ' + stCls + '">' + (r.status || 'ERR') + '</span>' +
        '<span class="api-ms">' + r.ms + 'ms</span>' +
        '</li>';
    }).join('');
  }

  // ==========================================================================
  // Toast
  // ==========================================================================
  function toast(type, title, msg) {
    const root = $('#toast-root');
    if (!root) return;
    while (root.children.length >= 4) root.removeChild(root.firstElementChild);
    const el = document.createElement('div');
    el.className = 'toast ' + (type || 'info');
    el.innerHTML = '<span class="t-title">' + esc(title) + '</span>' +
      (msg ? '<span class="t-msg">' + esc(msg) + '</span>' : '');
    root.appendChild(el);
    setTimeout(() => {
      el.classList.add('out');
      setTimeout(() => el.remove(), 260);
    }, 3600);
  }

  // ==========================================================================
  // 数据源状态（/api/health：演示台自检接口，不属契约六接口）
  // ==========================================================================
  async function loadHealth() {
    const badge = $('#mode-badge');
    const text = $('#mode-text');
    const banner = $('#mock-banner');
    const btext = $('#banner-text');
    const r = await api('GET', '/api/health');
    const data = r.payload && r.payload.ok ? r.payload.data : null;
    badge.classList.remove('mode-loading', 'mode-mock', 'mode-live');
    if (!data) {
      badge.classList.add('mode-mock');
      text.textContent = '网关异常';
      banner.classList.remove('hidden');
      btext.textContent = (r.payload && r.payload.msg) || '无法读取 /api/health，请确认 web/server.py 正在运行。';
      return;
    }
    state.health = data;
    state.mode = data.mode;
    if (data.mock) {
      badge.classList.add('mode-mock');
      text.textContent = data.mode === 'mock' ? 'MOCK 演示数据' : 'MOCK · 自动降级';
      banner.classList.remove('hidden');
      if (data.mode === 'mock') {
        btext.innerHTML = '当前是 <b>MOCK 演示数据</b>（不连 MongoDB，启动时带了 <code>--mock</code> / <code>MOCK=1</code>）：' +
          '数据取自 <code>data/gen_chars.py</code> 的真实输出，影歌 = 法师 / Lv47 / 12800 金 / 12 件 / 战力 7308 / version 12，与库内一致。' +
          '去掉启动参数并接入 <code>server/api_query.py</code> 后自动切到真实 MongoDB。';
      } else {
        btext.innerHTML = '未探测到真实后端，已自动降级为 <b>MOCK 演示数据</b>：' + esc(data.reason || 'server/api_query.py 尚未就绪') +
          '。这是降级提示，不是真实库数据。';
      }
    } else {
      badge.classList.add('mode-live');
      text.textContent = '实时数据 · MongoDB';
      banner.classList.add('hidden');
    }
  }

  // ==========================================================================
  // 角色面板（F1）
  // ==========================================================================
  function renderHeroSkeleton() {
    $('#hero-root').innerHTML =
      '<div class="hero-skeleton">' +
      '<div class="sk sk-avatar"></div>' +
      '<div class="sk-lines"><div class="sk sk-line w40"></div><div class="sk sk-line w60"></div></div>' +
      '<div class="sk sk-power"></div>' +
      '</div>';
  }

  function renderHeroError(name, status, payload) {
    const code = (payload && payload.code) || 'ERROR';
    const msg = (payload && payload.msg) || ('HTTP ' + status);
    let tip = '';
    if (code === 'CHAR_NOT_FOUND') tip = '试试快捷里的 影歌 / 阿-木 / 小七 / 冰痕（阿-木 名字带连字符，专门用来测路由与 URL 编码）。';
    else if (code === 'NETWORK') tip = '确认 web/server.py 正在运行，且端口是 8080。';
    $('#hero-root').innerHTML =
      '<div class="hero-error">' +
      '<div class="err-badge" aria-hidden="true">!</div>' +
      '<div class="err-info">' +
      '<div class="err-head">读取角色「' + esc(name) + '」失败 <span class="err-code">' + (status || 'ERR') + ' · ' + esc(code) + '</span></div>' +
      '<div class="err-msg">' + esc(msg) + '</div>' +
      (tip ? '<div class="err-tip">' + esc(tip) + '</div>' : '') +
      '</div>' +
      '<button type="button" class="btn btn-ghost" data-act="retry-panel" data-char="' + esc(name) + '">重试</button>' +
      '</div>';
  }

  function renderHero() {
    const c = state.char;
    if (!c) return;
    const cls = CLASS_CN[c.class] ? c.class : 'warrior';
    const stats = c.stats || { attack: 0, defense: 0, power: 0 };
    const power = Number(stats.power) || 0;
    const pct = Math.max(3, Math.min(100, (power / POWER_SCALE) * 100));
    const invCount = Array.isArray(c.inventory) ? c.inventory.length : 0;
    const from = state.pendingPowerFrom;
    state.pendingPowerFrom = null;

    $('#hero-root').innerHTML =
      '<div class="hero-main">' +
        '<div class="avatar avatar-' + cls + '" aria-hidden="true">' + (CLASS_GLYPH[cls] || '?') + '</div>' +
        '<div class="identity">' +
          '<div class="name-row">' +
            '<h2>' + esc(c.name) + '</h2>' +
            '<span class="class-pill class-' + cls + '">' + (CLASS_CN[c.class] || esc(c.class)) + ' · ' + esc(c.class) + '</span>' +
            '<span class="lv">Lv.' + esc(c.level) + '</span>' +
          '</div>' +
          '<div class="id-row">' +
            '<span>player_id <b>' + esc(c.player_id) + '</b></span><span class="sep"></span>' +
            '<span>version <b>' + esc(c.version) + '</b></span><span class="sep"></span>' +
            '<span>updated_at <b>' + esc(fmtTime(c.updated_at)) + '</b></span>' +
          '</div>' +
        '</div>' +
        '<div class="power-block">' +
          '<div class="power-label">战力 POWER <em>后端聚合 · F3</em></div>' +
          '<div class="power-number-row">' +
            '<span id="power-value" class="power-value">' + fmtNum(power) + '</span>' +
            '<span id="power-delta" class="power-delta"></span>' +
          '</div>' +
          '<div class="power-bar" role="img" aria-label="战力条：' + fmtNum(power) + ' / ' + fmtNum(POWER_SCALE) + '">' +
            '<div id="power-fill" class="power-fill"></div>' +
          '</div>' +
          '<div class="power-note">刻度 0 – ' + fmtNum(POWER_SCALE) + '（仅条长参考）</div>' +
        '</div>' +
      '</div>' +
      '<div class="hero-stats">' +
        '<div class="stat stat-gold"><span>金币 GOLD</span><b id="stat-gold">' + fmtNum(c.gold) + '</b></div>' +
        '<div class="stat"><span>攻击 ATTACK</span><b id="stat-atk">' + fmtNum(stats.attack) + '</b></div>' +
        '<div class="stat"><span>防御 DEFENSE</span><b id="stat-def">' + fmtNum(stats.defense) + '</b></div>' +
        '<div class="stat stat-cap"><span>背包容量</span><b class="' + (invCount >= MAX_INV ? 'is-full' : '') + '">' + invCount + ' / ' + MAX_INV + '</b></div>' +
      '</div>';

    const fill = $('#power-fill');
    if (fill) requestAnimationFrame(() => { fill.style.width = pct.toFixed(1) + '%'; });

    if (from != null && from !== power) {
      animateNumber($('#power-value'), from, power, 720);
      const d = power - from;
      const deltaEl = $('#power-delta');
      if (deltaEl) {
        deltaEl.textContent = (d > 0 ? '+' : '−') + fmtNum(Math.abs(d));
        if (d < 0) deltaEl.classList.add('neg');
        deltaEl.classList.add('show');
        setTimeout(() => deltaEl.classList.remove('show'), 2600);
      }
    }
  }

  function animateNumber(el, from, to, ms) {
    if (!el) return;
    const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce || ms <= 0) { el.textContent = fmtNum(to); return; }
    const t0 = performance.now();
    function step(t) {
      const p = Math.min(1, (t - t0) / ms);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmtNum(Math.round(from + (to - from) * eased));
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  // ==========================================================================
  // 装备清单 + 强化（F2）
  // ==========================================================================
  function affixPill(a) {
    const meta = AFFIX_META[a.key] || { label: a.key };
    let val;
    if (meta.pct) val = '+' + Math.round((Number(a.value) || 0) * 100) + '%';
    else {
      const n = Number(a.value) || 0;
      val = '+' + (Number.isInteger(n) ? String(n) : n.toFixed(1));
    }
    return '<span class="affix"><i>' + esc(meta.label) + '</i><em>' + esc(val) + '</em></span>';
  }

  function renderInventory() {
    const c = state.char;
    const root = $('#inv-root');
    const meta = $('#inv-count');
    if (!c) { root.innerHTML = ''; meta.textContent = '—'; return; }
    const inv = Array.isArray(c.inventory) ? c.inventory : [];
    const filter = state.slotFilter;
    const shown = filter === 'all' ? inv : inv.filter((it) => it.slot === filter);
    meta.innerHTML = '共 <b>' + inv.length + '</b> 件' + (filter !== 'all' ? ' · 当前显示 ' + shown.length + ' 件' : '') + ' · 上限 ' + MAX_INV;

    if (!inv.length) {
      root.innerHTML = '<div class="empty-state">这个角色的背包是空的（0 件装备）。</div>';
      return;
    }
    if (!shown.length) {
      root.innerHTML = '<div class="empty-state">「' + esc(SLOT_CN[filter] || filter) + '」槽位没有装备，点「全部」查看 ' + inv.length + ' 件。</div>';
      return;
    }
    const now = Date.now();
    const hi = state.highlightIid && now - state.highlightAt < 2200 ? state.highlightIid : null;
    const busy = (state.loading || state.discardBusy) ? ' disabled' : '';
    const armedIid = state.discardArmedIid && now - state.discardArmedAt < DISCARD_ARM_MS ? state.discardArmedIid : null;

    root.innerHTML = shown.map((it) => {
      const dur = Math.max(0, Math.min(100, Number(it.durability) || 0));
      const durCls = dur <= 0 ? 'dur-zero' : dur >= 60 ? 'dur-high' : dur >= 25 ? 'dur-mid' : 'dur-low';
      const affixes = Array.isArray(it.affixes) ? it.affixes : [];
      const affixHtml = affixes.length
        ? affixes.map(affixPill).join('')
        : '<span class="affix affix-empty">0 条词条 · 多态字段</span>';
      const enh = Number(it.enhance) || 0;
      const iid = esc(it.instance_id);
      return (
        '<article class="item' + (hi === it.instance_id ? ' is-updated' : '') + '" data-iid="' + iid + '">' +
          '<div class="item-top">' +
            '<div class="item-name-row">' +
              '<span class="slot-badge" title="' + esc(SLOT_CN[it.slot] || it.slot) + '">' + (SLOT_GLYPH[it.slot] || '装') + '</span>' +
              '<h3 title="' + esc(it.name) + '">' + esc(it.name) + '</h3>' +
            '</div>' +
            '<span class="enhance-pill' + (enh >= 7 ? ' enhance-hi' : '') + '" title="强化等级 enhance">+' + enh + '</span>' +
          '</div>' +
          '<div class="item-sub">' +
            '<span class="slot-tag">' + esc(SLOT_CN[it.slot] || it.slot) + '</span>' +
            '<span class="iid">' + iid + '</span>' +
            '<span class="tpl" title="template_id：' + esc(it.template_id) + '">' + esc(it.template_id) + '</span>' +
          '</div>' +
          '<div class="dur-row">' +
            '<div class="dur-head"><span>耐久 durability</span><span><b>' + dur + '</b><span class="dur-total"> / 100</span></span></div>' +
            '<div class="dur-bar" role="img" aria-label="耐久 ' + dur + ' / 100"><div class="dur-fill ' + durCls + '" style="width:' + dur + '%"></div></div>' +
          '</div>' +
          '<div class="affix-row">' + affixHtml + '</div>' +
          '<div class="item-actions">' +
            '<div class="dur-btns" role="group" aria-label="改耐久 delta">' +
              '<button type="button" class="du-btn" data-act="enhance" data-iid="' + iid + '" data-delta="-5" title="delta = -5"' + busy + '>−5</button>' +
              '<button type="button" class="du-btn" data-act="enhance" data-iid="' + iid + '" data-delta="-1" title="delta = -1"' + busy + '>−1</button>' +
              '<button type="button" class="du-btn" data-act="enhance" data-iid="' + iid + '" data-delta="1" title="delta = +1"' + busy + '>+1</button>' +
              '<button type="button" class="du-btn" data-act="enhance" data-iid="' + iid + '" data-delta="5" title="delta = +5"' + busy + '>+5</button>' +
            '</div>' +
            '<button type="button" class="del-btn' + (armedIid === it.instance_id ? ' is-armed' : '') + '" data-act="discard" data-iid="' + iid + '" ' +
              'title="删除这件装备：POST /api/char/' + esc(state.name) + '/discard（$pull inventory，会掉战力）"' + busy + '>' +
              (armedIid === it.instance_id ? '确认删除？' : '删除') + '</button>' +
          '</div>' +
        '</article>'
      );
    }).join('');
  }

  async function doEnhance(instanceId, delta, btn) {
    if (!state.char) return;
    const item = (state.char.inventory || []).find((it) => it.instance_id === instanceId);
    if (!item) return;
    const oldDur = Number(item.durability) || 0;
    const versionBefore = state.char.version;
    const card = btn ? btn.closest('.item') : null;
    if (card) card.querySelectorAll('.du-btn').forEach((b) => { b.disabled = true; });

    const r = await api('POST', '/api/char/' + encodeURIComponent(state.name) + '/enhance',
      { instance_id: instanceId, delta: delta });

    if (r.payload && r.payload.ok && r.payload.data) {
      const d = r.payload.data;
      state.highlightIid = instanceId;
      state.highlightAt = Date.now();
      await loadPanel(state.name, { silent: true }); // 重读面板：同步 durability / version / 日志
      const vNow = d.version != null ? d.version : (state.char ? state.char.version : versionBefore);
      toast('ok', item.name + ' 耐久 ' + oldDur + ' → ' + d.durability,
        'arrayFilters 按 instance_id 命中 ' + instanceId + '；战力 ' + fmtNum(d.power) + ' 不变；version ' +
        versionBefore + ' → ' + vNow + '（v1.1 响应带回 version，面板已重读）');
    } else {
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || ('HTTP ' + r.status);
      toast('err', '强化失败' + (code !== 'ERROR' ? ' · ' + code : ''), msg);
      if (card) card.querySelectorAll('.du-btn').forEach((b) => { b.disabled = false; });
      if (code === 'CHAR_NOT_FOUND' || code === 'ITEM_NOT_FOUND') loadPanel(state.name, { silent: true });
    }
  }

  // ==========================================================================
  // 删除一件装备（契约 v1.1 新增 discard）
  // ==========================================================================
  function clearDiscardArm(render) {
    if (state.discardTimer) { clearTimeout(state.discardTimer); state.discardTimer = null; }
    const had = state.discardArmedIid;
    state.discardArmedIid = null;
    state.discardArmedAt = 0;
    if (had && render) renderInventory();
  }

  function onDiscardClick(instanceId) {
    if (!state.char || state.loading || state.discardBusy) return;
    const now = Date.now();
    if (state.discardArmedIid === instanceId && now - state.discardArmedAt < DISCARD_ARM_MS) {
      clearDiscardArm(false);
      doDiscard(instanceId);
      return;
    }
    // 第一下只“上膛”，不删；4 秒内再点同一件才真正发 DELETE 请求
    state.discardArmedIid = instanceId;
    state.discardArmedAt = now;
    if (state.discardTimer) clearTimeout(state.discardTimer);
    state.discardTimer = setTimeout(function () {
      state.discardTimer = null;
      if (state.discardArmedIid === instanceId) {
        state.discardArmedIid = null;
        state.discardArmedAt = 0;
        renderInventory();
      }
    }, DISCARD_ARM_MS);
    renderInventory();
  }

  async function doDiscard(instanceId) {
    const c = state.char;
    if (!c || state.loading || state.discardBusy) return;
    const item = (c.inventory || []).find((it) => it.instance_id === instanceId);
    if (!item) return;
    const name = state.name;
    const version = c.version;
    const prevPower = Number(c.stats && c.stats.power) || 0;
    state.discardBusy = true;
    renderInventory(); // 全部按钮先禁用

    const r = await api('POST', '/api/char/' + encodeURIComponent(name) + '/discard',
      { instance_id: instanceId, version: version });
    state.discardBusy = false;

    if (r.payload && r.payload.ok && r.payload.data) {
      const d = r.payload.data;
      clearDiscardArm(false);
      await loadPanel(name, { silent: true }); // 重读面板：库存 -1、战力 / version 同步、日志新增
      const diff = Number(d.power) - prevPower;
      toast('ok', '已删除 ' + item.name + '（' + instanceId + '）',
        '$pull 摘掉该实例并重算 stats：战力 ' + fmtNum(prevPower) + ' → ' + fmtNum(d.power) +
        '（' + (diff >= 0 ? '+' : '−') + fmtNum(Math.abs(diff)) + '）· 库存 ' + d.inventory_count +
        ' 件 · version ' + version + ' → ' + d.version);
    } else {
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || ('HTTP ' + r.status);
      toast('err', '删除失败' + (code !== 'ERROR' ? ' · ' + code : ''), msg);
      renderInventory();
      if (code === 'ITEM_NOT_FOUND' || code === 'CHAR_NOT_FOUND') loadPanel(name, { silent: true });
    }
  }

  // ==========================================================================
  // 副本结算（F5 + F6）
  // ==========================================================================
  function compatibleTemplates(char) {
    const all = Array.isArray(window.ITEM_TEMPLATES) ? window.ITEM_TEMPLATES : [];
    const list = all.filter((t) => t.class_tag === char.class || t.class_tag === 'any');
    const slotIdx = (s) => { const i = SLOT_ORDER.indexOf(s); return i < 0 ? 99 : i; };
    return list.slice().sort((a, b) => (slotIdx(a.slot) - slotIdx(b.slot)) || (a.price - b.price) || a.template_id.localeCompare(b.template_id));
  }

  function pickDefaultTemplate(char, list) {
    if (char.class === 'mage') {
      const star = list.find((t) => t.template_id === 'T_MAGE_WEAPON_03');
      if (star) return star; // 契约 §2.3 示例：星辉权杖 2600 金 / 基础战力 386
    }
    const weapons = list.filter((t) => t.slot === 'weapon');
    return weapons.length ? weapons[weapons.length - 1] : list[0];
  }

  function clearSettlePanel(kind) {
    const root = $('#settle-root');
    if (kind === 'loading') {
      root.innerHTML = '<div class="sk sk-line w60" style="margin-bottom:10px"></div><div class="sk sk-line w100"></div>';
    } else {
      root.innerHTML = '<div class="empty-state">先读取角色面板，再来选结算模板。</div>';
    }
    setSettleButtonsDisabled(true);
    state.settleTemplate = null;
  }

  function setSettleButtonsDisabled(disabled) {
    const bs = $('#btn-settle');
    const bc = $('#btn-concurrent');
    if (bs) bs.disabled = disabled;
    if (bc) bc.disabled = disabled;
  }

  function renderSettlePanel() {
    const c = state.char;
    const root = $('#settle-root');
    if (!c) return;
    const list = compatibleTemplates(c);
    if (!list.length) {
      root.innerHTML = '<div class="empty-state">静态模板目录里没有与该职业匹配的模板（检查 catalog.js）。</div>';
      setSettleButtonsDisabled(true);
      return;
    }
    if (!list.some((t) => t.template_id === state.settleTemplate)) {
      state.settleTemplate = pickDefaultTemplate(c, list).template_id;
    }
    const tpl = list.find((t) => t.template_id === state.settleTemplate) || list[0];

    let opts = '';
    SLOT_ORDER.forEach((slot) => {
      const group = list.filter((t) => t.slot === slot);
      if (!group.length) return;
      opts += '<optgroup label="' + esc(SLOT_CN[slot] || slot) + '">';
      group.forEach((t) => {
        opts += '<option value="' + esc(t.template_id) + '"' + (t.template_id === tpl.template_id ? ' selected' : '') + '>' +
          esc(t.name) + ' · ' + t.price + ' 金 · 基础战力 +' + t.base_power + '</option>';
      });
      opts += '</optgroup>';
    });

    const goldAfter = (Number(c.gold) || 0) - tpl.price;
    const powerAfter = (Number(c.stats && c.stats.power) || 0) + tpl.base_power;
    root.innerHTML =
      '<select id="settle-template" class="settle-select" aria-label="选择结算模板">' + opts + '</select>' +
      '<div class="sel-meta">template_id <b>' + esc(tpl.template_id) + '</b> · 槽位 ' + esc(SLOT_CN[tpl.slot] || tpl.slot) + '</div>' +
      '<div class="pv-grid">' +
        '<div class="pv"><span>花费 GOLD</span><b>−' + fmtNum(tpl.price) + '</b></div>' +
        '<div class="pv"><span>战力加成</span><b class="plus">+' + fmtNum(tpl.base_power) + '</b></div>' +
        '<div class="pv"><span>结算后战力</span><b class="' + (goldAfter < 0 ? 'warn' : 'plus') + '">' + fmtNum(powerAfter) + '</b></div>' +
      '</div>' +
      '<div class="ver-line">' +
        '<span>当前 <b>version ' + esc(c.version) + '</b>' + (goldAfter < 0 ? ' · <span class="warn-txt">金币不足，预计 409</span>' : '') + '</span>' +
        '<span>预计金币 <b>' + fmtNum(goldAfter) + '</b></span>' +
      '</div>';

    const sel = $('#settle-template');
    if (sel) {
      sel.addEventListener('change', (e) => {
        state.settleTemplate = e.target.value;
        renderSettlePanel(); // 重画预览（不影响后端；最终数字以接口响应为准）
        const again = $('#settle-template');
        if (again) again.focus();
      });
    }
    setSettleButtonsDisabled(state.settleBusy || state.loading);
  }

  function renderSettleResult(spec) {
    const root = $('#result-root');
    if (!root) return;

    if (spec.kind === 'single') {
      const payload = spec.payload;
      const status = spec.status || 0;
      if (payload && payload.ok && payload.data) {
        const d = payload.data;
        const delta = Number(d.power) - Number(spec.prevPower);
        root.innerHTML =
          '<div class="result ok">' +
            '<div class="result-head">结算成功 <span class="status-pill st-2xx">' + status + ' OK</span></div>' +
            '<div class="result-body">' +
              '<div class="res-kv">' +
                '<span>gold <b>' + fmtNum(d.gold) + '</b></span>' +
                '<span>power <b>' + fmtNum(d.power) + '</b> <b class="up">(' + (delta >= 0 ? '+' : '−') + fmtNum(Math.abs(delta)) + ')</b></span>' +
                '<span>inventory_count <b>' + esc(d.inventory_count) + '</b></span>' +
                '<span>version <b>' + esc(spec.version) + ' → ' + esc(d.version) + '</b></span>' +
              '</div>' +
              '<div class="res-hint">模板 ' + esc(spec.tplId) + '：面板已自动重读，金币 / 战力 / 新装备都以后端返回为准。</div>' +
            '</div>' +
          '</div>';
      } else {
        const code = (payload && payload.code) || 'ERROR';
        const msg = (payload && payload.msg) || '未知错误';
        const hint = ERROR_HINT[code] || '';
        root.innerHTML =
          '<div class="result err">' +
            '<div class="result-head">结算失败 <span class="status-pill st-' + (status ? statusClass(status) : '0') + '">' +
              (status || 'ERR') + '</span> <span class="code-chip">' + esc(code) + '</span></div>' +
            '<div class="result-body">' + esc(msg) +
              (hint ? '<div class="res-hint">' + esc(hint) +
                (code === 'VERSION_CONFLICT' ? ' <button type="button" class="link-btn" data-act="reload-panel">重新读取面板</button>' : '') +
                '</div>' : '') +
            '</div>' +
          '</div>';
      }
      return;
    }

    // 并发模拟 ×2：同 version 同时发两次
    const results = spec.results || [];
    const okN = results.filter((r) => r.payload && r.payload.ok).length;
    const lines = results.map((r, i) => {
      const label = i === 0 ? '请求 A' : '请求 B';
      const st = r.status || 0;
      if (r.payload && r.payload.ok && r.payload.data) {
        const d = r.payload.data;
        return '<div class="res-line"><span class="who">' + label + '</span>' +
          '<span class="status-pill st-2xx">' + st + ' OK</span>' +
          '<span>gold <b>' + fmtNum(d.gold) + '</b> · power <b>' + fmtNum(d.power) + '</b> · 库存 <b>' + esc(d.inventory_count) +
          '</b> 件 · version <b>' + esc(spec.version) + ' → ' + esc(d.version) + '</b></span></div>';
      }
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || '未知错误';
      return '<div class="res-line"><span class="who">' + label + '</span>' +
        '<span class="status-pill st-' + (st ? statusClass(st) : '0') + '">' + (st || 'ERR') + '</span>' +
        '<span class="code-chip">' + esc(code) + '</span>' +
        '<span>' + esc(msg) + '</span></div>';
    }).join('');
    const good = okN === 1 && results.length === 2;
    const headPill = '<span class="status-pill ' + (good ? 'st-2xx' : 'st-4xx') + '">' + okN + ' 成功 · ' + (results.length - okN) + ' 冲突</span>';
    root.innerHTML =
      '<div class="result ' + (good ? 'ok' : 'err') + '">' +
        '<div class="result-head">并发结算 ×2 ' + headPill + '</div>' +
        '<div class="result-body">' +
          '<div class="res-pair">' + lines + '</div>' +
          '<div class="res-hint">两次请求带同一个 version=' + esc(spec.version) + '：单文档条件更新是原子的，只有一个命中 version 条件，另一个明确 409。' +
            (good ? '' : ' （若两个都成功或两个都失败，请检查后端实现。）') + '</div>' +
        '</div>' +
      '</div>';
  }

  async function doSettle() {
    const c = state.char;
    if (!c || state.settleBusy) return;
    const tplId = state.settleTemplate;
    if (!tplId) return;
    const name = state.name;
    const version = c.version;
    const prevPower = Number(c.stats && c.stats.power) || 0;
    state.settleBusy = true;
    setSettleButtonsDisabled(true);

    const r = await api('POST', '/api/char/' + encodeURIComponent(name) + '/settle',
      { instance_id: tplId, version: version });
    renderSettleResult({ kind: 'single', status: r.status, payload: r.payload, tplId: tplId, version: version, prevPower: prevPower });

    if (r.payload && r.payload.ok && r.payload.data) {
      const d = r.payload.data;
      state.pendingPowerFrom = prevPower;
      await loadPanel(name, { silent: true });
      const inv = (state.char && state.char.inventory) || [];
      if (inv.length) {
        state.highlightIid = inv[inv.length - 1].instance_id;
        state.highlightAt = Date.now();
        renderInventory();
      }
      toast('ok', '结算成功：+' + fmtNum(Number(d.power) - prevPower) + ' 战力',
        '金币 ' + fmtNum(d.gold) + ' · 库存 ' + d.inventory_count + ' 件 · version ' + version + ' → ' + d.version);
    } else {
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || ('HTTP ' + r.status);
      toast('err', '结算失败 · ' + code, msg);
    }
    state.settleBusy = false;
    setSettleButtonsDisabled(state.loading || !state.char);
  }

  async function doConcurrentSettle() {
    const c = state.char;
    if (!c || state.settleBusy) return;
    const tplId = state.settleTemplate;
    if (!tplId) return;
    const name = state.name;
    const version = c.version;
    const prevPower = Number(c.stats && c.stats.power) || 0;
    state.settleBusy = true;
    setSettleButtonsDisabled(true);

    const send = () => api('POST', '/api/char/' + encodeURIComponent(name) + '/settle',
      { instance_id: tplId, version: version });
    const results = await Promise.all([send(), send()]);
    renderSettleResult({ kind: 'pair', results: results, tplId: tplId, version: version });

    if (results.some((r) => r.payload && r.payload.ok)) {
      state.pendingPowerFrom = prevPower;
      await loadPanel(name, { silent: true });
      const inv = (state.char && state.char.inventory) || [];
      if (inv.length) {
        state.highlightIid = inv[inv.length - 1].instance_id;
        state.highlightAt = Date.now();
        renderInventory();
      }
      toast('ok', '并发结算完成：一个成功、一个冲突', '同 version=' + version + ' 两次请求 → 只命中一次 version 条件（F6 乐观锁）');
    } else {
      toast('err', '并发结算：两个都未成功', '看结果卡片里的错误码');
    }
    state.settleBusy = false;
    setSettleButtonsDisabled(state.loading || !state.char);
  }

  // ==========================================================================
  // 角色切换 / 面板加载
  // ==========================================================================
  function syncQuickChars() {
    document.querySelectorAll('#quick-chars .chip-btn').forEach((b) => {
      b.classList.toggle('is-current', b.dataset.char === state.name);
    });
  }

  function syncFilterUI() {
    document.querySelectorAll('#inv-filter .filter-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.slot === state.slotFilter);
    });
  }

  function syncLogLimitUI() {
    document.querySelectorAll('#log-limit .filter-btn').forEach((b) => {
      b.classList.toggle('active', Number(b.dataset.limit) === state.logLimit);
    });
  }

  async function loadPanel(rawName, opts) {
    const silent = !!(opts && opts.silent);
    const name = String(rawName == null ? '' : rawName).trim();
    if (!name) { toast('err', '角色名不能为空', '请输入角色名，例如 影歌'); return false; }
    if (state.loading && silent) return false;

    clearDiscardArm(false);
    state.loading = true;
    const btnLoad = $('#btn-load');
    if (btnLoad) btnLoad.disabled = true;
    if (!silent) {
      state.char = null;
      state.settleTemplate = null;
      state.highlightIid = null;
      renderHeroSkeleton();
      $('#inv-root').innerHTML = '<div class="empty-state">正在读取角色面板…</div>';
      $('#inv-count').textContent = '—';
      clearSettlePanel('loading');
      $('#result-root').innerHTML = '';
    }

    const prevName = state.name;
    const r = await api('GET', '/api/char/' + encodeURIComponent(name));
    state.loading = false;
    if (btnLoad) btnLoad.disabled = false;

    if (!(r.payload && r.payload.ok && r.payload.data)) {
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || ('HTTP ' + r.status);
      if (!silent) {
        renderHeroError(name, r.status, r.payload);
        $('#inv-root').innerHTML = '<div class="empty-state">没有读到装备清单：' + esc(msg) + '</div>';
        $('#inv-count').textContent = '—';
        clearSettlePanel('error');
        $('#logs-root').innerHTML = '<div class="log-empty">未选中有效角色。</div>';
      } else {
        toast('err', '刷新面板失败 · ' + code, msg);
      }
      return false;
    }

    const data = r.payload.data;
    state.name = data.name;
    state.char = data;
    const input = $('#char-name');
    if (input) input.value = data.name;
    syncQuickChars();
    if (data.name !== prevName) {
      state.slotFilter = 'all';
      syncFilterUI();
    }
    renderHero();
    renderInventory();
    renderSettlePanel();
    loadLogs(state.logLimit); // 日志跟着角色走（不 await，避免阻塞主渲染）
    return true;
  }

  // ==========================================================================
  // 职业战力统计（F3）
  // ==========================================================================
  async function loadClassStats() {
    const root = $('#stats-root');
    const r = await api('GET', '/api/class/stats');
    if (!(r.payload && r.payload.ok && Array.isArray(r.payload.data))) {
      root.innerHTML = '<div class="stats-error">职业统计加载失败：' + esc((r.payload && r.payload.msg) || ('HTTP ' + r.status)) + '</div>';
      return;
    }
    const rows = r.payload.data.slice().sort((a, b) => (Number(b.avg_power) || 0) - (Number(a.avg_power) || 0));
    const maxAvg = Math.max.apply(null, rows.map((x) => Number(x.avg_power) || 0).concat([1]));
    root.innerHTML = rows.map((row) => {
      const avg = Number(row.avg_power) || 0;
      const pct = Math.max(4, Math.min(100, (avg / maxAvg) * 100));
      const cls = ['warrior', 'mage', 'rogue'].indexOf(row.class) >= 0 ? row.class : 'mage';
      const cn = CLASS_CN[row.class] || row.class;
      return '<div class="stat-row">' +
        '<div class="stat-cls cls-' + cls + '"><span class="cls-dot"></span>' +
          '<span class="cls-info"><span class="cls-name">' + esc(cn) + '</span>' +
          '<span class="cls-count">' + esc(row.class) + ' · ' + esc(row.player_count) + ' 人</span></span></div>' +
        '<div class="stat-bar" role="img" aria-label="' + esc(cn) + ' 平均战力 ' + fmt1(avg) + '">' +
          '<div class="stat-fill" data-w="' + pct.toFixed(1) + '"></div></div>' +
        '<div class="stat-nums"><b>avg ' + fmt1(avg) + '</b><small>max ' + fmtNum(row.max_power) + '</small></div>' +
        '</div>';
    }).join('');
    requestAnimationFrame(() => {
      root.querySelectorAll('.stat-fill').forEach((el) => { el.style.width = el.dataset.w + '%'; });
    });
  }

  // ==========================================================================
  // 战斗日志（F7）
  // ==========================================================================
  async function loadLogs(limit) {
    state.logLimit = Number(limit) || 50;
    syncLogLimitUI();
    const root = $('#logs-root');
    const name = state.name;
    root.innerHTML = '<div class="log-empty">正在读取战斗日志…</div>';
    const r = await api('GET', '/api/logs/' + encodeURIComponent(name) + '?limit=' + encodeURIComponent(state.logLimit));
    if (state.name !== name) return; // 已经切了角色，旧响应丢弃
    if (!(r.payload && r.payload.ok && Array.isArray(r.payload.data))) {
      root.innerHTML = '<div class="log-empty">日志加载失败：' + esc((r.payload && r.payload.msg) || ('HTTP ' + r.status)) + '</div>';
      return;
    }
    const rows = r.payload.data;
    if (!rows.length) {
      root.innerHTML = '<div class="log-empty">「' + esc(name) + '」还没有战斗日志。</div>';
      return;
    }
    root.innerHTML = rows.map((row) => {
      const act = String(row.action || '');
      const actCls = ['enhance', 'settle', 'discard', 'battle', 'equip'].indexOf(act) >= 0 ? 'act-' + act : '';
      return '<div class="log-row">' +
        '<span class="log-ts">' + esc(fmtTime(row.ts)) + '</span>' +
        '<span class="log-act ' + actCls + '">' + esc(ACTION_CN[act] || act || '—') + '</span>' +
        '<span class="log-detail" title="' + esc(row.detail || '') + '">' + esc(row.detail || '') + '</span>' +
        '</div>';
    }).join('');
    root.scrollTop = 0;
  }

  // ==========================================================================
  // 事件绑定
  // ==========================================================================
  function bindEvents() {
    // 角色表单
    const form = $('#char-form');
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      loadPanel($('#char-name').value);
    });

    // 快捷角色
    $('#quick-chars').addEventListener('click', (e) => {
      const btn = e.target.closest('.chip-btn[data-char]');
      if (!btn) return;
      const input = $('#char-name');
      if (input) input.value = btn.dataset.char;
      loadPanel(btn.dataset.char);
    });

    // 面板错误态的重试按钮
    $('#hero-root').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-act="retry-panel"]');
      if (!btn) return;
      loadPanel(btn.dataset.char || state.name);
    });

    // 槽位筛选（纯前端筛选，不重新请求）
    $('#inv-filter').addEventListener('click', (e) => {
      const btn = e.target.closest('.filter-btn[data-slot]');
      if (!btn) return;
      state.slotFilter = btn.dataset.slot;
      syncFilterUI();
      renderInventory();
    });

    // 强化 / 删除按钮（事件委托：装备卡片是动态重画的）
    $('#inv-root').addEventListener('click', (e) => {
      const enhBtn = e.target.closest('button[data-act="enhance"]');
      if (enhBtn) {
        if (enhBtn.disabled) return;
        clearDiscardArm(true); // 点强化就取消“待确认删除”
        doEnhance(enhBtn.dataset.iid, Number(enhBtn.dataset.delta), enhBtn);
        return;
      }
      const delBtn = e.target.closest('button[data-act="discard"]');
      if (delBtn) {
        if (delBtn.disabled) return;
        onDiscardClick(delBtn.dataset.iid);
        return;
      }
      clearDiscardArm(true); // 点卡片空白处取消待确认
    });

    // 结算按钮
    $('#btn-settle').addEventListener('click', doSettle);
    $('#btn-concurrent').addEventListener('click', doConcurrentSettle);

    // 结算结果里的「重新读取面板」
    $('#result-root').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-act="reload-panel"]');
      if (!btn) return;
      loadPanel(state.name).then((ok) => {
        if (ok && state.char) toast('info', '已重新读取面板', '当前 version ' + state.char.version + '，可以再次结算');
      });
    });

    // 日志条数
    $('#log-limit').addEventListener('click', (e) => {
      const btn = e.target.closest('.filter-btn[data-limit]');
      if (!btn) return;
      loadLogs(Number(btn.dataset.limit));
    });
  }

  function boot() {
    bindEvents();
    syncQuickChars();
    syncFilterUI();
    syncLogLimitUI();
    loadHealth();
    loadClassStats();
    loadPanel(state.name);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
