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
    GOLD_NOT_ENOUGH: '请选择更便宜的装备，或切换到金币充足的角色。',
    INVENTORY_FULL: '背包已满 24 格：先点装备卡片上的「删除」腾一格（删装备会掉战力），再购买；或切到没满的角色。',
    ITEM_NOT_FOUND: '装备 / 模板不存在：背包里没有这个 instance_id，或模板 id 不存在（MOCK 重启进程会复位）。',
    CHAR_NOT_FOUND: '角色不存在：换一个角色名再试。',
    BAD_PARAM: '参数不合法（例如 delta 超出 -10..10 / delta 为 0、模板与角色职业不匹配、version 为负）。',
    NOT_FOUND: '接口路径不存在：检查请求路径与网关路由（契约 v1.1 共 6 个接口）。',
    INTERNAL: '后端内部错误：看 web/server.py 终端里的 [ERROR] 日志。',
    NETWORK: '连不上网关：确认 web/server.py 还在运行、地址与端口（默认 8080）正确。',
  };
  const MAX_INV = 24;        // 背包 24 格上限（数据模型 §2）
  const DISCARD_ARM_MS = 4000; // 「删除」两段式确认：点了第一次后多少毫秒内再点才真删
  const LOG_PAGE_SIZE = 20;
  const MAX_LOGS = 200;

  // ---------- 像素行囊画风的贴图（32×32 / 20×20 硬边像素 SVG，只做装饰，不含业务数据） ----------
  const SLOT_ICON = {
    weapon: '<svg viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="14" y="2" width="4" height="17" fill="#cfd6dd"/>' +
      '<rect x="15" y="3" width="2" height="15" fill="#eef2f5"/>' +
      '<rect x="10" y="19" width="12" height="3" fill="#c9973f"/>' +
      '<rect x="14" y="22" width="4" height="5" fill="#8a5a2b"/>' +
      '<rect x="13" y="27" width="6" height="3" fill="#e0b23c"/>' +
      '</svg>',
    armor: '<svg viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="11" y="5" width="10" height="5" fill="#7a5ab0"/>' +
      '<rect x="5" y="8" width="5" height="8" fill="#4a3475"/>' +
      '<rect x="22" y="8" width="5" height="8" fill="#4a3475"/>' +
      '<rect x="9" y="10" width="14" height="16" fill="#5a3f8c"/>' +
      '<rect x="14" y="10" width="4" height="12" fill="#f3c98b"/>' +
      '<rect x="8" y="26" width="16" height="3" fill="#3c2a63"/>' +
      '</svg>',
    helm: '<svg viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="9" y="4" width="14" height="11" fill="#7a5ab0"/>' +
      '<rect x="11" y="2" width="10" height="3" fill="#9a7ac6"/>' +
      '<rect x="7" y="14" width="18" height="4" fill="#5a3f8c"/>' +
      '<rect x="8" y="11" width="16" height="3" fill="#3a2a55"/>' +
      '<rect x="14" y="11" width="4" height="10" fill="#4a3475"/>' +
      '<rect x="7" y="18" width="6" height="9" fill="#4a3475"/>' +
      '<rect x="19" y="18" width="6" height="9" fill="#4a3475"/>' +
      '</svg>',
    boots: '<svg viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="10" y="5" width="8" height="12" fill="#8a6a3f"/>' +
      '<rect x="11" y="6" width="2" height="10" fill="#a67c47"/>' +
      '<rect x="8" y="17" width="13" height="6" fill="#a67c47"/>' +
      '<rect x="7" y="23" width="16" height="5" fill="#5a4227"/>' +
      '</svg>',
    ring: '<svg viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="9" y="11" width="14" height="4" fill="#e0b23c"/>' +
      '<rect x="9" y="19" width="14" height="4" fill="#e0b23c"/>' +
      '<rect x="9" y="15" width="4" height="4" fill="#e0b23c"/>' +
      '<rect x="19" y="15" width="4" height="4" fill="#e0b23c"/>' +
      '<rect x="14" y="7" width="4" height="4" fill="#7fd6e8"/>' +
      '<rect x="15" y="8" width="2" height="2" fill="#c8f1fa"/>' +
      '</svg>',
  };
  const EMPTY_ICON = '<svg viewBox="0 0 32 32" shape-rendering="crispEdges" aria-hidden="true">' +
    '<rect x="15" y="11" width="2" height="10" fill="#c9b48e"/>' +
    '<rect x="11" y="15" width="10" height="2" fill="#c9b48e"/>' +
    '</svg>';

  // 16-bit 像素头像：法师（紫尖帽）/ 战士（铁盔红缨）/ 刺客（绿兜帽）
  const AVATAR_SVG = {
    mage: '<svg viewBox="0 0 20 20" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="8" y="0" width="4" height="1" fill="#7d4aa8"/>' +
      '<rect x="6" y="1" width="8" height="1" fill="#7d4aa8"/>' +
      '<rect x="4" y="2" width="12" height="1" fill="#7d4aa8"/>' +
      '<rect x="2" y="3" width="16" height="1" fill="#9a63c9"/>' +
      '<rect x="3" y="4" width="14" height="1" fill="#f2c79a"/>' +
      '<rect x="2" y="5" width="2" height="3" fill="#5a3a7a"/>' +
      '<rect x="16" y="5" width="2" height="3" fill="#5a3a7a"/>' +
      '<rect x="5" y="5" width="10" height="3" fill="#f2c79a"/>' +
      '<rect x="6" y="6" width="2" height="1" fill="#3a2430"/>' +
      '<rect x="12" y="6" width="2" height="1" fill="#3a2430"/>' +
      '<rect x="4" y="8" width="12" height="1" fill="#2f5d57"/>' +
      '<rect x="3" y="9" width="14" height="8" fill="#2f5d57"/>' +
      '<rect x="7" y="9" width="6" height="2" fill="#f2c79a"/>' +
      '<rect x="9" y="11" width="2" height="6" fill="#d3654a"/>' +
      '<rect x="5" y="17" width="3" height="2" fill="#1f3f3b"/>' +
      '<rect x="12" y="17" width="3" height="2" fill="#1f3f3b"/>' +
      '</svg>',
    warrior: '<svg viewBox="0 0 20 20" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="8" y="0" width="4" height="2" fill="#d3654a"/>' +
      '<rect x="4" y="2" width="12" height="2" fill="#9aa3ad"/>' +
      '<rect x="3" y="4" width="14" height="3" fill="#7c8791"/>' +
      '<rect x="5" y="7" width="10" height="4" fill="#f2c79a"/>' +
      '<rect x="6" y="8" width="2" height="1" fill="#3a2430"/>' +
      '<rect x="12" y="8" width="2" height="1" fill="#3a2430"/>' +
      '<rect x="6" y="10" width="8" height="2" fill="#8a6a3f"/>' +
      '<rect x="2" y="12" width="16" height="2" fill="#7c8791"/>' +
      '<rect x="3" y="14" width="14" height="5" fill="#5c6771"/>' +
      '<rect x="8" y="15" width="4" height="2" fill="#e0b23c"/>' +
      '<rect x="5" y="18" width="4" height="2" fill="#3c454d"/>' +
      '<rect x="11" y="18" width="4" height="2" fill="#3c454d"/>' +
      '</svg>',
    rogue: '<svg viewBox="0 0 20 20" shape-rendering="crispEdges" aria-hidden="true">' +
      '<rect x="6" y="1" width="8" height="2" fill="#2f5d57"/>' +
      '<rect x="3" y="3" width="14" height="4" fill="#2f5d57"/>' +
      '<rect x="5" y="6" width="10" height="4" fill="#f2c79a"/>' +
      '<rect x="6" y="7" width="2" height="1" fill="#3a2430"/>' +
      '<rect x="12" y="7" width="2" height="1" fill="#3a2430"/>' +
      '<rect x="5" y="9" width="10" height="2" fill="#3d3a4f"/>' +
      '<rect x="4" y="11" width="12" height="2" fill="#3f7d3a"/>' +
      '<rect x="3" y="13" width="14" height="5" fill="#3f7d3a"/>' +
      '<rect x="9" y="11" width="2" height="7" fill="#2f5d3a"/>' +
      '<rect x="5" y="18" width="4" height="2" fill="#23422a"/>' +
      '<rect x="11" y="18" width="4" height="2" fill="#23422a"/>' +
      '</svg>',
  };
  const avatarSvg = (cls) => AVATAR_SVG[cls] || AVATAR_SVG.warrior;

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
    panelRequest: 0,
    slotFilter: 'all',
    openItemDetails: new Set(),
    logLimit: LOG_PAGE_SIZE,
    logRequest: 0,
    apiLog: [],
    settleTemplate: null,
    settleBusy: false,
    pendingPowerFrom: null,
    highlightIid: null,
    highlightAt: 0,
    discardBusy: false,      // 删除请求进行中
    qaBusy: false,           // 验收工具里 F2 耐久调整请求进行中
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
    const invCount = Array.isArray(c.inventory) ? c.inventory.length : 0;
    const from = state.pendingPowerFrom;
    state.pendingPowerFrom = null;
    const detailsOpen = $('#hero-details')?.open;

    // 画风 B（像素行囊）：像素头像 + 战力大数字（不做进度条——战力无上限，条会误导）
    $('#hero-root').innerHTML =
      '<div class="hero-main">' +
        '<div class="avatar avatar-' + cls + '" aria-hidden="true">' + avatarSvg(cls) + '</div>' +
        '<div class="identity">' +
          '<div class="name-row">' +
            '<h2>' + esc(c.name) + '</h2>' +
            '<span class="class-pill class-' + cls + '">' + (CLASS_CN[c.class] || esc(c.class)) + '</span>' +
            '<span class="lv">Lv.' + esc(c.level) + '</span>' +
            '<span class="ver-pill" id="hero-version" title="乐观锁版本号 version：每次写入 +1（F6 并发结算用它判冲突）">v' + esc(c.version) + '</span>' +
          '</div>' +
          '<div class="power-row">' +
            '<span class="power-label">战力</span>' +
            '<b id="power-value" class="power-value">' + fmtNum(power) + '</b>' +
            '<span id="power-delta" class="power-delta"></span>' +
          '</div>' +
          '<div class="power-from">背包 ' + invCount + ' 件装备合计 · 数字来自后端 <code>stats</code></div>' +
        '</div>' +
      '</div>' +
      '<div class="hero-stats">' +
        '<div class="stat stat-gold"><span>金币</span><b id="stat-gold">' + fmtNum(c.gold) + '</b></div>' +
        '<div class="stat"><span>攻击</span><b id="stat-atk">' + fmtNum(stats.attack) + '</b></div>' +
        '<div class="stat"><span>防御</span><b id="stat-def">' + fmtNum(stats.defense) + '</b></div>' +
        '<div class="stat stat-cap"><span>行囊</span><b class="' + (invCount >= MAX_INV ? 'is-full' : '') + '">' + invCount + ' / ' + MAX_INV + '</b></div>' +
      '</div>' +
      '<details id="hero-details" class="explanation hero-details"' + (detailsOpen ? ' open' : '') + '>' +
        '<summary>说明</summary>' +
        '<div class="id-row">' +
          '<span>角色编号 <code>player_id</code> <b>' + esc(c.player_id) + '</b></span>' +
          '<span>版本 <code>version</code> <b>' + esc(c.version) + '</b></span>' +
          '<span>更新时间 <code>updated_at</code> <b>' + esc(fmtTime(c.updated_at)) + '</b></span>' +
        '</div>' +
        '<p class="hint">战力没有上限、不设满格，所以不画进度条；只显示后端 <code>stats.power</code> 的大数字与攻击 / 防御分项。</p>' +
      '</details>';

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

  // 验收工具 · F2 耐久调整的下拉框（玩家视图不显示这张卡，但数据照样备着）
  function syncQaItems() {
    const sel = $('#qa-item');
    if (!sel) return;
    const inv = (state.char && Array.isArray(state.char.inventory)) ? state.char.inventory : [];
    const busy = !!(state.loading || state.discardBusy || state.qaBusy);
    const prev = sel.value;
    if (!inv.length) {
      sel.innerHTML = '<option value="">（当前角色没有装备）</option>';
      sel.disabled = true;
    } else {
      sel.disabled = busy;
      sel.innerHTML = inv.map((it) => '<option value="' + esc(it.instance_id) + '">' +
        esc(it.name) + ' · +' + (Number(it.enhance) || 0) + ' · 耐久 ' + (Number(it.durability) || 0) +
        '</option>').join('');
      if (prev && inv.some((it) => it.instance_id === prev)) sel.value = prev;
    }
    document.querySelectorAll('#qa-dur-btns .qbtn').forEach((b) => { b.disabled = busy || !inv.length; });
  }

  function renderInventory() {
    const c = state.char;
    const root = $('#inv-root');
    const meta = $('#inv-count');
    if (!c) { root.innerHTML = ''; meta.textContent = '—'; syncQaItems(); return; }
    const inv = Array.isArray(c.inventory) ? c.inventory : [];
    const filter = state.slotFilter;
    const shown = filter === 'all' ? inv : inv.filter((it) => it.slot === filter);
    meta.innerHTML = '<b>' + inv.length + '</b> / ' + MAX_INV + ' 格' + (filter !== 'all' ? ' · 当前 ' + shown.length + ' 件' : '');

    if (!inv.length) {
      root.innerHTML = '<div class="empty-state">这个角色的行囊是空的（0 件装备）。</div>';
      syncQaItems();
      return;
    }
    if (!shown.length) {
      root.innerHTML = '<div class="empty-state">「' + esc(SLOT_CN[filter] || filter) + '」槽位没有装备，点「全部」查看 ' + inv.length + ' 件。</div>';
      syncQaItems();
      return;
    }
    const now = Date.now();
    const hi = state.highlightIid && now - state.highlightAt < 2200 ? state.highlightIid : null;
    const busy = (state.loading || state.discardBusy) ? ' disabled' : '';
    const armedIid = state.discardArmedIid && now - state.discardArmedAt < DISCARD_ARM_MS ? state.discardArmedIid : null;

    const cards = shown.map((it) => {
      const dur = Math.max(0, Math.min(100, Number(it.durability) || 0));
      const durCls = dur <= 0 ? 'dur-zero' : dur >= 60 ? 'dur-high' : dur >= 25 ? 'dur-mid' : 'dur-low';
      const affixes = Array.isArray(it.affixes) ? it.affixes : [];
      const affixHtml = affixes.length
        ? affixes.map(affixPill).join('')
        : '<span class="affix affix-empty">无词条</span>';
      const enh = Number(it.enhance) || 0;
      const iid = esc(it.instance_id);
      const iconKey = SLOT_ICON[it.slot] ? it.slot : 'weapon';
      return (
        '<article class="slot item' + (hi === it.instance_id ? ' is-updated' : '') + '" data-iid="' + iid + '">' +
          '<span class="slot-corner" title="' + esc(SLOT_CN[it.slot] || it.slot) + '">' + (SLOT_GLYPH[it.slot] || '装') + '</span>' +
          '<div class="slot-ico" aria-hidden="true">' + SLOT_ICON[iconKey] + '</div>' +
          '<h3 class="slot-name" title="' + esc(it.name) + '">' + esc(it.name) + '</h3>' +
          '<div class="slot-meta"><span class="enh">+' + enh + '</span> · <span class="slot-dur' + (dur <= 25 ? ' dur-red' : '') + '">耐久 ' + dur + '</span></div>' +
          '<div class="dur-bar" role="img" aria-label="耐久 ' + dur + ' / 100"><i class="dur-fill ' + durCls + '" style="width:' + dur + '%"></i></div>' +
          '<div class="slot-affix">' + affixHtml + '</div>' +
          '<div class="slot-actions">' +
            '<button type="button" class="del-btn' + (armedIid === it.instance_id ? ' is-armed' : '') + '" data-act="discard" data-iid="' + iid + '" ' +
              'title="删除装备会降低战力"' + busy + '>' +
              (armedIid === it.instance_id ? '确认删除？' : '删除') + '</button>' +
            '<details class="explanation item-details"' + (state.openItemDetails.has(it.instance_id) ? ' open' : '') + '>' +
              '<summary>详情</summary>' +
              '<div class="item-ids">' +
                '<span>类型 <b>' + esc(SLOT_CN[it.slot] || it.slot) + '</b></span>' +
                '<span>实例 <code>' + iid + '</code></span>' +
                '<span>模板 <code>' + esc(it.template_id) + '</code></span>' +
              '</div>' +
            '</details>' +
          '</div>' +
        '</article>'
      );
    }).join('');

    // 空格子：宽屏下 ≥8 件时补满 24 格（一眼看出满仓边界：冰痕 24 件就没有空格）；少件或窄屏只补齐本行
    const narrow = !!(window.matchMedia && window.matchMedia('(max-width: 620px)').matches);
    const totalCells = narrow
      ? Math.min(MAX_INV, shown.length + ((2 - (shown.length % 2)) % 2))
      : (shown.length >= 8 ? MAX_INV : Math.min(MAX_INV, shown.length + ((4 - (shown.length % 4)) % 4)));
    let emptyCells = '';
    for (let i = shown.length; i < totalCells; i++) {
      emptyCells += '<div class="slot slot-emp" aria-hidden="true">' +
        '<div class="slot-ico">' + EMPTY_ICON + '</div>' +
        '<b class="slot-name">空格</b>' +
        '<small class="slot-emp-note">' + (i === shown.length ? shown.length + ' / ' + MAX_INV + ' 格' : '') + '</small>' +
        '</div>';
    }
    root.innerHTML = cards + emptyCells;
    syncQaItems();
  }

  async function doEnhance(instanceId, delta, btn) {
    if (!state.char) return;
    const item = (state.char.inventory || []).find((it) => it.instance_id === instanceId);
    if (!item) return;
    const oldDur = Number(item.durability) || 0;
    const versionBefore = Number(state.char.version) || 0;
    state.qaBusy = true;
    syncQaItems();

    const r = await api('POST', '/api/char/' + encodeURIComponent(state.name) + '/enhance',
      { instance_id: instanceId, delta: delta });
    state.qaBusy = false;

    if (r.payload && r.payload.ok && r.payload.data) {
      const d = r.payload.data;
      state.highlightIid = instanceId;
      state.highlightAt = Date.now();
      await loadPanel(state.name, { silent: true }); // 重读面板：同步 durability / version / 日志
      const vAfter = d.version != null ? d.version : (state.char ? state.char.version : '');
      toast('ok', item.name + ' 耐久 ' + oldDur + ' → ' + d.durability,
        '当前战力 ' + fmtNum(d.power) + ' · version ' + versionBefore + ' → ' + vAfter);
    } else {
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || ('HTTP ' + r.status);
      toast('err', '耐久调整失败' + (code !== 'ERROR' ? ' · ' + code : ''), msg);
      syncQaItems();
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
      state.openItemDetails.delete(instanceId);
      await loadPanel(name, { silent: true }); // 重读面板：库存 -1、战力 / version 同步、日志新增
      const diff = Number(d.power) - prevPower;
      const vAfter = d.version != null ? d.version : (state.char ? state.char.version : '');
      toast('ok', '已删除 ' + item.name,
        '战力 ' + fmtNum(prevPower) + ' → ' + fmtNum(d.power) +
        '（' + (diff >= 0 ? '+' : '−') + fmtNum(Math.abs(diff)) + '）· 背包剩余 ' + d.inventory_count +
        ' 件 · version ' + version + ' → ' + vAfter);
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
      root.innerHTML = '<div class="empty-state">先读取角色面板，再来挑一件装备。</div>';
    }
    setSettleButtonsDisabled(true);
    const bs = $('#btn-settle');
    if (bs) { bs.textContent = '确定购买'; bs.classList.remove('btn-warn'); }
    state.settleTemplate = null;
  }

  function setSettleButtonsDisabled(disabled) {
    const bs = $('#btn-settle');
    const bc = $('#btn-concurrent');
    const select = $('#settle-template');
    if (bs) bs.disabled = disabled;
    if (bc) bc.disabled = disabled;
    if (select) select.disabled = disabled;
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
          esc(t.name) + ' · ' + fmtNum(t.price) + ' 金</option>';
      });
      opts += '</optgroup>';
    });

    const gold = Number(c.gold) || 0;
    const goldAfter = gold - tpl.price;
    const power = Number(c.stats && c.stats.power) || 0;
    const full = (c.inventory || []).length >= MAX_INV;
    const affordable = goldAfter >= 0;
    const canRedeem = affordable && !full;
    const warning = full ? '背包已满（24/24），请先腾出一格。' : '还差 ' + fmtNum(-goldAfter) + ' 金。';
    root.innerHTML =
      '<select id="settle-template" class="settle-select" aria-label="选择要购买的装备">' + opts + '</select>' +
      '<div class="pv-grid">' +
        '<div class="pv"><span>花费</span><b>' + fmtNum(tpl.price) + ' 金</b></div>' +
        '<div class="pv"><span>预计余额</span><b>' + (canRedeem ? fmtNum(goldAfter) + ' 金' : '—') + '</b></div>' +
        '<div class="pv"><span>预计战力</span><b class="plus">' +
          (canRedeem ? fmtNum(power + tpl.base_power) + ' <small>(+' + fmtNum(tpl.base_power) + ')</small>' : '—') +
        '</b></div>' +
      '</div>' +
      '<p class="settle-balance">当前余额 ' + fmtNum(gold) + ' 金' +
        (canRedeem ? '' : ' <strong>' + warning + '</strong>') + '</p>';

    const settleBtn = $('#btn-settle');
    if (settleBtn) {
      // 不可行（满仓 / 金币不足）时按钮变警示态并写明原因；仍可点击，用来看后端 409 INVENTORY_FULL / GOLD_NOT_ENOUGH
      settleBtn.textContent = full ? '确定购买（背包已满）' : (!affordable ? '确定购买（金币不足）' : '确定购买');
      settleBtn.classList.toggle('btn-warn', !canRedeem);
    }

    const sel = $('#settle-template');
    if (sel) {
      sel.addEventListener('change', (e) => {
        state.settleTemplate = e.target.value;
        $('#result-root').replaceChildren();
        $('#concurrent-result-root').replaceChildren();
        renderSettlePanel(); // 重画预览（不影响后端；最终数字以接口响应为准）
        const again = $('#settle-template');
        if (again) again.focus();
      });
    }
    setSettleButtonsDisabled(state.settleBusy || state.loading);
  }

  function renderSettleResult(spec) {
    const root = $(spec.kind === 'single' ? '#result-root' : '#concurrent-result-root');
    if (!root) return;

    if (spec.kind === 'single') {
      const payload = spec.payload;
      const status = spec.status || 0;
      if (payload && payload.ok && payload.data) {
        const d = payload.data;
        const delta = Number(d.power) - Number(spec.prevPower);
        root.innerHTML =
          '<div class="result ok">' +
            '<div class="result-head">已购买 ' + esc(spec.itemName) + ' <span class="status-pill st-2xx">' + status + ' OK</span></div>' +
            '<div class="result-body">' +
              '<div class="res-kv">' +
                '<span>余额 <b>' + fmtNum(d.gold) + ' 金</b></span>' +
                '<span>战力 <b>' + fmtNum(d.power) + '</b> <b class="up">(' + (delta >= 0 ? '+' : '−') + fmtNum(Math.abs(delta)) + ')</b></span>' +
                '<span>背包 <b>' + esc(d.inventory_count) + '/' + MAX_INV + '</b></span>' +
              '</div>' +
            '</div>' +
          '</div>';
      } else {
        const code = (payload && payload.code) || 'ERROR';
        const msg = (payload && payload.msg) || '未知错误';
        const hint = ERROR_HINT[code] || '';
        root.innerHTML =
          '<div class="result err">' +
            '<div class="result-head">购买失败 <span class="status-pill st-' + (status ? statusClass(status) : '0') + '">' +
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

    // 并发结算 ×2（验收工具）：同 version 同时发两次
    const results = spec.results || [];
    const okN = results.filter((r) => r.payload && r.payload.ok).length;
    const lines = results.map((r, i) => {
      const label = i === 0 ? '请求 A' : '请求 B';
      const st = r.status || 0;
      if (r.payload && r.payload.ok && r.payload.data) {
        const d = r.payload.data;
        return '<div class="res-line res-ok">' +
          '<div class="res-head"><span class="who">' + label + '</span>' +
          '<span class="status-pill st-2xx">' + st + ' OK</span></div>' +
          '<div class="res-kv">' +
            '<span>余额 <b>' + fmtNum(d.gold) + ' 金</b></span>' +
            '<span>战力 <b>' + fmtNum(d.power) + '</b></span>' +
            '<span>背包 <b>' + esc(d.inventory_count) + '/' + MAX_INV + '</b></span>' +
            '<span>版本 <b>' + esc(spec.version) + ' → ' + esc(d.version) + '</b></span>' +
          '</div></div>';
      }
      const code = (r.payload && r.payload.code) || 'ERROR';
      const msg = (r.payload && r.payload.msg) || '未知错误';
      return '<div class="res-line res-fail">' +
        '<div class="res-head"><span class="who">' + label + '</span>' +
        '<span class="status-pill st-' + (st ? statusClass(st) : '0') + '">' + (st || 'ERR') + '</span>' +
        '<span class="code-chip">' + esc(code) + '</span></div>' +
        '<div class="res-msg">' + esc(msg) + '</div></div>';
    }).join('');
    const conflicts = results.filter((r) => r.payload && r.payload.code === 'VERSION_CONFLICT').length;
    const good = okN === 1 && conflicts === 1;
    const headPill = '<span class="status-pill ' + (good ? 'st-2xx' : 'st-4xx') + '">' +
      okN + ' 成功 · ' + (good ? '1 版本冲突' : (results.length - okN) + ' 失败') + '</span>';
    root.innerHTML =
      '<div class="result ' + (good ? 'ok' : 'err') + '">' +
        '<div class="result-head">并发结算 ×2 ' + headPill + '</div>' +
        '<div class="result-body">' +
          '<div class="res-pair">' + lines + '</div>' +
          '<div class="res-hint">两次请求使用版本 ' + esc(spec.version) +
            (good ? '，这次只扣了一笔金币。' : '，具体结果见各请求的状态。') + '</div>' +
        '</div>' +
      '</div>';
  }

  async function doSettle(concurrent) {
    const c = state.char;
    if (!c || state.loading || state.settleBusy) return;
    if (concurrent && !isQaMode()) return; // 并发结算只属于验收工具，玩家视图不开放
    const tplId = state.settleTemplate;
    if (!tplId) return;
    const name = state.name;
    const version = c.version;
    const prevPower = Number(c.stats && c.stats.power) || 0;
    const itemName = compatibleTemplates(c).find((t) => t.template_id === tplId).name;
    const panelRequest = state.panelRequest;
    state.settleBusy = true;
    setSettleButtonsDisabled(true);
    $('#result-root').textContent = concurrent ? '' : '正在购买 ' + itemName + '…';
    $('#concurrent-result-root').textContent = concurrent ? '正在提交两笔结算…' : '';

    try {
      const send = () => api('POST', '/api/char/' + encodeURIComponent(name) + '/settle',
        { instance_id: tplId, version: version });
      const results = concurrent ? await Promise.all([send(), send()]) : [await send()];
      if (state.panelRequest !== panelRequest) return;

      const [first] = results;
      renderSettleResult(concurrent
        ? { kind: 'pair', results, version }
        : { kind: 'single', status: first.status, payload: first.payload, itemName, prevPower });

      if (results.some((r) => r.payload && r.payload.ok)) {
        const oldItems = new Set((c.inventory || []).map((item) => item.instance_id));
        state.pendingPowerFrom = prevPower;
        await loadPanel(name, { silent: true, redemption: { tplId, itemName, oldItems } });
      }
    } finally {
      state.settleBusy = false;
      setSettleButtonsDisabled(state.loading || !$('#settle-template'));
    }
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

  async function loadPanel(rawName, opts) {
    const silent = !!(opts && opts.silent);
    const name = String(rawName == null ? '' : rawName).trim();
    if (!name) { toast('err', '角色名不能为空', '请输入角色名，例如 影歌'); return false; }
    if (state.loading && silent) return false;

    const request = ++state.panelRequest;
    clearDiscardArm(false);
    state.loading = true;
    const btnLoad = $('#btn-load');
    if (btnLoad) btnLoad.disabled = true;
    if (!silent) {
      state.char = null;
      state.settleTemplate = null;
      state.highlightIid = null;
      state.pendingPowerFrom = null;
      state.logRequest++;
      state.logLimit = LOG_PAGE_SIZE;
      $('#logs-more').hidden = true;
      $('#logs-status').textContent = '';
      $('#logs-root').innerHTML = '<div class="log-empty">正在读取角色活动日志…</div>';
      renderHeroSkeleton();
      $('#inv-root').innerHTML = '<div class="empty-state">正在读取角色面板…</div>';
      $('#inv-count').textContent = '—';
      clearSettlePanel('loading');
      $('#result-root').replaceChildren();
      $('#concurrent-result-root').replaceChildren();
    }

    const prevName = state.name;
    const r = await api('GET', '/api/char/' + encodeURIComponent(name));
    if (request !== state.panelRequest) return false;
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
        state.pendingPowerFrom = null;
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
      state.openItemDetails.clear();
      syncFilterUI();
    }
    const redemption = opts && opts.redemption;
    const newItem = redemption && (data.inventory || []).find((item) =>
      item.template_id === redemption.tplId && !redemption.oldItems.has(item.instance_id));
    if (newItem) {
      state.highlightIid = newItem.instance_id;
      state.highlightAt = Date.now();
    }
    renderHero();
    renderInventory();
    renderSettlePanel();
    loadLogs(state.logLimit, { redemption: newItem && { instanceId: newItem.instance_id, itemName: redemption.itemName } });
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
    root.innerHTML = '<table class="stats-table">' +
      '<thead><tr><th>职业 / 人数</th><th>平均战力 · 最高战力</th></tr></thead><tbody>' +
      rows.map((row) => {
        const avg = Number(row.avg_power) || 0;
        const cls = ['warrior', 'mage', 'rogue'].indexOf(row.class) >= 0 ? row.class : 'mage';
        const cn = CLASS_CN[row.class] || row.class;
        return '<tr>' +
          '<td><b class="cls-' + cls + '">' + esc(cn) + '</b> ' + esc(row.player_count) + ' 人</td>' +
          '<td>均 ' + fmt1(avg) + ' · 最高 ' + fmtNum(row.max_power) + '</td>' +
          '</tr>';
      }).join('') +
      '</tbody></table>';
  }

  // ==========================================================================
  // 战斗日志（F7）
  // ==========================================================================
  async function loadLogs(limit, { more = false, redemption } = {}) {
    const request = ++state.logRequest;
    const root = $('#logs-root');
    const status = $('#logs-status');
    const button = $('#logs-more');
    const name = state.name;
    const scrollTop = root.scrollTop;
    // 多取一条来判断是否还有记录，接口最多返回 200 条。
    const fetchLimit = Math.min(limit + 1, MAX_LOGS);
    button.disabled = true;
    status.textContent = '正在读取活动记录…';
    const r = await api('GET', '/api/logs/' + encodeURIComponent(name) + '?limit=' + fetchLimit);
    if (request !== state.logRequest) return;
    button.disabled = false;
    if (!(r.payload && r.payload.ok && Array.isArray(r.payload.data))) {
      const message = '日志加载失败：' + ((r.payload && r.payload.msg) || ('HTTP ' + r.status));
      if (!more) {
        root.replaceChildren();
        button.hidden = true;
      }
      status.textContent = message;
      return;
    }
    state.logLimit = limit;
    const rows = r.payload.data.slice(0, limit);
    const hasMore = r.payload.data.length > limit;
    if (!hasMore && document.activeElement === button) root.focus();
    button.hidden = !hasMore;
    status.textContent = rows.length ? '已显示 ' + rows.length + ' 条' : '';
    if (!rows.length) {
      root.innerHTML = '<div class="log-empty">「' + esc(name) + '」还没有活动记录。</div>';
      return;
    }
    const newLogIndex = redemption ? rows.findIndex((row) =>
      row.action === 'settle' &&
      (String(row.detail).includes('（' + redemption.instanceId + '）') ||
        (state.mode !== 'live' && row.detail === '副本结算获得 1 件装备：' + redemption.itemName))) : -1;
    root.innerHTML = rows.map((row, i) => {
      const act = String(row.action || '');
      const actCls = ['enhance', 'settle', 'discard', 'battle', 'equip'].indexOf(act) >= 0 ? 'act-' + act : '';
      return '<div class="log-row' + (i === newLogIndex ? ' is-new' : '') + '">' +
        '<span class="log-ts">' + esc(fmtTime(row.ts)) + '</span>' +
        '<span class="log-act ' + actCls + '">' + esc(ACTION_CN[act] || act || '—') + '</span>' +
        '<span class="log-detail" title="' + esc(row.detail || '') + '">' + esc(row.detail || '') + '</span>' +
        '</div>';
    }).join('');
    root.scrollTop = more ? scrollTop : 0;
  }

  // ==========================================================================
  // 事件绑定
  // ==========================================================================
  function bindCharacterPicker() {
    const picker = $('#char-picker');
    const toggle = $('#char-toggle');
    const menu = $('#char-menu');
    const search = $('#char-search');
    const status = $('#char-status');
    const list = $('#char-list');
    const retry = $('#char-retry');
    let rows = null;
    let loading = false;

    function renderCharacters() {
      if (!rows) return;
      const query = search.value.trim().toLowerCase();
      const matches = rows.filter((row) => row.name.toLowerCase().includes(query));
      const groups = new Map(Object.keys(CLASS_CN).map((cls) => [cls, []]));
      for (const row of matches) {
        if (!groups.has(row.class)) groups.set(row.class, []);
        groups.get(row.class).push(row);
      }
      const selected = state.char && state.char.name;
      status.textContent = query
        ? (matches.length ? '找到 ' + matches.length + ' 个角色' : '没有匹配的角色')
        : '共 ' + rows.length + ' 个角色';
      list.classList.toggle('is-filtering', Boolean(query));
      const entries = Array.from(groups).filter(([, members]) => members.length);
      // 不搜索时默认展开「当前角色所在职业」那一组（没有当前角色就展开第一组），
      // 否则打开下拉只看见几行折叠的「战士 3 人 / 法师 1 人」，像列表里没有人。
      const currentCls = state.char ? state.char.class : null;
      const openCls = entries.some(([cls]) => cls === currentCls) ? currentCls : (entries.length ? entries[0][0] : null);
      list.innerHTML = entries.map(([cls, members]) => {
          const options = members.map((row) =>
            '<li><button type="button" class="char-option" data-name="' + esc(row.name) + '"' +
            (row.name === selected ? ' aria-current="true"' : '') + '><span>' + esc(row.name) +
            '</span><small>' + esc(row.level) + ' 级</small></button></li>'
          ).join('');
          const open = query ? true : cls === openCls;
          return '<details class="char-group"' + (open ? ' open' : '') + (query ? '' : ' name="char-professions"') + '>' +
            '<summary>' + esc(CLASS_CN[cls] || cls || '其他职业') +
            '<span class="char-group-count">' + members.length + ' 人</span></summary>' +
            '<ul class="char-members">' + options + '</ul></details>';
        }).join('');
      list.scrollTop = 0;
    }

    async function readCharacters() {
      if (loading) return;
      loading = true;
      rows = null;
      retry.hidden = true;
      list.replaceChildren();
      status.textContent = '正在读取角色列表…';
      const r = await api('GET', '/api/characters');
      loading = false;
      if (!(r.payload && r.payload.ok && Array.isArray(r.payload.data))) {
        status.textContent = '角色列表加载失败';
        retry.hidden = false;
        return;
      }
      rows = r.payload.data.slice().sort((a, b) => Number(b.level) - Number(a.level));
      renderCharacters();
    }

    function closeMenu(restoreFocus = false) {
      menu.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
      if (restoreFocus) toggle.focus();
    }

    toggle.addEventListener('click', () => {
      if (!menu.hidden) {
        closeMenu(true);
        return;
      }
      menu.hidden = false;
      toggle.setAttribute('aria-expanded', 'true');
      search.value = '';
      search.focus();
      readCharacters();
    });
    search.addEventListener('input', renderCharacters);
    search.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        const options = list.querySelectorAll('.char-group[open] .char-option');
        if (search.value.trim() && options.length === 1 && list.querySelectorAll('.char-option').length === 1) {
          options[0].click();
        }
      }
      if (e.key === 'ArrowDown') {
        const option = list.querySelector('.char-group[open] .char-option');
        const target = (search.value.trim() && option) || list.querySelector('summary');
        if (!target) return;
        e.preventDefault();
        target.focus();
      }
    });
    list.addEventListener('click', (e) => {
      const option = e.target.closest('.char-option');
      if (!option) return;
      $('#char-name').value = option.dataset.name;
      closeMenu(true);
      loadPanel(option.dataset.name);
    });
    retry.addEventListener('click', () => {
      search.focus();
      readCharacters();
    });
    picker.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !e.isComposing && !menu.hidden) {
        e.preventDefault();
        closeMenu(true);
      }
    });
    picker.addEventListener('focusout', (e) => {
      if (e.relatedTarget && !picker.contains(e.relatedTarget)) closeMenu();
    });
    document.addEventListener('click', (e) => {
      if (!menu.hidden && !picker.contains(e.target)) closeMenu();
    });
    return closeMenu;
  }

  // ==========================================================================
  // 验收模式：只有 ?qa=1 或点页脚「验收模式」才显示「验收工具」（并发结算 ×2）。
  // 默认玩家视图里没有任何并发工具入口。
  // ==========================================================================
  function isQaMode() {
    const card = $('#qa-card');
    return !!(card && !card.hidden);
  }

  function applyQaMode(on) {
    const card = $('#qa-card');
    if (card) card.hidden = !on;
    const toggle = $('#qa-toggle');
    if (toggle) {
      toggle.textContent = on ? '验收模式 · 开' : '验收模式 · 关';
      toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }

  function initQaMode() {
    let on = false;
    try { on = new URLSearchParams(location.search).get('qa') === '1'; } catch (e) { on = false; }
    applyQaMode(on);
  }

  function toggleQaMode() {
    const on = !isQaMode();
    applyQaMode(on);
    try {
      const url = new URL(location.href);
      if (on) url.searchParams.set('qa', '1'); else url.searchParams.delete('qa');
      history.replaceState(null, '', url.toString());
    } catch (e) { /* 只影响地址栏，功能不受影响 */ }
  }

  function bindEvents() {
    // 角色表单
    const form = $('#char-form');
    const closeCharacterMenu = bindCharacterPicker();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      closeCharacterMenu();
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
    $('#inv-root').addEventListener('toggle', (e) => {
      const details = e.target;
      if (!details.matches('.item-details')) return;
      const iid = details.closest('.item').dataset.iid;
      if (details.open) state.openItemDetails.add(iid);
      else state.openItemDetails.delete(iid);
    }, true);
    $('#inv-root').addEventListener('click', (e) => {
      if (e.target.closest('.item-details')) return;
      const delBtn = e.target.closest('button[data-act="discard"]');
      if (delBtn) {
        if (delBtn.disabled) return;
        onDiscardClick(delBtn.dataset.iid);
        return;
      }
      clearDiscardArm(true); // 点卡片空白处取消待确认
    });

    // 验收工具 · F2 耐久调整（卡在玩家视图是 hidden 的；即使被强行点开也要求 isQaMode 才发请求）
    $('#qa-dur-btns').addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-qa-enhance]');
      if (!btn || btn.disabled) return;
      if (!isQaMode()) return;
      const sel = $('#qa-item');
      const iid = sel && !sel.disabled ? sel.value : '';
      if (!iid) return;
      doEnhance(iid, Number(btn.dataset.qaEnhance), btn);
    });

    // 结算按钮（并发结算 ×2 只在验收模式下可用）
    $('#btn-settle').addEventListener('click', () => doSettle(false));
    $('#btn-concurrent').addEventListener('click', () => doSettle(true));
    $('#qa-toggle').addEventListener('click', toggleQaMode);

    // 结算结果里的「重新读取面板」
    $('#result-root').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-act="reload-panel"]');
      if (!btn) return;
      loadPanel(state.name).then((ok) => {
        if (ok && state.char) toast('info', '已重新读取面板', '可以再次结算');
      });
    });

    $('#logs-more').addEventListener('click', () => {
      loadLogs(Math.min(state.logLimit + LOG_PAGE_SIZE, MAX_LOGS), { more: true });
    });
  }

  function boot() {
    initQaMode();
    bindEvents();
    syncQuickChars();
    syncFilterUI();
    loadHealth();
    loadClassStats();
    loadPanel(state.name);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
