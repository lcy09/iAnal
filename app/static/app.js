/* ==========================================================================
   iAnal · 证据锚定公司研究台 — app.js
   Vanilla JS (ES2017+), no modules, no dependencies. Runs on DOMContentLoaded.
   Pages: index (/), run workspace (/runs/{id}), recorded detail (/recorded/{id}).
   All dynamic API values are inserted with textContent / DOM APIs (never raw HTML).
   ========================================================================== */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ */
  /* Constants                                                          */
  /* ------------------------------------------------------------------ */

  var STATE_ZH = {
    READY: '就绪',
    GENERATING: '生成中',
    REVIEWING: '评审中',
    AWAITING_APPROVAL: '待批准',
    DELIVERED: '已交付',
    PAUSED: '已暂停',
    EXHAUSTED: '预算耗尽',
    CANCELLED: '已取消'
  };

  var RUN_TYPE_LABELS = {
    initiation: '首次覆盖（initiation）',
    update: '季报更新（update）'
  };

  var TERMINAL_STATES = ['DELIVERED', 'CANCELLED', 'EXHAUSTED'];
  var MAIN_STEPS = ['READY', 'GENERATING', 'REVIEWING', 'AWAITING_APPROVAL', 'DELIVERED'];
  var PREVIEW_STATES = ['REVIEWING', 'AWAITING_APPROVAL', 'DELIVERED', 'EXHAUSTED', 'PAUSED'];
  var ACTION_LABELS = { pause: '暂停', resume: '恢复', cancel: '取消', approve: '批准交付', reject: '要求修改' };
  var POLL_MS = 1500;

  function displayEvidenceId(id) {
    var s = String(id || '').trim();
    var m = /^EV-(\d+)$/i.exec(s);
    if (!m) return s;
    var n = parseInt(m[1], 10);
    if (!isFinite(n)) return s;
    return 'EV-' + (n <= 999 ? ('000' + String(n)).slice(-3) : String(n));
  }

  /* ------------------------------------------------------------------ */
  /* Small generic helpers                                              */
  /* ------------------------------------------------------------------ */

  function byId(id) {
    return document.getElementById(id);
  }

  function clearNode(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function isNode(value) {
    return typeof Node !== 'undefined' && value instanceof Node;
  }

  function appendChildren(node, children) {
    if (children === null || children === undefined || children === false) return;
    if (Array.isArray(children)) {
      children.forEach(function (child) { appendChildren(node, child); });
      return;
    }
    if (isNode(children)) {
      node.appendChild(children);
      return;
    }
    node.appendChild(document.createTextNode(String(children)));
  }

  /**
   * Create an element. `attrs` supports text, className, dataset, onclick and
   * any other HTML attribute (set via setAttribute with string values).
   */
  function h(tag, attrs, children) {
    var node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (key) {
        var val = attrs[key];
        if (val === null || val === undefined || val === false) return;
        if (key === 'text') { node.textContent = String(val); return; }
        if (key === 'className') { node.className = String(val); return; }
        if (key === 'dataset') {
          Object.keys(val).forEach(function (dk) { node.dataset[dk] = String(val[dk]); });
          return;
        }
        if (key === 'onclick' && typeof val === 'function') {
          node.addEventListener('click', val);
          return;
        }
        if (val === true) { node.setAttribute(key, ''); return; }
        node.setAttribute(key, String(val));
      });
    }
    appendChildren(node, children);
    return node;
  }

  function textOf(value) {
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'number' || typeof value === 'boolean') return String(value);
    try { return JSON.stringify(value); } catch (e) { return String(value); }
  }

  function numText(value) {
    if (value === null || value === undefined || value === '') return '—';
    return String(value);
  }

  function secText(value) {
    if (value === null || value === undefined || value === '') return '—';
    var n = Number(value);
    if (!isFinite(n)) return String(value);
    return String(Math.round(n * 10) / 10);
  }

  function locatorText(locator) {
    if (locator === null || locator === undefined || locator === '') return '—';
    if (typeof locator === 'string') return locator;
    try { return JSON.stringify(locator); } catch (e) { return String(locator); }
  }

  function safeHttpUrl(value) {
    if (typeof value !== 'string') return '';
    var raw = value.trim();
    if (!raw) return '';
    try {
      var parsed = new URL(raw);
      if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return parsed.href;
    } catch (e) { /* invalid URL */ }
    return '';
  }

  function makeSourceLink(url, label) {
    var safe = safeHttpUrl(url);
    if (!safe) return h('span', { className: 'muted', text: '—' });
    return h('a', {
      href: safe,
      target: '_blank',
      rel: 'noopener noreferrer',
      className: 'source-link',
      text: label || '打开来源'
    });
  }

  function stateZh(state) {
    var key = String(state || '').toUpperCase();
    return STATE_ZH[key] || key || '未知';
  }

  function slugState(state) {
    var s = String(state || '').toLowerCase().replace(/_/g, '-').replace(/[^a-z0-9-]/g, '');
    return s || 'unknown';
  }

  function runTypeLabel(value) {
    var key = String(value || '').toLowerCase();
    return RUN_TYPE_LABELS[key] || (value ? String(value) : '—');
  }

  function lastErrorText(value) {
    if (value === null || value === undefined) return '';
    if (typeof value === 'string') return value;
    if (typeof value === 'object') {
      if (typeof value.message === 'string' && value.message) return value.message;
      if (typeof value.error === 'string' && value.error) return value.error;
      if (typeof value.detail === 'string' && value.detail) return value.detail;
      if (Array.isArray(value)) return value.map(textOf).join('；');
      try { return JSON.stringify(value); } catch (e) { return String(value); }
    }
    return String(value);
  }

  function makeRequestId(prefix) {
    var id = '';
    try {
      if (window.crypto && typeof window.crypto.randomUUID === 'function') {
        id = window.crypto.randomUUID();
      }
    } catch (e) { id = ''; }
    if (!id) {
      try {
        if (window.crypto && typeof window.crypto.getRandomValues === 'function') {
          var bytes = new Uint8Array(16);
          window.crypto.getRandomValues(bytes);
          id = Array.prototype.map.call(bytes, function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
        }
      } catch (e2) { id = ''; }
    }
    if (!id) {
      id = 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
        var r = Math.random() * 16 | 0;
        var v = c === 'x' ? r : (r & 0x3 | 0x8);
        return v.toString(16);
      });
    }
    return 'ui-' + (prefix || 'run') + '-' + id;
  }

  /* ------------------------------------------------------------------ */
  /* API helper                                                         */
  /* ------------------------------------------------------------------ */

  class ApiError extends Error {
    constructor(message, info) {
      super(message);
      this.name = 'ApiError';
      info = info || {};
      this.status = info.status || 0;
      this.code = info.code || '';
      this.findings = Array.isArray(info.findings) ? info.findings : [];
      this.details = info.details !== undefined ? info.details : null;
      this.network = !!info.network;
    }
  }

  function extractErrorMessage(data, status) {
    if (data && typeof data === 'object') {
      var e = data.error;
      if (e && typeof e === 'object' && typeof e.message === 'string' && e.message.trim()) return e.message;
      if (typeof e === 'string' && e.trim()) return e;
      if (typeof data.message === 'string' && data.message.trim()) return data.message;
      var d = data.detail;
      if (typeof d === 'string' && d.trim()) return d;
      if (Array.isArray(d)) {
        var parts = d.map(function (item) {
          if (item && typeof item === 'object') {
            var loc = Array.isArray(item.loc) ? item.loc.join('.') : (item.loc || '');
            return (loc ? loc + '：' : '') + (item.msg || textOf(item));
          }
          return String(item);
        });
        if (parts.length) return parts.join('；');
      }
      if (d && typeof d === 'object') {
        try { return JSON.stringify(d); } catch (e2) { /* fall through */ }
      }
    }
    return '请求失败（HTTP ' + status + '）';
  }

  function extractErrorCode(data) {
    if (data && typeof data === 'object' && data.error && typeof data.error === 'object') {
      return typeof data.error.code === 'string' ? data.error.code : '';
    }
    return '';
  }

  function extractErrorFindings(data) {
    if (data && typeof data === 'object' && data.error && typeof data.error === 'object' && Array.isArray(data.error.findings)) {
      return data.error.findings;
    }
    return [];
  }

  function extractErrorDetails(data) {
    if (data && typeof data === 'object' && data.error && typeof data.error === 'object' && data.error.details !== undefined) {
      return data.error.details;
    }
    return null;
  }

  function findingLines(findings) {
    if (!Array.isArray(findings)) return [];
    return findings.map(function (f) {
      if (f === null || f === undefined) return '';
      if (typeof f === 'string') return f;
      if (typeof f !== 'object') return String(f);
      var sev = f.severity ? String(f.severity).toUpperCase() : '';
      var id = f.finding_id || f.gate || f.code || f.check || '';
      var obs = textOf(f.observation || f.message || f.reason || f.required_fix || f);
      var fix = (f.required_fix && f.observation && f.required_fix !== f.observation) ? '（修复：' + textOf(f.required_fix) + '）' : '';
      var line = (sev ? '[' + sev + '] ' : '') + (id ? id + '：' : '') + obs + fix;
      return line.trim();
    }).filter(function (line) { return !!line; });
  }

  function apiFetch(url, options) {
    var opts = {};
    if (options) {
      Object.keys(options).forEach(function (k) { opts[k] = options[k]; });
    }
    opts.method = String(opts.method || 'GET').toUpperCase();
    var headers = {};
    headers['Accept'] = 'application/json';
    if (opts.headers) {
      Object.keys(opts.headers).forEach(function (k) { headers[k] = opts.headers[k]; });
    }
    if (opts.body !== undefined && opts.body !== null && typeof opts.body !== 'string') {
      opts.body = JSON.stringify(opts.body);
    }
    if (opts.body !== undefined && opts.body !== null) {
      var hasCT = Object.keys(headers).some(function (k) { return k.toLowerCase() === 'content-type'; });
      if (!hasCT) headers['Content-Type'] = 'application/json';
    }
    opts.headers = headers;
    opts.cache = 'no-store';

    return fetch(url, opts).then(function (res) {
      return res.text().then(function (text) { return { res: res, text: text }; }, function () { return { res: res, text: '' }; });
    }, function (netErr) {
      throw new ApiError('无法连接本地服务（' + (netErr && netErr.message ? netErr.message : '网络错误') + '）', { network: true });
    }).then(function (result) {
      var res = result.res;
      var text = result.text;
      var data = null;
      if (text) {
        try { data = JSON.parse(text); } catch (e) { data = null; }
      }
      if (!res.ok) {
        throw new ApiError(extractErrorMessage(data, res.status), {
          status: res.status,
          code: extractErrorCode(data),
          findings: extractErrorFindings(data),
          details: extractErrorDetails(data)
        });
      }
      if (data === null && text) return { raw: text };
      return data;
    });
  }

  /* ------------------------------------------------------------------ */
  /* Shared DOM building blocks                                         */
  /* ------------------------------------------------------------------ */

  function makeTable(headers, rows) {
    var headRow = h('tr', {}, headers.map(function (label) {
      return h('th', { scope: 'col', text: label });
    }));
    var tbody = h('tbody');
    rows.forEach(function (row) {
      var tr = h('tr');
      row.forEach(function (cell) {
        var td = h('td');
        if (cell && typeof cell === 'object' && !isNode(cell) && Object.prototype.hasOwnProperty.call(cell, 'content')) {
          if (cell.className) td.className = cell.className;
          appendChildren(td, cell.content);
        } else {
          appendChildren(td, cell);
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    return h('div', { className: 'table-wrap' }, h('table', { className: 'data-table' }, [h('thead', {}, headRow), tbody]));
  }

  function inlineError(title, err, hint) {
    return h('div', { className: 'inline-error', role: 'alert' }, [
      h('strong', { text: title }),
      h('span', { text: (err && err.message) ? err.message : '未知错误' }),
      hint ? h('span', { className: 'muted', text: ' ' + hint }) : null
    ]);
  }

  /* ------------------------------------------------------------------ */
  /* Navigation highlight                                               */
  /* ------------------------------------------------------------------ */

  function markActiveNav() {
    var path = window.location.pathname || '/';
    var links = document.querySelectorAll('.site-nav a[data-nav]');
    Array.prototype.forEach.call(links, function (a) {
      var target = a.getAttribute('data-nav') || '';
      if (!target) return;
      var match = false;
      if (target === '/') match = (path === '/' || path === '/index.html');
      else match = (path === target || path.indexOf(target + '/') === 0);
      if (match) {
        a.setAttribute('aria-current', 'page');
        a.classList.add('is-active');
      }
    });
  }

  /* ------------------------------------------------------------------ */
  /* Index page                                                         */
  /* ------------------------------------------------------------------ */

  function initIndexPage() {
    var errorBox = byId('index-error');
    var buttons = [byId('start-initiation'), byId('start-update')].filter(Boolean);
    if (!buttons.length) return;
    buttons.forEach(function (btn) { btn.dataset.baseDisabled = btn.disabled ? '1' : '0'; });

    var busy = false;

    function showIndexError(message, code, findings) {
      if (!errorBox) return;
      errorBox.hidden = false;
      var title = byId('index-error-title');
      if (title) title.textContent = '创建运行失败';
      var msg = byId('index-error-message');
      if (msg) msg.textContent = message || '创建运行失败';
      var codeEl = byId('index-error-code');
      if (codeEl) {
        codeEl.textContent = code ? '错误码：' + code : '';
        codeEl.hidden = !code;
      }
      var ul = byId('index-error-findings');
      if (ul) {
        clearNode(ul);
        findingLines(findings).forEach(function (line) { ul.appendChild(h('li', { text: line })); });
        ul.hidden = ul.children.length === 0;
      }
    }

    function clearIndexError() {
      if (errorBox) errorBox.hidden = true;
    }

    var dismiss = byId('index-error-dismiss');
    if (dismiss) dismiss.addEventListener('click', clearIndexError);

    function setBusy(on) {
      busy = on;
      buttons.forEach(function (btn) {
        if (on) {
          btn.disabled = true;
          btn.classList.add('is-busy');
          btn.setAttribute('aria-busy', 'true');
        } else {
          btn.classList.remove('is-busy');
          btn.removeAttribute('aria-busy');
          btn.disabled = btn.dataset.baseDisabled === '1';
          if (btn.disabled) btn.setAttribute('aria-disabled', 'true');
          else btn.removeAttribute('aria-disabled');
        }
      });
    }

    function startRun(btn, requestType) {
      if (busy) return;
      var statusId = requestType === 'update' ? 'start-update-status' : 'start-initiation-status';
      var statusEl = byId(statusId);
      clearIndexError();
      if (statusEl) {
        statusEl.textContent = '';
        statusEl.classList.remove('is-error');
      }
      var payload = {
        company_id: 'ianal',
        request_type: requestType,
        request_id: makeRequestId(requestType)
      };
      if (requestType === 'update') {
        var parentRunId = String(btn.dataset.parentRunId || '').trim();
        if (!parentRunId) {
          var needMsg = '需要先有一次已交付（DELIVERED）的首次覆盖运行，才能触发 linked update run。';
          if (statusEl) { statusEl.textContent = needMsg; statusEl.classList.add('is-error'); }
          showIndexError(needMsg, '', []);
          return;
        }
        payload.parent_run_id = parentRunId;
      }
      setBusy(true);
      if (statusEl) statusEl.textContent = requestType === 'update' ? '正在创建 linked update run…' : '正在创建首次覆盖 run…';
      apiFetch('/api/runs', { method: 'POST', body: JSON.stringify(payload) }).then(function (data) {
        var runId = data && (data.run_id || (data.state && data.state.run_id) || (data.run && data.run.run_id));
        if (!runId) throw new ApiError('服务端未返回 run_id，无法跳转到工作台。');
        if (statusEl) statusEl.textContent = data.existing ? '该事件已存在 linked run，正在跳转…' : '已创建，正在跳转到工作台…';
        window.location.assign('/runs/' + encodeURIComponent(String(runId)));
      }).catch(function (err) {
        setBusy(false);
        var message = (err && err.message) ? err.message : '创建运行失败';
        if (statusEl) {
          statusEl.textContent = '创建失败：' + message;
          statusEl.classList.add('is-error');
        }
        showIndexError(message, (err && err.code) || '', (err && err.findings) || []);
      });
    }

    buttons.forEach(function (btn) {
      var type = btn.dataset.requestType || (btn.id === 'start-update' ? 'update' : 'initiation');
      btn.addEventListener('click', function () { startRun(btn, type); });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Recorded detail page (read-only replay, no polling, no writes)      */
  /* ------------------------------------------------------------------ */

  function initRecordedDetailPage() {
    var app = byId('recorded-app');
    if (!app) return;
    var runId = app.dataset.recordedRunId || '';
    if (!runId) return;
    var frame = byId('recorded-frame');
    var base = app.dataset.memoBase || ('/recorded/' + encodeURIComponent(runId) + '/memo');
    var buttons = [byId('rec-btn-zh'), byId('rec-btn-en')].filter(Boolean);
    if (!buttons.length) return;

    function setLang(lang) {
      var code = lang === 'en' ? 'en' : 'zh';
      buttons.forEach(function (btn) {
        var on = btn.dataset.lang === code;
        btn.classList.toggle('is-active', on);
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      });
      if (frame) {
        frame.src = base + '/' + code;
        frame.title = code === 'en' ? '报告回放（English，只读快照）' : '报告回放（中文，只读快照）';
      }
    }

    buttons.forEach(function (btn) {
      btn.addEventListener('click', function () {
        var code = btn.dataset.lang === 'en' ? 'en' : 'zh';
        var current = frame ? (frame.getAttribute('src') || '') : '';
        if (current && current.indexOf(base + '/' + code) === 0) {
          // Already showing this language: just sync button states, never reload needlessly.
          buttons.forEach(function (b) {
            var on = b.dataset.lang === code;
            b.classList.toggle('is-active', on);
            b.setAttribute('aria-pressed', on ? 'true' : 'false');
          });
          return;
        }
        setLang(code);
      });
    });
    // The server renders the zh iframe src and active button by default; no initial load needed.
  }

  /* ------------------------------------------------------------------ */
  /* Run workspace                                                      */
  /* ------------------------------------------------------------------ */

  function initRunPage() {
    var app = byId('run-app');
    if (!app) return;
    var runId = app.dataset.runId || '';
    if (!runId) return;
    var API = '/api/runs/' + encodeURIComponent(runId);

    var currentRun = null;
    var currentSigs = {};
    var activeTab = 'report';
    var previewLang = 'zh';
    var pollTimer = null;
    var stopped = false;
    var started = false;
    var actionInFlight = false;
    var feedbackInFlight = false;
    var popoverToken = 0;
    var popoverAnchor = null;
    var refreshChain = Promise.resolve();

    var st = {
      preview: { attemptSig: null, appliedSig: null, loading: false, error: null, seq: 0 },
      evidence: { attemptSig: null, appliedSig: null, loading: false, error: null, data: null, byId: {}, notFound: false, promise: null },
      model: { attemptSig: null, appliedSig: null, loading: false, error: null, data: null, notFound: false, promise: null },
      review: { attemptSig: null, appliedSig: null, loading: false, error: null, data: null, notFound: false, promise: null },
      manifest: { attemptSig: null, appliedSig: null, loading: false, error: null, data: null, notFound: false, promise: null },
      reviewSummarySig: null,
      manifestSummarySig: null
    };

    /* ---------------- tiny page helpers ---------------- */

    function setText(id, text) {
      var el = byId(id);
      if (el) el.textContent = (text === null || text === undefined) ? '' : String(text);
    }

    function setHidden(id, hidden) {
      var el = byId(id);
      if (el) el.hidden = !!hidden;
    }

    function computeSigs(run) {
      var state = String(run.state || run.status || '').toUpperCase();
      var cand = (run.candidate && typeof run.candidate === 'object') ? run.candidate : {};
      var dataSig = [
        state,
        numText(run.round),
        cand.candidate_id || '',
        cand.candidate_hash || '',
        numText(run.clean_streak)
      ].join('|');
      var signoff = (run.owner_signoff && typeof run.owner_signoff === 'object') ? run.owner_signoff : {};
      var signoffSig = [signoff.status || '', signoff.signed_by || '', signoff.signed_at || ''].join('~');
      return {
        data: dataSig,
        preview: previewLang + '|' + dataSig,
        evidence: dataSig,
        model: dataSig,
        review: dataSig + '|' + numText(run.review_count),
        manifest: dataSig + '|' + signoffSig
      };
    }

    function reviewSummarySig(run) {
      try {
        return JSON.stringify({
          state: run.state || run.status || '',
          round: run.round,
          review_count: run.review_count,
          findings_summary: run.findings_summary || null,
          open_findings: run.open_findings || [],
          gate_results: run.gate_results || {},
          candidate: (run.candidate && run.candidate.candidate_id) || '',
          known_limitations: Array.isArray(run.known_limitations) ? run.known_limitations.length : 0
        });
      } catch (e) {
        return String(Date.now());
      }
    }

    /* ---------------- error box / updated-at ---------------- */

    function showRunError(message, opts) {
      opts = opts || {};
      var box = byId('run-error');
      if (!box) return;
      box.hidden = false;
      box.dataset.kind = opts.kind || 'action';
      box.classList.toggle('alert-warning', opts.kind === 'poll');
      box.classList.toggle('alert-error', opts.kind !== 'poll');
      setText('run-error-title', opts.title || (opts.kind === 'poll' ? '状态刷新失败' : '操作失败'));
      setText('run-error-message', message || '未知错误');
      var codeEl = byId('run-error-code');
      if (codeEl) {
        codeEl.textContent = opts.code ? '错误码：' + opts.code : '';
        codeEl.hidden = !opts.code;
      }
      var ul = byId('run-error-findings');
      if (ul) {
        clearNode(ul);
        findingLines(opts.findings).forEach(function (line) { ul.appendChild(h('li', { text: line })); });
        ul.hidden = ul.children.length === 0;
      }
    }

    function clearRunError(kind) {
      var box = byId('run-error');
      if (!box) return;
      if (kind && box.dataset.kind !== kind) return;
      box.hidden = true;
    }

    function updateUpdatedAt(ok, err) {
      var el = byId('run-updated-at');
      if (!el) return;
      var timeText = '';
      try { timeText = new Date().toLocaleTimeString('zh-CN', { hour12: false }); }
      catch (e) { timeText = new Date().toTimeString().slice(0, 8); }
      el.classList.toggle('is-error', ok === false);
      if (ok === false) {
        el.textContent = '最后更新 ' + timeText + ' 失败：' + ((err && err.message) || '无法连接服务') + ' · 将自动重试';
        return;
      }
      var run = currentRun;
      var state = run ? String(run.state || run.status || '').toUpperCase() : '';
      var bits = ['最后更新 ' + timeText];
      if (run && run.state_revision !== undefined && run.state_revision !== null) bits.push('rev ' + run.state_revision);
      if (stopped || TERMINAL_STATES.indexOf(state) !== -1) bits.push('终态，已停止自动刷新');
      else if (document.hidden) bits.push('页面不可见，已暂停自动刷新');
      else bits.push('每 1.5 秒自动刷新');
      el.textContent = bits.join(' · ');
    }

    /* ---------------- header / stepper / budgets ---------------- */

    function renderParentLink(parentRunId) {
      var el = byId('run-parent');
      if (!el) return;
      clearNode(el);
      if (parentRunId) {
        el.appendChild(h('a', { href: '/runs/' + encodeURIComponent(String(parentRunId)) }, h('code', { text: String(parentRunId) })));
      } else {
        el.appendChild(document.createTextNode('—（初始运行）'));
      }
    }

    function renderUpdateInfo(run) {
      var el = byId('run-update-info');
      if (!el) return;
      var u = run.update;
      if (u && typeof u === 'object' && (u.event_title || u.event_type || u.available_at)) {
        clearNode(el);
        el.appendChild(document.createTextNode('更新事件：'));
        if (u.event_title) el.appendChild(h('strong', { text: String(u.event_title) }));
        var bits = [];
        if (u.available_at) bits.push('available_at ' + u.available_at);
        if (u.published_at) bits.push('published_at ' + u.published_at);
        if (u.parent_run_id) bits.push('母运行 ' + u.parent_run_id);
        if (bits.length) el.appendChild(document.createTextNode((u.event_title ? ' · ' : '') + bits.join(' · ')));
        el.hidden = false;
      } else {
        clearNode(el);
        el.hidden = true;
      }
    }

    function renderStepper(state, run) {
      var stepper = byId('stepper');
      if (stepper) {
        var idx = MAIN_STEPS.indexOf(state);
        var pausedIdx = -1;
        if (state === 'PAUSED') {
          pausedIdx = MAIN_STEPS.indexOf(String(run.resume_state || '').toUpperCase());
        }
        Array.prototype.forEach.call(stepper.querySelectorAll('.step'), function (li, i) {
          var done = false;
          var active = false;
          var paused = false;
          if (idx >= 0) {
            if (state === 'DELIVERED') {
              done = i <= idx;
              active = i === idx;
            } else {
              done = i < idx;
              active = i === idx;
            }
          } else if (pausedIdx >= 0) {
            done = i < pausedIdx;
            paused = i === pausedIdx;
          }
          li.classList.toggle('is-done', done);
          li.classList.toggle('is-active', active);
          li.classList.toggle('is-paused', paused);
          if (active) li.setAttribute('aria-current', 'step');
          else li.removeAttribute('aria-current');
        });
      }

      var specialEl = byId('run-special-state');
      if (specialEl) {
        clearNode(specialEl);
        var specialText = '';
        var specialClass = '';
        if (state === 'PAUSED') {
          specialText = '已暂停 · PAUSED' + (run.resume_state ? '（恢复后回到 ' + run.resume_state + '）' : '');
          specialClass = 'badge-paused';
        } else if (state === 'EXHAUSTED') {
          specialText = '预算耗尽 · EXHAUSTED（非完成）';
          specialClass = 'badge-exhausted';
        } else if (state === 'CANCELLED') {
          specialText = '已取消 · CANCELLED（终态）';
          specialClass = 'badge-cancelled';
        }
        if (specialText) {
          specialEl.appendChild(h('span', { className: 'badge badge-state ' + specialClass, text: specialText }));
          specialEl.hidden = false;
        } else {
          specialEl.hidden = true;
        }
      }
    }

    function setBar(id, cur, max) {
      var el = byId(id);
      if (!el) return;
      var n1 = Number(cur);
      var n2 = Number(max);
      var pct = (isFinite(n1) && isFinite(n2) && n2 > 0) ? Math.max(0, Math.min(100, (n1 / n2) * 100)) : 0;
      el.style.width = pct.toFixed(1) + '%';
      var bar = el.parentElement;
      if (bar && bar.getAttribute('role') === 'progressbar') bar.setAttribute('aria-valuenow', String(Math.round(pct)));
    }

    function renderBudgets(run, state) {
      var b = (run.budgets && typeof run.budgets === 'object') ? run.budgets : {};
      var lim = (b.limits && typeof b.limits === 'object') ? b.limits : {};
      var rounds = b.rounds_started;
      var maxRounds = lim.max_rounds;
      var tools = b.tool_calls_current_round;
      var maxTools = lim.max_tool_calls_per_round;
      var active = b.active_seconds;
      var maxActive = lim.max_total_active_seconds;
      setText('budget-rounds', numText(rounds) + ' / ' + numText(maxRounds));
      setText('budget-llm-calls', numText(b.llm_calls));
      setText('budget-llm-seconds', secText(b.llm_seconds));
      setText('budget-tool-calls', numText(tools) + ' / ' + numText(maxTools));
      setText('budget-active-seconds', secText(active) + ' / ' + secText(maxActive) + ' 秒');
      setText('budget-clean-streak', numText(run.clean_streak));
      var roundVal = (b.round !== undefined && b.round !== null) ? b.round : run.round;
      setText('budget-round', numText(roundVal));
      setBar('bar-rounds', rounds, maxRounds);
      setBar('bar-tools', tools, maxTools);
      setBar('bar-active', active, maxActive);
      var pr = byId('budget-pause-requested');
      if (pr) pr.hidden = !(run.pause_requested && state !== 'PAUSED' && TERMINAL_STATES.indexOf(state) === -1);
    }

    /* ---------------- actions ---------------- */

    function updateActionButtons(run) {
      var state = run ? String(run.state || run.status || '').toUpperCase() : '';
      var active = ['READY', 'GENERATING', 'REVIEWING'].indexOf(state) !== -1;
      var paused = state === 'PAUSED';
      var awaiting = state === 'AWAITING_APPROVAL';
      var pauseRequested = !!(run && run.pause_requested);
      var showPause = ((active || awaiting) && !pauseRequested);
      var showResume = paused;
      var showCancel = active || paused || awaiting;
      var showApprove = awaiting;
      var showReject = awaiting;

      setHidden('btn-pause', !showPause);
      setHidden('btn-resume', !showResume);
      setHidden('btn-cancel', !showCancel);
      setHidden('btn-approve', !showApprove);
      setHidden('reject-group', !showReject);

      var disableAll = actionInFlight || !run;
      ['btn-pause', 'btn-resume', 'btn-cancel', 'btn-approve', 'btn-reject'].forEach(function (id) {
        var b = byId(id);
        if (!b) return;
        b.disabled = disableAll;
        if (disableAll) b.setAttribute('aria-busy', 'true');
        else b.removeAttribute('aria-busy');
      });

      var note = byId('run-actions-note');
      if (!note) return;
      var text = '';
      if (!run) text = '';
      else if (paused) text = '已暂停（暂停时长不计入 active 时间）。点击「恢复」将先对账状态 / 备份 / trace / 候选哈希；对账不通过会保持 PAUSED 并显示原因。';
      else if (awaiting) text = '等待 Owner 签核：「批准交付」记录签核（signed_by=Owner）并触发 G-MAN-01 最终校验，通过后导出 output/<run_id>/ 并进入 DELIVERED；「要求修改」必须填写意见并进入下一轮修复；也可「暂停」或「取消」。';
      else if (active) {
        text = pauseRequested
          ? '已请求暂停：当前步骤完成并提交检查点后进入 PAUSED（不打断在途调用）。仍可「取消」本次运行。'
          : '运行进行中：「暂停」设置暂停请求并在安全边界生效；「取消」将立即终止本次运行（CANCELLED，终态）。重复或非法请求由服务端状态守卫拒绝（409）。';
      } else if (state === 'DELIVERED') text = '已交付（终态）：产物已导出，可在「交付清单」标签页查看只读产物链接；无可用操作按钮。';
      else if (state === 'EXHAUSTED') text = '预算耗尽（终态，非完成）：本次运行未交付；无可用操作按钮。';
      else if (state === 'CANCELLED') text = '已取消（终态）：无可用操作按钮；后续信息请通过新的 linked update run 处理。';
      else text = '当前状态无可用操作。';
      note.textContent = text;
    }

    /* ---------------- findings summary ---------------- */

    function sevSort(a, b) {
      var order = { BLOCKER: 0, MAJOR: 1, MINOR: 2, NOTE: 3 };
      var oa = Object.prototype.hasOwnProperty.call(order, a) ? order[a] : 9;
      var ob = Object.prototype.hasOwnProperty.call(order, b) ? order[b] : 9;
      if (oa !== ob) return oa - ob;
      return a < b ? -1 : (a > b ? 1 : 0);
    }

    function renderFindingsSummary(run, state) {
      var fs = (run.findings_summary && typeof run.findings_summary === 'object') ? run.findings_summary : {};
      var openList = Array.isArray(run.open_findings) ? run.open_findings.filter(function (f) { return f && typeof f === 'object'; }) : [];
      var openCount = (fs.open_count !== undefined && fs.open_count !== null) ? fs.open_count : openList.length;
      var blocking = fs.blocking_open;
      if (blocking === undefined || blocking === null) {
        blocking = openList.filter(function (f) {
          var s = String(f.severity || '').toUpperCase();
          return s === 'BLOCKER' || s === 'MAJOR';
        }).length;
      }
      setText('findings-open-count', numText(openCount));
      setText('findings-blocking-count', numText(blocking));
      var wrap = byId('findings-blocking-wrap');
      if (wrap) wrap.classList.toggle('has-blocking', Number(blocking) > 0);

      var sevEl = byId('findings-by-severity');
      if (sevEl) {
        clearNode(sevEl);
        var bySev = (fs.by_severity && typeof fs.by_severity === 'object') ? fs.by_severity : {};
        var keys = Object.keys(bySev).filter(function (k) { return Number(bySev[k]) > 0; }).sort(sevSort);
        if (!keys.length && openList.length) {
          var derived = {};
          openList.forEach(function (f) {
            var sev = String(f.severity || 'UNKNOWN').toUpperCase();
            derived[sev] = (derived[sev] || 0) + 1;
          });
          keys = Object.keys(derived).sort(sevSort);
          bySev = derived;
        }
        if (keys.length) {
          keys.forEach(function (k) {
            sevEl.appendChild(h('span', { className: 'chip chip-' + k.toLowerCase(), text: k + ' × ' + bySev[k] }));
          });
        } else {
          sevEl.appendChild(h('span', { className: 'muted', text: '无未解决 findings' }));
        }
      }

      var knownLimitations = (fs.known_limitations !== undefined && fs.known_limitations !== null)
        ? fs.known_limitations
        : (Array.isArray(run.known_limitations) ? run.known_limitations.length : 0);
      setText('findings-known-limitations', numText(knownLimitations) + ' 条（MINOR 记为已知限制）');

      var errRow = byId('findings-last-error-row');
      var errEl = byId('findings-last-error');
      if (run.last_error) {
        if (errRow) errRow.hidden = false;
        if (errEl) errEl.textContent = lastErrorText(run.last_error);
      } else {
        if (errRow) errRow.hidden = true;
        if (errEl) errEl.textContent = '';
      }

      var pauseRow = byId('findings-pause-row');
      var pauseEl = byId('findings-pause-info');
      var pauseText = '';
      if (state === 'PAUSED') {
        pauseText = '已暂停' + (run.resume_state ? '，恢复后回到 ' + run.resume_state : '');
      } else if (run.pause_requested) {
        pauseText = '已请求暂停（等待安全边界生效）';
      }
      if (pauseText) {
        if (pauseRow) pauseRow.hidden = false;
        if (pauseEl) pauseEl.textContent = pauseText;
      } else {
        if (pauseRow) pauseRow.hidden = true;
        if (pauseEl) pauseEl.textContent = '';
      }
    }

    function renderReviewCount(run) {
      var el = byId('tab-review-count');
      if (!el) return;
      var fs = run.findings_summary || {};
      var count = (fs.open_count !== undefined && fs.open_count !== null)
        ? Number(fs.open_count)
        : (Array.isArray(run.open_findings) ? run.open_findings.length : 0);
      if (!isFinite(count)) count = 0;
      if (count > 0) {
        el.textContent = String(count);
        el.hidden = false;
      } else {
        el.textContent = '';
        el.hidden = true;
      }
    }

    /* ================================================================ */
    /* Report preview + citation popover                                 */
    /* ================================================================ */

    function isPreviewable(run) {
      if (!run) return false;
      var state = String(run.state || run.status || '').toUpperCase();
      if (PREVIEW_STATES.indexOf(state) === -1) return false;
      if (state === 'DELIVERED') return true;
      var cand = run.candidate;
      return !!(cand && typeof cand === 'object' && (cand.candidate_id || cand.candidate_hash));
    }

    function setReportStatus(text, kind) {
      var el = byId('report-status');
      if (!el) return;
      el.textContent = text || '';
      el.className = 'report-status' + (kind ? ' is-' + kind : '');
    }

    function setReportPlaceholder(show, note) {
      var ph = byId('report-placeholder');
      var wrap = byId('report-frame-wrap');
      if (ph) ph.hidden = !show;
      if (wrap) wrap.hidden = !!show;
      if (note !== undefined) setText('report-placeholder-note', note);
    }

    function clearReportFrame() {
      var frame = byId('report-frame');
      if (frame) frame.src = 'about:blank';
    }

    function loadPreview(force, manual) {
      if (!currentRun) return;
      var sig = currentSigs.preview || '';
      var p = st.preview;
      if (!force) {
        if (p.attemptSig === sig) {
          if (!(manual && p.error && !p.loading)) return;
        }
      }
      var seq = ++p.seq;
      p.attemptSig = sig;
      p.loading = true;
      p.error = null;
      var lang = previewLang;
      var langLabel = lang === 'en' ? 'English（en）' : '中文（zh）';

      if (!isPreviewable(currentRun)) {
        p.loading = false;
        p.appliedSig = null;
        p.error = null;
        clearReportFrame();
        setReportPlaceholder(true, '当候选冻结进入评审（REVIEWING）后，可在此预览中英文报告；点击文中 [EV-001] 引用可查看证据详情。');
        setReportStatus('尚无候选报告（等待生成）', '');
        return;
      }

      setReportStatus(langLabel + ' 预览加载中…', '');
      var url = API + '/preview/' + lang;
      fetch(url, { method: 'GET', cache: 'no-store', headers: { 'Accept': 'text/html' } }).then(function (res) {
        if (seq !== p.seq) return false;
        if (!res.ok) {
          throw new ApiError('预览暂不可用（HTTP ' + res.status + '）', { status: res.status });
        }
        return res.text().then(function () { return true; });
      }).then(function (done) {
        if (!done || seq !== p.seq) return;
        p.loading = false;
        p.error = null;
        p.appliedSig = sig;
        setReportPlaceholder(false);
        var frame = byId('report-frame');
        if (frame) {
          frame.src = url + '?v=' + encodeURIComponent(sig) + '&_=' + Date.now();
        }
        setReportStatus('已加载 ' + langLabel + ' 预览 · 点击 [EV-001] 查看证据', 'ok');
      }).catch(function (err) {
        if (seq !== p.seq) return;
        p.loading = false;
        p.error = err || new ApiError('预览加载失败');
        p.appliedSig = null;
        clearReportFrame();
        var detail = (err && err.status) ? 'HTTP ' + err.status : ((err && err.message) || '加载失败');
        setReportPlaceholder(true, '预览暂不可用（' + detail + '）。候选报告可能尚未就绪或尚未提供预览；可切换标签或点击「刷新预览」重试。');
        setReportStatus('预览加载失败：' + ((err && err.message) || '未知错误'), 'error');
      });
    }

    function bindReportFrame(frame) {
      var doc = null;
      try { doc = frame.contentDocument || (frame.contentWindow && frame.contentWindow.document); }
      catch (e) { doc = null; }
      if (!doc) return;
      doc.addEventListener('click', function (ev) {
        var a = null;
        try { a = (ev.target && ev.target.closest) ? ev.target.closest('a') : null; }
        catch (e) { a = null; }
        if (!a) { closeCitationPopover(); return; }
        var evId = String(a.getAttribute('data-evidence-id') || '').trim();
        var href = a.getAttribute('href') || '';
        var isCitation = !!evId || (a.classList && a.classList.contains('citation'));
        if (isCitation) {
          ev.preventDefault();
          openCitationPopover(evId, a, frame);
          return;
        }
        if (/^https?:\/\//i.test(href)) {
          ev.preventDefault();
          closeCitationPopover();
          try { window.open(href, '_blank', 'noopener'); } catch (e2) { /* ignore */ }
          return;
        }
        // In-document anchor links (e.g. #ev-000001): allow default navigation, close popover.
        closeCitationPopover();
      });
      doc.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape' || ev.key === 'Esc') closeCitationPopover();
      });
      doc.addEventListener('scroll', function () { closeCitationPopover(); }, true);
    }

    function getPopover() {
      return byId('citation-popover');
    }

    function closeCitationPopover() {
      var pop = getPopover();
      if (!pop || pop.hidden) return;
      pop.hidden = true;
      popoverToken++;
      popoverAnchor = null;
    }

    function setPopoverStatus(text, kind) {
      var el = byId('cp-status');
      if (!el) return;
      el.textContent = text || '';
      el.className = 'cp-status' + (kind ? ' is-' + kind : '');
      el.hidden = !text;
    }

    function positionPopover(pop, anchor) {
      if (!pop || !anchor) return;
      pop.style.left = '0px';
      pop.style.top = '0px';
      var rect = pop.getBoundingClientRect();
      var vw = window.innerWidth || document.documentElement.clientWidth;
      var vh = window.innerHeight || document.documentElement.clientHeight;
      var margin = 10;
      var maxLeft = Math.max(margin, vw - rect.width - margin);
      var maxTop = Math.max(margin, vh - rect.height - margin);
      var left = anchor.x;
      if (left > maxLeft) left = maxLeft;
      if (left < margin) left = margin;
      var top = anchor.bottom + 8;
      if (top > maxTop) {
        var above = anchor.top - rect.height - 8;
        top = (above >= margin) ? above : maxTop;
      }
      if (top > maxTop) top = maxTop;
      if (top < margin) top = margin;
      pop.style.left = Math.round(left) + 'px';
      pop.style.top = Math.round(top) + 'px';
    }

    function hidePopoverDetails() {
      var details = byId('cp-details');
      if (details) details.hidden = true;
      var wrap = byId('cp-source-wrap');
      if (wrap) wrap.hidden = true;
    }

    function renderPopoverMissing(id) {
      hidePopoverDetails();
      setPopoverStatus('未在证据库中找到 ' + (displayEvidenceId(id) || '该引用') + '（证据可能尚未入库或引用 ID 不匹配）。', 'error');
      var pop = getPopover();
      if (pop && popoverAnchor) positionPopover(pop, popoverAnchor);
    }

    function renderPopoverError(err) {
      hidePopoverDetails();
      setPopoverStatus('无法加载证据库：' + ((err && err.message) || '未知错误'), 'error');
      var pop = getPopover();
      if (pop && popoverAnchor) positionPopover(pop, popoverAnchor);
    }

    function renderPopoverItem(id, item) {
      setText('cp-evidence-id', displayEvidenceId(item.evidence_id || id) || 'EV-?');
      setText('cp-source-id', item.source_id || '—');
      var docBits = [];
      if (item.doc_type) docBits.push(String(item.doc_type));
      if (item.fiscal_period) docBits.push(String(item.fiscal_period));
      if (item.is_estimate === true) docBits.push('估算 / 假设（is_estimate=true）');
      setText('cp-doc', docBits.length ? docBits.join(' · ') : '—');
      setText('cp-quote', item.quote || '—');
      setText('cp-locator', locatorText(item.locator));
      setText('cp-published-at', item.published_at || '—');
      setText('cp-available-at', item.available_at || '—');
      var link = byId('cp-source-link');
      var urlEl = byId('cp-source-url');
      var wrap = byId('cp-source-wrap');
      var safe = safeHttpUrl(item.source_url);
      if (safe) {
        if (link) {
          link.setAttribute('href', safe);
          link.textContent = '打开公开来源（新窗口）';
          link.hidden = false;
        }
        if (urlEl) urlEl.textContent = safe;
        if (wrap) wrap.hidden = false;
      } else {
        if (link) { link.removeAttribute('href'); link.hidden = true; }
        if (urlEl) urlEl.textContent = '（无有效 http/https 来源链接）';
        if (wrap) wrap.hidden = false;
      }
      var details = byId('cp-details');
      if (details) details.hidden = false;
      setPopoverStatus('', '');
      var pop = getPopover();
      if (pop && popoverAnchor) positionPopover(pop, popoverAnchor);
    }

    function openCitationPopover(evidenceId, anchorEl, frame) {
      var pop = getPopover();
      if (!pop) return;
      var id = String(evidenceId || '').trim().toUpperCase();
      var anchorRect = anchorEl.getBoundingClientRect();
      var frameRect = frame.getBoundingClientRect();
      popoverAnchor = {
        x: frameRect.left + (frame.clientLeft || 0) + anchorRect.left,
        top: frameRect.top + (frame.clientTop || 0) + anchorRect.top,
        bottom: frameRect.top + (frame.clientTop || 0) + anchorRect.bottom
      };
      var token = ++popoverToken;
      hidePopoverDetails();
      setText('cp-evidence-id', displayEvidenceId(id) || 'EV-?');
      setPopoverStatus('正在加载证据 ' + displayEvidenceId(id) + ' …', '');
      pop.hidden = false;
      positionPopover(pop, popoverAnchor);
      loadEvidence(false, false).then(function () {
        if (token !== popoverToken || pop.hidden) return;
        if (st.evidence.error) { renderPopoverError(st.evidence.error); return; }
        var item = st.evidence.byId ? st.evidence.byId[id] : null;
        if (!item) { renderPopoverMissing(id); return; }
        renderPopoverItem(id, item);
      });
    }

    /* ================================================================ */
    /* Evidence tab (shared cache for popover)                           */
    /* ================================================================ */

    function extractEvidenceItems(data) {
      if (Array.isArray(data)) return data;
      if (!data || typeof data !== 'object') return [];
      if (Array.isArray(data.evidence_items)) return data.evidence_items;
      if (Array.isArray(data.items)) return data.items;
      if (Array.isArray(data.evidence)) return data.evidence;
      if (data.evidence && typeof data.evidence === 'object') {
        var nested = data.evidence;
        if (Array.isArray(nested.evidence_items)) return nested.evidence_items;
        if (Array.isArray(nested.items)) return nested.items;
        if (Array.isArray(nested.evidence)) return nested.evidence;
      }
      if (data.index && typeof data.index === 'object' && Array.isArray(data.index.evidence_items)) return data.index.evidence_items;
      return [];
    }

    function loadEvidence(force, manual) {
      var sig = currentSigs.evidence || '';
      var s = st.evidence;
      if (!force) {
        if (s.appliedSig === sig && sig) {
          if (activeTab === 'evidence' && manual) renderEvidenceTable();
          return Promise.resolve();
        }
        if (s.loading && s.attemptSig === sig) {
          if (activeTab === 'evidence' && manual) renderEvidenceTable();
          return s.promise || Promise.resolve();
        }
        if (s.attemptSig === sig && s.error && !manual) return Promise.resolve();
      }
      s.attemptSig = sig;
      s.loading = true;
      s.error = null;
      s.notFound = false;
      s.data = null;
      s.byId = {};
      if (activeTab === 'evidence') renderEvidenceTable();
      s.promise = apiFetch(API + '/evidence').then(function (data) {
        if (s.attemptSig !== sig) return;
        var items = extractEvidenceItems(data).filter(function (it) { return it && typeof it === 'object'; });
        var byId = {};
        items.forEach(function (it) {
          if (it.evidence_id) byId[String(it.evidence_id).trim().toUpperCase()] = it;
        });
        s.data = items;
        s.byId = byId;
        s.loading = false;
        s.error = null;
        s.notFound = false;
        s.appliedSig = sig;
        if (activeTab === 'evidence') renderEvidenceTable();
      }).catch(function (err) {
        if (s.attemptSig !== sig) return;
        s.loading = false;
        if (err && (err.status === 404 || err.status === 409)) {
          s.notFound = true;
          s.data = [];
          s.byId = {};
          s.error = null;
          s.appliedSig = sig;
        } else {
          s.error = err;
          s.data = null;
          s.byId = {};
          s.appliedSig = null;
        }
        if (activeTab === 'evidence') renderEvidenceTable();
      });
      return s.promise;
    }

    function renderEvidenceTable() {
      var wrap = byId('evidence-table-wrap');
      if (!wrap) return;
      var s = st.evidence;
      clearNode(wrap);
      if (s.loading) {
        wrap.appendChild(h('p', { className: 'loading-state', text: '正在加载证据库…' }));
        return;
      }
      if (s.error) {
        wrap.appendChild(inlineError('证据库加载失败', s.error, '可再次点击「证据库」标签重试。'));
        return;
      }
      var items = Array.isArray(s.data) ? s.data : [];
      if (!items.length) {
        wrap.appendChild(h('p', { className: 'empty-state', text: '尚无证据（等待生成）' }));
        return;
      }
      wrap.appendChild(h('p', { className: 'panel-desc evidence-count', text: '共 ' + items.length + ' 条证据（公开来源短摘录，origin=public）。' }));
      var rows = items.map(function (it) {
        var quoteNode = h('div', {}, document.createTextNode(it.quote || '—'));
        if (it.is_estimate === true) {
          quoteNode.appendChild(h('div', {}, h('span', { className: 'badge badge-est', text: '估算 / 假设 is_estimate=true' })));
        }
        return [
          h('code', { text: displayEvidenceId(it.evidence_id) || '—' }),
          h('code', { text: it.source_id || '—' }),
          h('span', { text: (it.fiscal_period || '—') + ' / ' + (it.doc_type || '—') }),
          { content: quoteNode, className: 'cell-quote' },
          { content: h('span', { className: 'mono', text: locatorText(it.locator) }), className: 'cell-locator' },
          h('span', { className: 'nowrap', text: it.available_at || '—' }),
          makeSourceLink(it.source_url, '打开来源')
        ];
      });
      wrap.appendChild(makeTable(
        ['证据 ID evidence_id', '来源 source_id', '期间 / 文档类型', '引文 quote', '定位 locator', 'available_at', '来源链接'],
        rows
      ));
    }

    /* ================================================================ */
    /* Model tab                                                         */
    /* ================================================================ */

    function extractRegistry(data) {
      if (!data || typeof data !== 'object' || Array.isArray(data)) return null;
      if (Array.isArray(data.figures) || data.target_price || Array.isArray(data.assumptions) || Array.isArray(data.tables)) return data;
      if (data.registry && typeof data.registry === 'object') return data.registry;
      if (data.model && typeof data.model === 'object' && !Array.isArray(data.model)) return data.model;
      if (data.outputs && typeof data.outputs === 'object' && !Array.isArray(data.outputs)) return data.outputs;
      return data;
    }

    function loadModel(force, manual) {
      var sig = currentSigs.model || '';
      var s = st.model;
      if (!force) {
        if (s.appliedSig === sig && sig) {
          if (activeTab === 'model' && manual) renderModelView();
          return Promise.resolve();
        }
        if (s.loading && s.attemptSig === sig) {
          if (activeTab === 'model' && manual) renderModelView();
          return s.promise || Promise.resolve();
        }
        if (s.attemptSig === sig && s.error && !manual) return Promise.resolve();
      }
      s.attemptSig = sig;
      s.loading = true;
      s.error = null;
      s.notFound = false;
      s.data = null;
      if (activeTab === 'model') renderModelView();
      s.promise = apiFetch(API + '/model').then(function (data) {
        if (s.attemptSig !== sig) return;
        s.data = extractRegistry(data);
        s.loading = false;
        s.error = null;
        s.notFound = false;
        s.appliedSig = sig;
        if (activeTab === 'model') renderModelView();
      }).catch(function (err) {
        if (s.attemptSig !== sig) return;
        s.loading = false;
        if (err && (err.status === 404 || err.status === 409)) {
          s.notFound = true;
          s.data = null;
          s.error = null;
          s.appliedSig = sig;
        } else {
          s.error = err;
          s.data = null;
          s.appliedSig = null;
        }
        if (activeTab === 'model') renderModelView();
      });
      return s.promise;
    }

    function renderModelView() {
      var root = byId('model-view');
      if (!root) return;
      var s = st.model;
      clearNode(root);
      if (s.loading) {
        root.appendChild(h('p', { className: 'loading-state', text: '正在加载模型输出…' }));
        return;
      }
      if (s.error) {
        root.appendChild(inlineError('模型输出加载失败', s.error, '可再次点击「模型与目标价」标签重试。'));
        return;
      }
      var reg = (s.data && typeof s.data === 'object') ? s.data : null;
      if (!reg || s.notFound) {
        root.appendChild(h('p', { className: 'empty-state', text: '尚无模型输出（等待生成）' }));
        return;
      }
      var figures = Array.isArray(reg.figures) ? reg.figures.filter(function (f) { return f && typeof f === 'object'; }) : [];
      var assumptions = Array.isArray(reg.assumptions) ? reg.assumptions.filter(function (a) { return a && typeof a === 'object'; }) : [];
      var tables = Array.isArray(reg.tables) ? reg.tables.filter(function (t) { return t && typeof t === 'object'; }) : [];
      var figMap = {};
      figures.forEach(function (f) { if (f.figure_id) figMap[String(f.figure_id)] = f; });

      var tp = (reg.target_price && typeof reg.target_price === 'object') ? reg.target_price : {};
      var hasTp = !!(tp.display || (tp.value !== undefined && tp.value !== null) || tp.figure_id);
      if (!hasTp && figMap['FIG-TARGET-PRICE']) {
        tp = figMap['FIG-TARGET-PRICE'];
        hasTp = true;
      }
      if (!figures.length && !assumptions.length && !tables.length && !hasTp) {
        root.appendChild(h('p', { className: 'empty-state', text: '尚无模型输出（等待生成）' }));
        return;
      }

      var metaBits = [];
      if (reg.as_of) metaBits.push('as_of ' + reg.as_of);
      if (reg.currency) metaBits.push('币种 ' + reg.currency);
      if (reg.units) metaBits.push('单位 ' + reg.units);
      if (metaBits.length) {
        root.appendChild(h('div', { className: 'model-meta-row' }, metaBits.map(function (bit) {
          return h('span', { className: 'chip', text: bit });
        })));
      }

      /* --- target price highlight card --- */
      if (hasTp) {
        var display = tp.display || ((tp.value !== undefined && tp.value !== null) ? String(tp.value) + (tp.unit ? ' ' + tp.unit : '') : '—');
        var ratingText = (tp.rating === null || tp.rating === undefined) ? 'rating = null（无评级）' : 'rating = ' + String(tp.rating);
        var tpMetaBits = [];
        if (tp.figure_id) tpMetaBits.push(String(tp.figure_id));
        if (tp.metric) tpMetaBits.push(String(tp.metric));
        if (tp.period) tpMetaBits.push(String(tp.period));
        if (tp.unit) tpMetaBits.push(String(tp.unit));
        var chips = [
          h('span', { className: 'badge badge-ok', text: ratingText }),
          h('span', { className: 'badge badge-neutral', text: '演示性模型输出' })
        ];
        if (tp.is_illustrative === true) chips.push(h('span', { className: 'badge badge-info', text: 'is_illustrative = true' }));
        var aidList = Array.isArray(tp.assumption_ids) ? tp.assumption_ids : [];
        var aidChips = [h('span', { className: 'muted small', text: '关键假设：' })];
        if (aidList.length) {
          aidList.forEach(function (a) { aidChips.push(h('code', { text: String(a) })); });
        } else {
          aidChips.push(h('span', { className: 'muted', text: '—' }));
        }
        root.appendChild(h('section', { className: 'tp-card', 'aria-label': '演示性目标价' }, [
          h('div', { className: 'tp-main' }, [
            h('span', { className: 'tp-label', text: '演示性目标价 · Illustrative Target Price' }),
            h('div', { className: 'tp-value', text: display }),
            h('div', { className: 'tp-meta', text: tpMetaBits.join(' · ') || '—' })
          ]),
          h('div', { className: 'tp-side' }, [
            h('div', { className: 'tp-chips' }, chips),
            h('p', { className: 'tp-method' }, [h('strong', { text: '方法：' }), document.createTextNode(tp.method ? String(tp.method) : '—')]),
            h('div', { className: 'tp-chips' }, aidChips)
          ]),
          h('p', { className: 'tp-note', text: '课程演示性模型输出，不构成投资建议 — Illustrative model output for course demonstration only; not investment advice.' })
        ]));
      } else {
        root.appendChild(h('p', { className: 'empty-state', text: '尚无目标价模型输出（FIG-TARGET-PRICE 等待生成）。' }));
      }

      /* --- figures table --- */
      if (figures.length) {
        var figRows = figures.map(function (f) {
          return [
            h('code', { text: f.figure_id || '—' }),
            h('span', { text: f.metric || '—' }),
            h('strong', { text: f.display || '—' }),
            h('span', { text: f.unit || '—' }),
            h('span', { text: f.period || '—' }),
            { content: h('span', { text: f.formula || '—' }), className: 'cell-formula' },
            h('span', { text: (Array.isArray(f.assumption_ids) && f.assumption_ids.length) ? f.assumption_ids.join(', ') : '—' })
          ];
        });
        root.appendChild(h('div', { className: 'section-block' }, [
          h('h4', {}, ['Figures 登记表 ', h('small', { text: '共 ' + figures.length + ' 项 · 可由 app/tools/finance.py 独立重算' })]),
          makeTable(['figure_id', 'metric', 'display（展示值）', 'unit', 'period', 'formula', 'assumption_ids'], figRows)
        ]));
      }

      /* --- assumptions --- */
      if (assumptions.length) {
        var list = h('ul', { className: 'assumption-list' });
        assumptions.forEach(function (a) {
          var head = [h('code', { text: a.assumption_id || 'ASM-?' })];
          if (a.is_estimate === true) head.push(h('span', { className: 'badge badge-est', text: '假设 / 估算（is_estimate=true）' }));
          else if (a.is_estimate === false) head.push(h('span', { className: 'badge badge-neutral', text: '非估算' }));
          list.appendChild(h('li', { className: 'assumption-item' }, [
            h('div', { className: 'assumption-head' }, head),
            h('p', { className: 'assumption-text', text: a.text || '—' }),
            a.basis ? h('p', { className: 'assumption-basis', text: '依据：' + textOf(a.basis) }) : null
          ]));
        });
        root.appendChild(h('div', { className: 'section-block' }, [
          h('h4', {}, ['显式假设 ', h('small', { text: 'ASM-xx · 估算必须显式标注' })]),
          list
        ]));
      }

      /* --- tables (replace FIG-... cells with figure display) --- */
      tables.forEach(function (t, idx) {
        var cols = Array.isArray(t.columns) ? t.columns.map(function (c) { return textOf(c); }) : [];
        var trows = Array.isArray(t.rows) ? t.rows : [];
        if (!cols.length && trows.length && Array.isArray(trows[0])) {
          cols = trows[0].map(function (_, i) { return '列 ' + (i + 1); });
        }
        if (!cols.length) return;
        var rows = trows.map(function (r) {
          var cells = Array.isArray(r) ? r : [r];
          return cols.map(function (_, ci) {
            var v = cells[ci];
            if (typeof v === 'string') {
              var fid = v.trim();
              if (/^FIG-[A-Z0-9]+(?:-[A-Z0-9]+)*$/.test(fid) && figMap[fid]) {
                return h('span', {
                  className: 'figure-chip',
                  title: fid + (figMap[fid].metric ? ' · ' + figMap[fid].metric : ''),
                  text: figMap[fid].display || fid
                });
              }
              return v;
            }
            if (v && typeof v === 'object') {
              if (v.figure_id && figMap[v.figure_id]) {
                return h('span', { className: 'figure-chip', title: String(v.figure_id), text: figMap[v.figure_id].display || String(v.figure_id) });
              }
              return textOf(v.display !== undefined ? v.display : v);
            }
            return (v === null || v === undefined) ? '—' : String(v);
          });
        });
        var title = t.title || t.table_id || ('表格 ' + (idx + 1));
        root.appendChild(h('div', { className: 'section-block' }, [
          h('h4', {}, [String(title) + ' ', t.table_id ? h('small', { text: String(t.table_id) }) : null]),
          makeTable(cols, rows)
        ]));
      });
    }

    /* ================================================================ */
    /* Review tab                                                        */
    /* ================================================================ */

    function extractReview(data) {
      if (!data || typeof data !== 'object' || Array.isArray(data)) return null;
      if (data.review && typeof data.review === 'object' && !Array.isArray(data.review)) return data.review;
      if (data.latest && typeof data.latest === 'object' && !Array.isArray(data.latest)) return data.latest;
      return data;
    }

    function loadReview(force, manual) {
      var sig = currentSigs.review || '';
      var s = st.review;
      if (!force) {
        if (s.loading && s.attemptSig === sig) {
          if (activeTab === 'review' && manual) renderReviewPanel();
          return s.promise || Promise.resolve();
        }
        if (s.attemptSig === sig && s.appliedSig === sig) {
          if (activeTab === 'review' && manual) renderReviewPanel();
          return Promise.resolve();
        }
        if (s.attemptSig === sig && s.error && !manual) return Promise.resolve();
      }
      s.attemptSig = sig;
      s.loading = true;
      s.error = null;
      s.notFound = false;
      s.data = null;
      if (activeTab === 'review') renderReviewPanel();
      s.promise = apiFetch(API + '/reviews/latest').then(function (data) {
        if (s.attemptSig !== sig) return;
        var rev = extractReview(data);
        s.data = rev;
        s.loading = false;
        s.error = null;
        s.notFound = !rev;
        s.appliedSig = sig;
        if (activeTab === 'review') renderReviewPanel();
      }).catch(function (err) {
        if (s.attemptSig !== sig) return;
        s.loading = false;
        if (err && err.status === 404) {
          s.notFound = true;
          s.data = null;
          s.error = null;
          s.appliedSig = sig;
        } else {
          s.error = err;
          s.data = null;
          s.appliedSig = null;
        }
        if (activeTab === 'review') renderReviewPanel();
      });
      return s.promise;
    }

    function makeFindingsTable(findings) {
      var rows = findings.map(function (f) {
        var sev = String(f.severity || 'UNKNOWN').toUpperCase();
        return [
          h('code', { text: f.finding_id || f.gate || '—' }),
          h('span', { className: 'sev-badge sev-' + sev.toLowerCase().replace(/[^a-z]/g, ''), text: sev }),
          h('span', { text: f.language || '—' }),
          h('span', { text: f.category || '—' }),
          { content: h('span', { text: f.observation || '—' }), className: 'cell-obs' },
          { content: h('span', { text: f.required_fix || '—' }), className: 'cell-fix' },
          h('span', { text: f.acceptance_check || '—' })
        ];
      });
      return makeTable(['finding_id', 'severity', 'language', 'category', 'observation', 'required_fix', 'acceptance_check'], rows);
    }

    function renderReviewPanel() {
      var root = byId('review-view');
      if (!root || !currentRun) return;
      var run = currentRun;
      clearNode(root);

      /* 1) deterministic gates from summary.gate_results */
      var gates = (run.gate_results && typeof run.gate_results === 'object') ? run.gate_results : {};
      var gateKeys = Object.keys(gates).sort();
      var gateBlock = h('div', { className: 'review-block' }, [
        h('h4', {}, ['确定性门禁结果 ', h('small', { text: 'gate_results · G-IN/EVD/PIT/CIT/NUM/CMP/RPT/MAN/UPD' })])
      ]);
      if (gateKeys.length) {
        var gateList = h('div', { className: 'gate-list' });
        gateKeys.forEach(function (gid) {
          var g = (gates[gid] && typeof gates[gid] === 'object') ? gates[gid] : {};
          var status = String(g.status || 'unknown');
          var up = status.toUpperCase();
          var cls = (up === 'PASS' || up === 'PASSED' || up === 'OK') ? 'gate-pass' : ((up === 'FAIL' || up === 'FAILED' || up === 'ERROR') ? 'gate-fail' : 'gate-other');
          var count = (g.finding_count !== undefined && g.finding_count !== null) ? g.finding_count : ((g.findings_count !== undefined && g.findings_count !== null) ? g.findings_count : 0);
          var metaBits = ['findings ' + count];
          if (g.checked_at) metaBits.push(String(g.checked_at));
          gateList.appendChild(h('div', { className: 'gate-row' }, [
            h('span', { className: 'gate-id', text: gid }),
            h('span', { className: 'badge ' + cls, text: status }),
            h('span', { className: 'gate-meta', text: metaBits.join(' · ') })
          ]));
        });
        gateBlock.appendChild(gateList);
      } else {
        gateBlock.appendChild(h('p', { className: 'empty-state', text: '尚无门禁结果（候选冻结后由 Controller 运行确定性门禁）。' }));
      }
      root.appendChild(gateBlock);

      /* 2) open findings from summary.open_findings */
      var fs = (run.findings_summary && typeof run.findings_summary === 'object') ? run.findings_summary : {};
      var openList = Array.isArray(run.open_findings) ? run.open_findings.filter(function (f) { return f && typeof f === 'object'; }) : [];
      var openCount = (fs.open_count !== undefined && fs.open_count !== null) ? fs.open_count : openList.length;
      var blocking = fs.blocking_open;
      if (blocking === undefined || blocking === null) {
        blocking = openList.filter(function (f) { return ['BLOCKER', 'MAJOR'].indexOf(String(f.severity || '').toUpperCase()) !== -1; }).length;
      }
      var openBlock = h('div', { className: 'review-block' }, [
        h('h4', {}, ['未解决 findings ', h('small', { text: 'open_findings · 共 ' + openCount + ' 项，其中阻塞（BLOCKER / MAJOR）' + blocking + ' 项' })])
      ]);
      if (openList.length) openBlock.appendChild(makeFindingsTable(openList));
      else openBlock.appendChild(h('p', { className: 'empty-state', text: openCount > 0 ? '摘要显示仍有 ' + openCount + ' 项未解决 findings（摘要未包含明细）。' : '当前无未解决 findings。' }));
      root.appendChild(openBlock);

      /* 3) latest review report */
      var s = st.review;
      var revBlock = h('div', { className: 'review-block' }, [
        h('h4', {}, ['最新评审报告 ', h('small', { text: 'Reviewer 每轮全新上下文 · /reviews/latest' })])
      ]);
      if (s.loading) {
        revBlock.appendChild(h('p', { className: 'loading-state', text: '正在加载最新评审报告…' }));
      } else if (s.error) {
        revBlock.appendChild(inlineError('评审报告加载失败', s.error, '可再次点击「评审与门禁」标签重试。'));
      } else if (s.notFound || !s.data) {
        revBlock.appendChild(h('p', { className: 'empty-state', text: '尚无评审报告（门禁通过后由 Reviewer 以全新上下文评审当前冻结候选并生成 review.json）。' }));
      } else {
        var rev = s.data;
        var verdict = String(rev.verdict || '').toLowerCase();
        var verdictNode;
        if (verdict) {
          verdictNode = h('span', {
            className: 'verdict-badge ' + (verdict === 'clean' ? 'verdict-clean' : 'verdict-findings'),
            text: verdict === 'clean' ? 'clean · 干净' : (verdict + ' · 有待修复项')
          });
        } else {
          verdictNode = h('span', { className: 'badge badge-neutral', text: '—' });
        }
        var metaNodes = [
          verdictNode,
          h('span', { className: 'review-meta-item' }, [h('span', { text: 'report_id' }), h('code', { text: rev.report_id || '—' })]),
          h('span', { className: 'review-meta-item' }, [h('span', { text: 'round' }), h('strong', { text: numText(rev.round) })]),
          h('span', { className: 'review-meta-item' }, [h('span', { text: 'candidate_id' }), h('code', { text: rev.candidate_id || '—' })])
        ];
        if (rev.reviewer_role) metaNodes.push(h('span', { className: 'review-meta-item' }, [h('span', { text: 'role' }), h('code', { text: String(rev.reviewer_role) })]));
        revBlock.appendChild(h('div', { className: 'review-meta' }, metaNodes));

        var staleNotes = [];
        var curCand = (run.candidate && run.candidate.candidate_id) ? String(run.candidate.candidate_id) : '';
        if (rev.candidate_id && curCand && String(rev.candidate_id) !== curCand) {
          staleNotes.push('该评审报告对应候选 ' + rev.candidate_id + '，当前候选为 ' + curCand + '（可能已进入下一轮修复）。');
        }
        if (rev.round !== undefined && rev.round !== null && run.round !== undefined && run.round !== null && Number(rev.round) !== Number(run.round)) {
          staleNotes.push('报告轮次为第 ' + rev.round + ' 轮，当前运行处于第 ' + run.round + ' 轮。');
        }
        if (staleNotes.length) revBlock.appendChild(h('p', { className: 'stale-note', text: staleNotes.join(' ') }));

        var scope = Array.isArray(rev.checked_scope) ? rev.checked_scope : [];
        if (scope.length) {
          revBlock.appendChild(h('div', { className: 'chip-row review-scope' }, [
            h('span', { className: 'muted small', text: 'checked_scope：' })
          ].concat(scope.map(function (sc) { return h('span', { className: 'chip', text: String(sc) }); }))));
        }
        if (rev.summary) revBlock.appendChild(h('p', { className: 'review-summary', text: '评审摘要：' + textOf(rev.summary) }));

        var rfind = Array.isArray(rev.findings) ? rev.findings.filter(function (f) { return f && typeof f === 'object'; }) : [];
        if (rfind.length) {
          revBlock.appendChild(h('p', { className: 'panel-desc review-findings-note', text: '本轮评审 findings（' + rfind.length + ' 项）：' }));
          revBlock.appendChild(makeFindingsTable(rfind));
        } else {
          revBlock.appendChild(h('p', { className: 'empty-state', text: '本轮评审 findings 为空（verdict = ' + (verdict || '—') + '）。' }));
        }
      }
      root.appendChild(revBlock);
    }

    /* ================================================================ */
    /* Manifest tab                                                      */
    /* ================================================================ */

    function loadManifest(force, manual) {
      var run = currentRun;
      if (!run) return Promise.resolve();
      var state = String(run.state || run.status || '').toUpperCase();
      var sig = currentSigs.manifest || '';
      var s = st.manifest;
      if (state !== 'DELIVERED') {
        s.loading = false;
        s.error = null;
        s.notFound = false;
        s.data = null;
        s.appliedSig = null;
        s.attemptSig = null;
        return Promise.resolve();
      }
      if (!force) {
        if (s.appliedSig === sig && sig) {
          if (activeTab === 'manifest' && manual) renderManifestPanel();
          return Promise.resolve();
        }
        if (s.loading && s.attemptSig === sig) {
          if (activeTab === 'manifest' && manual) renderManifestPanel();
          return s.promise || Promise.resolve();
        }
        if (s.attemptSig === sig && s.error && !manual) return Promise.resolve();
      }
      s.attemptSig = sig;
      s.loading = true;
      s.error = null;
      s.notFound = false;
      s.data = null;
      if (activeTab === 'manifest') renderManifestPanel();
      s.promise = apiFetch(API + '/artifacts/delivery-manifest.json').then(function (data) {
        if (s.attemptSig !== sig) return;
        s.data = data;
        s.loading = false;
        s.error = null;
        s.notFound = false;
        s.appliedSig = sig;
        if (activeTab === 'manifest') renderManifestPanel();
      }).catch(function (err) {
        if (s.attemptSig !== sig) return;
        s.loading = false;
        if (err && err.status === 404) {
          s.notFound = true;
          s.error = null;
          s.data = null;
          s.appliedSig = sig;
        } else {
          s.error = err;
          s.data = null;
          s.appliedSig = null;
        }
        if (activeTab === 'manifest') renderManifestPanel();
      });
      return s.promise;
    }

    function renderManifestPanel() {
      var root = byId('manifest-view');
      if (!root || !currentRun) return;
      var run = currentRun;
      var state = String(run.state || run.status || '').toUpperCase();
      clearNode(root);
      var cand = (run.candidate && typeof run.candidate === 'object') ? run.candidate : {};
      var signoff = (run.owner_signoff && typeof run.owner_signoff === 'object') ? run.owner_signoff : null;
      var signoffItems = [
        { label: '候选 candidate_id', value: cand.candidate_id || '—', mono: true },
        { label: 'candidate_hash', value: cand.candidate_hash || '—', mono: true },
        { label: '干净评审 clean_streak', value: numText(run.clean_streak) },
        { label: 'Owner 签核 status', value: signoff ? (signoff.status || (signoff.signed_by ? 'signed' : '—')) : '尚无（未签核）' },
        { label: '签核人 signed_by', value: (signoff && signoff.signed_by) ? signoff.signed_by : '—' },
        { label: '签核时间 signed_at', value: (signoff && signoff.signed_at) ? signoff.signed_at : '—' }
      ];
      root.appendChild(h('dl', { className: 'signoff-grid' }, signoffItems.map(function (it) {
        return h('div', { className: 'signoff-item' }, [
          h('dt', { text: it.label }),
          h('dd', {}, it.mono ? h('code', { text: String(it.value) }) : document.createTextNode(String(it.value)))
        ]);
      })));

      if (state !== 'DELIVERED') {
        root.appendChild(h('p', {
          className: 'hint hint-info',
          text: '交付批准后将生成 manifest（G-MAN-01）：在 AWAITING_APPROVAL 状态下由 Owner 点击「批准交付」，Controller 触发 G-MAN-01 最终校验并导出 output/<run_id>/（含 delivery-manifest.json 与 delivery-manifest.sha256）。'
        }));
        return;
      }

      var links = [
        { name: 'memo.zh.html', label: '中文报告 memo.zh.html' },
        { name: 'memo.en.html', label: 'English memo.en.html' },
        { name: 'delivery-manifest.json', label: '交付清单 delivery-manifest.json' },
        { name: 'delivery-manifest.sha256', label: '校验文件 delivery-manifest.sha256' }
      ];
      root.appendChild(h('div', { className: 'manifest-links' }, links.map(function (l) {
        return h('a', {
          href: API + '/artifacts/' + encodeURIComponent(l.name),
          target: '_blank',
          rel: 'noopener noreferrer',
          text: l.label + ' ↗'
        });
      })));

      var s = st.manifest;
      if (s.loading) {
        root.appendChild(h('p', { className: 'loading-state', text: '正在加载 delivery-manifest.json …' }));
        return;
      }
      if (s.error) {
        root.appendChild(inlineError('交付清单加载失败', s.error, '可再次点击「交付清单」标签重试。'));
        return;
      }
      if (s.notFound || !s.data) {
        root.appendChild(h('p', { className: 'empty-state', text: '交付清单暂不可用（HTTP 404）。' }));
        return;
      }
      var pretty = '';
      try { pretty = JSON.stringify(s.data, null, 2); } catch (e) { pretty = String(s.data); }
      root.appendChild(h('h5', { className: 'subhead manifest-pre-title', text: 'delivery-manifest.json（只读预览）' }));
      root.appendChild(h('pre', { className: 'manifest-pre', tabindex: '0', text: pretty }));
    }

    /* ================================================================ */
    /* Apply a run summary to every section                              */
    /* ================================================================ */

    function applyRun(run, opts) {
      opts = opts || {};
      if (!run || typeof run !== 'object') return;
      currentRun = run;
      var state = String(run.state || run.status || '').toUpperCase();
      var isTerminal = TERMINAL_STATES.indexOf(state) !== -1;
      if (isTerminal) {
        stopped = true;
        if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
      }

      /* header */
      var stateEl = byId('run-state');
      if (stateEl) {
        stateEl.textContent = stateZh(state) + ' · ' + (state || '未知');
        stateEl.className = 'badge badge-state badge-' + slugState(state);
      }
      var modeEl = byId('run-mode-badge');
      if (modeEl) {
        var modeRaw = String(run.mode || 'LIVE');
        var modeUp = modeRaw.toUpperCase();
        var modeCls = 'badge-mode-generic';
        if (modeUp === 'LIVE') modeCls = 'badge-mode-live';
        else if (modeUp === 'STATIC') modeCls = 'badge-mode-static';
        else if (modeUp.indexOf('RECORDED') === 0) modeCls = 'badge-mode-recorded';
        modeEl.textContent = modeRaw;
        modeEl.className = 'badge ' + modeCls;
      }
      setText('run-request-type', runTypeLabel(run.request_type || run.run_type));
      setText('run-as-of', run.as_of || '—');
      setText('run-round', numText(run.round));
      setText('run-current-step', (run.current_step || '—') + (run.substep ? ' / ' + run.substep : ''));
      renderParentLink(run.parent_run_id);
      renderUpdateInfo(run);

      currentSigs = computeSigs(run);

      renderStepper(state, run);
      renderBudgets(run, state);
      renderFindingsSummary(run, state);
      updateActionButtons(run);
      renderReviewCount(run);

      var summarySig = reviewSummarySig(run);
      var summaryChanged = summarySig !== st.reviewSummarySig;
      st.reviewSummarySig = summarySig;

      var forceData = !!opts.forceData;

      if (activeTab === 'report') {
        loadPreview(forceData, false);
      } else if (activeTab === 'evidence') {
        loadEvidence(forceData, false);
      } else if (activeTab === 'model') {
        loadModel(forceData, false);
      } else if (activeTab === 'review') {
        loadReview(forceData, false);
        if (summaryChanged || forceData) renderReviewPanel();
      } else if (activeTab === 'manifest') {
        var msig = currentSigs.manifest || '';
        loadManifest(forceData, false);
        if (st.manifestSummarySig !== msig || forceData) {
          st.manifestSummarySig = msig;
          renderManifestPanel();
        }
      }
    }

    /* ================================================================ */
    /* Actions                                                           */
    /* ================================================================ */

    function runAction(action, body) {
      if (actionInFlight) return Promise.resolve(false);
      actionInFlight = true;
      updateActionButtons(currentRun);
      var label = ACTION_LABELS[action] || action;
      return apiFetch(API + '/' + action, { method: 'POST', body: JSON.stringify(body || {}) }).then(function (data) {
        clearRunError();
        if (data && typeof data === 'object') {
          var summary = (data.summary && typeof data.summary === 'object') ? data.summary : data;
          if (summary && (summary.run_id || summary.state)) applyRun(summary, {});
        }
        actionInFlight = false;
        updateActionButtons(currentRun);
        return requestRefresh({ source: 'action', forceData: true }).then(function () { return true; });
      }).catch(function (err) {
        actionInFlight = false;
        updateActionButtons(currentRun);
        showRunError('「' + label + '」失败：' + ((err && err.message) || '未知错误'), {
          kind: 'action',
          title: '「' + label + '」失败',
          code: (err && err.code) || '',
          findings: (err && err.findings) || []
        });
        return false;
      });
    }

    function bindActions() {
      var btnPause = byId('btn-pause');
      if (btnPause) btnPause.addEventListener('click', function () { runAction('pause', {}); });
      var btnResume = byId('btn-resume');
      if (btnResume) btnResume.addEventListener('click', function () { runAction('resume', {}); });
      var btnCancel = byId('btn-cancel');
      if (btnCancel) btnCancel.addEventListener('click', function () { runAction('cancel', {}); });
      var btnApprove = byId('btn-approve');
      if (btnApprove) btnApprove.addEventListener('click', function () { runAction('approve', { signed_by: 'Owner' }); });
      var btnReject = byId('btn-reject');
      if (btnReject) {
        btnReject.addEventListener('click', function () {
          if (actionInFlight) return;
          var ta = byId('reject-comments');
          var comments = ta ? String(ta.value || '').trim() : '';
          if (!comments) {
            showRunError('「要求修改」失败：请填写要求修改的意见（必填）。', { kind: 'action', title: '「要求修改」失败' });
            if (ta) ta.focus();
            return;
          }
          runAction('reject', { comments: comments }).then(function (ok) {
            if (ok && ta) ta.value = '';
          });
        });
      }
      var dismiss = byId('run-error-dismiss');
      if (dismiss) dismiss.addEventListener('click', function () { clearRunError(); });
    }

    /* ================================================================ */
    /* Feedback (record only; not injected; full Evo not implemented)    */
    /* ================================================================ */

    function initFeedback() {
      var form = byId('feedback-form');
      if (!form) return;
      var ta = byId('feedback-text');
      var btn = byId('btn-feedback');
      var statusEl = byId('feedback-status');

      function setStatus(text, kind) {
        if (!statusEl) return;
        statusEl.textContent = text || '';
        statusEl.className = 'feedback-status' + (kind ? ' is-' + kind : '');
      }

      function submit(ev) {
        if (ev && typeof ev.preventDefault === 'function') ev.preventDefault();
        if (feedbackInFlight) return;
        var text = ta ? String(ta.value || '').trim() : '';
        if (!text) {
          setStatus('请先填写反馈内容后再提交。', 'warn');
          if (ta) ta.focus();
          return;
        }
        feedbackInFlight = true;
        if (btn) btn.disabled = true;
        setStatus('正在提交反馈…', '');
        apiFetch(API + '/feedback', { method: 'POST', body: JSON.stringify({ text: text }) }).then(function () {
          if (ta) ta.value = '';
          setStatus('已记录（仅记录，不注入；未实现完整 Evo）', 'ok');
        }).catch(function (err) {
          setStatus('反馈提交失败：' + ((err && err.message) || '未知错误'), 'error');
        }).then(function () {
          feedbackInFlight = false;
          if (btn) btn.disabled = false;
        });
      }

      if (form.tagName === 'FORM') {
        form.addEventListener('submit', submit);
      } else if (btn) {
        btn.addEventListener('click', submit);
      }
    }

    /* ================================================================ */
    /* Tabs / language switch / refresh                                  */
    /* ================================================================ */

    function activateTab(tab, opts) {
      opts = opts || {};
      if (['report', 'evidence', 'model', 'review', 'manifest'].indexOf(tab) === -1) tab = 'report';
      activeTab = tab;
      var tabButtons = app.querySelectorAll('.tab-btn');
      Array.prototype.forEach.call(tabButtons, function (btn) {
        var on = btn.dataset.tab === tab;
        btn.classList.toggle('is-active', on);
        btn.setAttribute('aria-selected', on ? 'true' : 'false');
        btn.tabIndex = on ? 0 : -1;
      });
      var panels = app.querySelectorAll('.tab-panel');
      Array.prototype.forEach.call(panels, function (panel) {
        panel.hidden = panel.dataset.panel !== tab;
      });
      if (opts.skipLoad || !currentRun) return;
      if (tab === 'report') {
        loadPreview(false, true);
      } else if (tab === 'evidence') {
        loadEvidence(false, true);
      } else if (tab === 'model') {
        loadModel(false, true);
      } else if (tab === 'review') {
        renderReviewPanel();
        loadReview(false, true);
      } else if (tab === 'manifest') {
        var msig = currentSigs.manifest || '';
        st.manifestSummarySig = msig;
        renderManifestPanel();
        loadManifest(false, true);
      }
    }

    function bindTabs() {
      var tabButtons = app.querySelectorAll('.tab-btn');
      Array.prototype.forEach.call(tabButtons, function (btn) {
        btn.addEventListener('click', function () { activateTab(btn.dataset.tab || 'report'); });
        btn.addEventListener('keydown', function (ev) {
          var key = ev.key;
          if (['ArrowRight', 'ArrowLeft', 'Home', 'End'].indexOf(key) === -1) return;
          ev.preventDefault();
          var list = Array.prototype.slice.call(tabButtons);
          var idx = list.indexOf(btn);
          var next = idx;
          if (key === 'ArrowRight') next = (idx + 1) % list.length;
          else if (key === 'ArrowLeft') next = (idx - 1 + list.length) % list.length;
          else if (key === 'Home') next = 0;
          else if (key === 'End') next = list.length - 1;
          var target = list[next];
          if (target) {
            target.focus();
            activateTab(target.dataset.tab || 'report');
          }
        });
      });
    }

    function syncLangButtons() {
      var zh = byId('btn-lang-zh');
      var en = byId('btn-lang-en');
      if (zh) {
        zh.classList.toggle('is-active', previewLang === 'zh');
        zh.setAttribute('aria-pressed', previewLang === 'zh' ? 'true' : 'false');
      }
      if (en) {
        en.classList.toggle('is-active', previewLang === 'en');
        en.setAttribute('aria-pressed', previewLang === 'en' ? 'true' : 'false');
      }
    }

    function setPreviewLang(lang) {
      previewLang = (lang === 'en') ? 'en' : 'zh';
      syncLangButtons();
      if (!currentRun) return;
      currentSigs = computeSigs(currentRun);
      if (activeTab === 'report') loadPreview(false, true);
    }

    function bindReportControls() {
      var zh = byId('btn-lang-zh');
      if (zh) zh.addEventListener('click', function () { setPreviewLang('zh'); });
      var en = byId('btn-lang-en');
      if (en) en.addEventListener('click', function () { setPreviewLang('en'); });
      var refresh = byId('btn-report-refresh');
      if (refresh) {
        refresh.addEventListener('click', function () {
          if (!currentRun) return;
          if (activeTab !== 'report') activateTab('report', { skipLoad: true });
          loadPreview(true, true);
        });
      }
      var frame = byId('report-frame');
      if (frame) {
        frame.addEventListener('load', function () {
          var src = frame.getAttribute('src') || '';
          if (!src || src === 'about:blank') return;
          bindReportFrame(frame);
        });
      }
    }

    function bindPopoverDismiss() {
      var close = byId('citation-popover-close');
      if (close) close.addEventListener('click', closeCitationPopover);
      document.addEventListener('keydown', function (ev) {
        if (ev.key === 'Escape' || ev.key === 'Esc') closeCitationPopover();
      });
      document.addEventListener('click', function (ev) {
        var pop = getPopover();
        if (!pop || pop.hidden) return;
        var t = ev.target;
        if (t === pop || (pop.contains && pop.contains(t))) return;
        var frame = byId('report-frame');
        if (frame && t === frame) return; // clicks inside the iframe document are handled there
        closeCitationPopover();
      });
      window.addEventListener('resize', closeCitationPopover);
      window.addEventListener('scroll', function (ev) {
        var pop = getPopover();
        if (!pop || pop.hidden) return;
        var t = ev.target;
        if (t && t.nodeType === 1 && (t === pop || (pop.contains && pop.contains(t)))) return;
        closeCitationPopover();
      }, true);
    }

    /* ================================================================ */
    /* Polling                                                           */
    /* ================================================================ */

    function doRefresh(opts) {
      opts = opts || {};
      return apiFetch(API).then(function (data) {
        if (!data || typeof data !== 'object') throw new ApiError('服务端返回了无法解析的运行摘要');
        // A successful refresh clears any transient polling error (never clears action errors).
        clearRunError('poll');
        applyRun(data, { forceData: !!opts.forceData });
        updateUpdatedAt(true);
        return true;
      }).catch(function (err) {
        var passive = (opts.source === 'poll' || opts.source === 'init');
        if (passive) {
          showRunError('轮询运行状态失败：' + ((err && err.message) || '未知错误') + '（将自动重试）', {
            kind: 'poll',
            title: '状态刷新失败',
            code: (err && err.code) || ''
          });
        } else {
          showRunError('刷新运行状态失败：' + ((err && err.message) || '未知错误'), {
            kind: 'action',
            title: '刷新状态失败',
            code: (err && err.code) || '',
            findings: (err && err.findings) || []
          });
        }
        updateUpdatedAt(false, err);
        return false;
      });
    }

    function requestRefresh(opts) {
      var o = opts || {};
      refreshChain = refreshChain.then(function () { return doRefresh(o); }, function () { return doRefresh(o); });
      return refreshChain;
    }

    function scheduleNextPoll() {
      if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
      if (!started || stopped || document.hidden) return;
      pollTimer = setTimeout(pollTick, POLL_MS);
    }

    function pollTick() {
      pollTimer = null;
      if (!started || stopped || document.hidden) return Promise.resolve();
      return requestRefresh({ source: 'poll' }).then(function () {
        if (!stopped && !document.hidden) scheduleNextPoll();
      });
    }

    function bindVisibility() {
      document.addEventListener('visibilitychange', function () {
        if (!started) return;
        if (document.hidden) {
          if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
          updateUpdatedAt(true);
        } else if (!stopped) {
          if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
          pollTick();
        } else {
          updateUpdatedAt(true);
        }
      });
    }

    /* ================================================================ */
    /* Boot                                                              */
    /* ================================================================ */

    bindActions();
    bindTabs();
    bindReportControls();
    bindPopoverDismiss();
    initFeedback();
    bindVisibility();
    syncLangButtons();
    updateActionButtons(null);

    started = true;
    requestRefresh({ source: 'init' }).then(function () {
      if (!stopped && !document.hidden) scheduleNextPoll();
    });
  }

  /* ------------------------------------------------------------------ */
  /* Boot                                                               */
  /* ------------------------------------------------------------------ */

  function init() {
    markActiveNav();
    initIndexPage();
    initRunPage();
    initRecordedDetailPage();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
