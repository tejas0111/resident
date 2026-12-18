/* Resident Console frontend.
   Vanilla JS, no build step, no dependencies.
   Every dynamic string reaches the DOM through textContent (via el()/svg());
   innerHTML is never used. */
(() => {
  'use strict';

  /* ------------------------------------------------------------------ DOM */

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const SVG_NS = 'http://www.w3.org/2000/svg';

  function appendChildren(node, children) {
    for (const child of children.flat(Infinity)) {
      if (child == null || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
  }

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value == null || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key === 'dataset') Object.assign(node.dataset, value);
      else if (key === 'style' && typeof value === 'object') Object.assign(node.style, value);
      else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2).toLowerCase(), value);
      else node.setAttribute(key, value === true ? '' : String(value));
    }
    appendChildren(node, children);
    return node;
  }

  function svg(tag, attrs = {}, ...children) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value == null || value === false) continue;
      if (key === 'text') node.textContent = value;
      else node.setAttribute(key, String(value));
    }
    appendChildren(node, children);
    return node;
  }

  /* ------------------------------------------------------------ formatters */

  const intFormat = new Intl.NumberFormat('en-US');

  function fmtInt(value) {
    if (value == null || value === '') return '–';
    const n = Number(value);
    return Number.isFinite(n) ? intFormat.format(n) : String(value);
  }

  function num(value) {
    const n = Number(value);
    return Number.isFinite(n) ? n : -1;
  }

  function num0(value) {
    const n = Number(value);
    return Number.isFinite(n) ? n : 0;
  }

  function parseFraction(value) {
    if (typeof value === 'number') return value >= 0 && value <= 1 ? value : null;
    if (typeof value !== 'string') return null;
    const m = value.match(/^\s*(\d+)\s*\/\s*(\d+)\s*$/);
    if (!m) return null;
    const total = Number(m[2]);
    return total ? Number(m[1]) / total : null;
  }

  function ceilingText(ceiling) {
    if (ceiling == null || ceiling === '') return '–';
    if (typeof ceiling === 'object') {
      const total = ceiling.total;
      const visible = ceiling.visible ?? ceiling.ok;
      if (visible != null && total != null) return `${visible}/${total}`;
      if (ceiling.ratio != null) return `${Math.round(Number(ceiling.ratio) * 100)}%`;
      return '–';
    }
    return String(ceiling);
  }

  function ceilingSort(ceiling) {
    if (ceiling && typeof ceiling === 'object') {
      if (ceiling.ratio != null) return num(ceiling.ratio);
      if (ceiling.visible != null && ceiling.total) return num(ceiling.visible) / num(ceiling.total);
    }
    const fraction = parseFraction(ceiling);
    return fraction == null ? -1 : fraction;
  }

  function fmtDuration(seconds) {
    const s = Number(seconds);
    if (!Number.isFinite(s) || s < 0) return '–';
    if (s < 90) return `${Math.round(s)}s`;
    const m = Math.floor(s / 60);
    const rest = Math.round(s % 60);
    if (m < 60) return `${m}m ${rest}s`;
    return `${Math.floor(m / 60)}h ${m % 60}m`;
  }

  function capitalize(text) {
    const s = String(text ?? '');
    return s ? s[0].toUpperCase() + s.slice(1) : s;
  }

  function statusKind(status) {
    const raw = String(status ?? '').trim().toLowerCase();
    if (!raw) return 'default';
    if (raw.startsWith('not discriminating')) return 'not-discriminating';
    if (raw.startsWith('self-reported')) return 'self-reported';
    if (raw.startsWith('sealed-key')) return 'sealed-key';
    if (raw.startsWith('path-missing')) return 'path-missing';
    return raw.split(/[^a-z0-9]+/).filter(Boolean)[0] || 'default';
  }

  function markClass(kind) {
    if (kind === 'ok' || kind === 'covered' || kind === 'supported' || kind === 'succeeded' || kind === 'unique') return 'mark-signal';
    if (kind === 'partial' || kind === 'weak' || kind === 'ambiguous' || kind === 'estimate' || kind === 'not-discriminating') return 'mark-hold';
    if (kind === 'bad' || kind === 'ungrounded' || kind === 'path-missing' || kind === 'missing' || kind === 'unsupported' || kind === 'failed') return 'mark-alarm';
    if (kind === 'live' || kind === 'self-reported' || kind === 'sealed-key') return 'mark-probe';
    return 'mark-mute';
  }

  /* ------------------------------------------------------------------ API */

  class ApiError extends Error {
    constructor(message, status) {
      super(message);
      this.name = 'ApiError';
      this.status = status;
    }
  }

  async function api(path, { method = 'GET', body, timeout = 90000 } = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    const init = { method, headers: { Accept: 'application/json' }, signal: controller.signal };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    try {
      const res = await fetch(path, init);
      const type = res.headers.get('content-type') || '';
      let data = null;
      if (type.includes('application/json')) data = await res.json().catch(() => null);
      if (!res.ok) {
        const detail = data && typeof data === 'object' ? (data.error ?? data.message ?? data.detail) : null;
        const message = detail == null
          ? `${res.status} ${res.statusText || 'request failed'}`
          : (typeof detail === 'string' ? detail : JSON.stringify(detail));
        throw new ApiError(message, res.status);
      }
      return data;
    } catch (err) {
      if (err.name === 'AbortError') throw new ApiError(`request timed out after ${Math.round(timeout / 1000)}s`, 0);
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  /* --------------------------------------------------------------- shared */

  const WINDOW_TOKENS = 4194304;

  const store = {
    summary: null,
    summaryPending: null,
    repos: null,
    reposPending: null,
    claims: null,
    claimsPending: null,
  };

  function loadSummary(force = false) {
    if (store.summary && !force) return Promise.resolve(store.summary);
    if (store.summaryPending && !force) return store.summaryPending;
    store.summaryPending = api('/api/summary')
      .then((data) => {
        store.summary = data && typeof data === 'object' ? data : { counts: {}, runs: [] };
        return store.summary;
      })
      .finally(() => { store.summaryPending = null; });
    return store.summaryPending;
  }

  function loadRepos(force = false) {
    if (store.repos && !force) return Promise.resolve(store.repos);
    if (store.reposPending && !force) return store.reposPending;
    store.reposPending = api('/api/demo/repos')
      .then((data) => {
        store.repos = Array.isArray(data) ? data : [];
        return store.repos;
      })
      .finally(() => { store.reposPending = null; });
    return store.reposPending;
  }

  function loadClaims(force = false) {
    if (store.claims && !force) return Promise.resolve(store.claims);
    if (store.claimsPending && !force) return store.claimsPending;
    store.claimsPending = api('/api/claims')
      .then((data) => {
        store.claims = Array.isArray(data) ? data : [];
        return store.claims;
      })
      .finally(() => { store.claimsPending = null; });
    return store.claimsPending;
  }

  function readParams() {
    return new URLSearchParams(location.search);
  }

  function writeParams(updates) {
    const params = new URLSearchParams(location.search);
    for (const [key, value] of Object.entries(updates)) {
      if (value == null || value === '') params.delete(key);
      else params.set(key, value);
    }
    const query = params.toString();
    history.replaceState(null, '', location.pathname + (query ? `?${query}` : ''));
  }

  function emptyState(title, hint) {
    return el('div', { class: 'empty' },
      el('p', { class: 'empty-title' }, title),
      hint ? el('p', { class: 'empty-hint' }, hint) : null
    );
  }

  function loadingLine(text) {
    return el('span', {}, el('span', { class: 'pulse', 'aria-hidden': 'true' }), text);
  }

  function statusLine(message, kind = 'error', retry) {
    return el('span', { class: kind === 'error' ? 'status-error' : kind === 'ok' ? 'status-ok' : 'status-warn' },
      message,
      retry ? el('button', { class: 'text-btn', type: 'button', onclick: retry }, 'Retry') : null
    );
  }

  /* ---------------------------------------------------------------- cover */

  const COVER = { loading: false };

  function drawCover(force = false) {
    const rulerMount = $('#ruler-mount');
    const cliffMount = $('#cliff-mount');
    if (!rulerMount || !cliffMount) return;
    if (COVER.loading) return;
    COVER.loading = true;
    rulerMount.replaceChildren(el('p', { class: 'figure-status' }, loadingLine('drawing the window')));
    cliffMount.replaceChildren(el('p', { class: 'figure-status' }, loadingLine('plotting the record')));
    loadSummary(force)
      .then((data) => {
        const runs = Array.isArray(data.runs) ? data.runs : [];
        drawRuler(runs);
        drawCliff(runs);
      })
      .catch((err) => {
        const message = err && err.message ? err.message : 'request failed';
        for (const mount of [rulerMount, cliffMount]) {
          mount.replaceChildren(el('p', { class: 'figure-status status-error' },
            `the record is unavailable -- ${message} `,
            el('button', { class: 'text-btn', type: 'button', onclick: () => drawCover(true) }, 'Retry')
          ));
        }
      })
      .finally(() => { COVER.loading = false; });
  }

  function drawRuler(runs) {
    const mount = $('#ruler-mount');
    if (!mount) return;
    const W = 1200;
    const H = 152;
    const left = 8;
    const right = 1192;
    const base = 108;
    const x = (value) => left + (value / WINDOW_TOKENS) * (right - left);

    const root = svg('svg', {
      viewBox: `0 0 ${W} ${H}`,
      role: 'img',
      'aria-label': `Window ruler: recorded requests against a ${fmtInt(WINDOW_TOKENS)}-token window.`,
    });

    const divisions = 32;
    for (let i = 0; i <= divisions; i += 1) {
      const xx = x((WINDOW_TOKENS * i) / divisions);
      const major = i % 8 === 0;
      const mid = i % 2 === 0;
      root.append(svg('line', {
        x1: xx, y1: base, x2: xx, y2: base + (major ? 16 : mid ? 9 : 5),
        stroke: major ? 'var(--mute)' : 'var(--rule)', 'stroke-width': 1,
      }));
    }
    root.append(svg('line', { x1: left, y1: base, x2: right, y2: base, stroke: 'var(--mute)', 'stroke-width': 1 }));

    for (let i = 0; i < divisions; i += 8) {
      const xx = x((WINDOW_TOKENS * i) / divisions);
      root.append(svg('text', {
        x: xx, y: base + 34, class: 'chart-tick', 'text-anchor': i === 0 ? 'start' : 'middle', fill: 'var(--mute)',
      }, i === 0 ? '0' : `${i / 8}M`));
    }
    root.append(svg('text', {
      x: right, y: base + 34, class: 'chart-tick', 'text-anchor': 'end', fill: 'var(--paper)',
    }, fmtInt(WINDOW_TOKENS)));

    const points = runs
      .map((run) => ({ run, tokens: Number(run.input_tokens) }))
      .filter((point) => Number.isFinite(point.tokens) && point.tokens >= 10000)
      .sort((a, b) => a.tokens - b.tokens);

    for (const point of points) {
      const whole = String(point.run.arm) === 'whole';
      const xx = x(Math.min(point.tokens, WINDOW_TOKENS));
      const height = whole ? 46 : 22;
      const line = svg('line', {
        x1: xx, y1: base - height, x2: xx, y2: base - 1,
        stroke: whole ? 'var(--signal)' : 'var(--mute)', 'stroke-width': whole ? 2 : 1,
      });
      line.append(svg('title', {}, `${point.run.scenario} · ${point.run.arm} · ${fmtInt(point.tokens)} tokens`));
      root.append(line);
    }

    const longest = points.reduce((best, point) => (!best || point.tokens > best.tokens ? point : best), null);
    if (longest) {
      const xx = x(Math.min(longest.tokens, WINDOW_TOKENS));
      root.append(svg('line', {
        x1: xx, y1: base - 48, x2: xx, y2: 36, stroke: 'var(--mute)', 'stroke-width': 1, 'stroke-dasharray': '2 3',
      }));
      root.append(svg('text', {
        x: xx - 6, y: 24, class: 'ruler-ann', 'text-anchor': 'end', fill: 'var(--paper)',
      }, fmtInt(longest.tokens)));
    }

    mount.replaceChildren(root);
  }

  function drawCliff(runs) {
    const mount = $('#cliff-mount');
    if (!mount) return;
    const rows = runs.filter((run) => run.scenario === 'aiohttp-timeout');
    if (!rows.length) {
      mount.replaceChildren(emptyState('No aiohttp-timeout runs in the record.', 'The figure needs at least one recorded arm.'));
      return;
    }

    const W = 920;
    const H = 320;
    const padL = 46;
    const padR = 18;
    const padT = 30;
    const padB = 46;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const xMin = 30000;
    const xMax = 5000000;
    const lx = (value) => Math.log10(Math.max(value, xMin));
    const x = (value) => padL + ((lx(value) - lx(xMin)) / (lx(xMax) - lx(xMin))) * plotW;
    const recallOf = (strict) => {
      const fraction = parseFraction(strict);
      return fraction == null ? null : fraction * 16;
    };
    const y = (value) => padT + plotH - (value / 16) * plotH;

    const root = svg('svg', {
      viewBox: `0 0 ${W} ${H}`,
      role: 'img',
      'aria-label': 'Fig. 1: strict recall for aiohttp-timeout against provider input tokens; recall stays at zero until about 200k tokens, then rises steeply to 13 of 16 at 400k and 15 of 16 at 700k.',
    });

    for (const value of [0, 4, 8, 12, 16]) {
      root.append(svg('line', {
        x1: padL, y1: y(value), x2: W - padR, y2: y(value),
        stroke: value === 0 ? 'var(--mute)' : 'var(--rule)', 'stroke-width': 1,
      }));
      root.append(svg('text', {
        x: padL - 8, y: y(value) + 3, class: 'chart-tick', 'text-anchor': 'end', fill: 'var(--mute)',
      }, String(value)));
    }

    const ticks = [
      [50000, '50k'], [100000, '100k'], [200000, '200k'], [500000, '500k'],
      [1000000, '1M'], [2000000, '2M'],
    ];
    for (const [value, label] of ticks) {
      root.append(svg('line', {
        x1: x(value), y1: padT + plotH, x2: x(value), y2: padT + plotH + 5, stroke: 'var(--rule)',
      }));
      root.append(svg('text', {
        x: x(value), y: padT + plotH + 18, class: 'chart-tick', 'text-anchor': 'middle', fill: 'var(--mute)',
      }, label));
    }

    root.append(svg('line', {
      x1: x(WINDOW_TOKENS), y1: padT - 6, x2: x(WINDOW_TOKENS), y2: padT + plotH,
      stroke: 'var(--probe)', 'stroke-width': 1, 'stroke-dasharray': '3 4',
    }));
    root.append(svg('text', {
      x: x(WINDOW_TOKENS) - 6, y: padT - 12, class: 'chart-ann', 'text-anchor': 'end', fill: 'var(--probe)',
    }, 'window'));

    root.append(svg('text', {
      x: padL, y: 16, class: 'chart-axis-label', fill: 'var(--mute)',
    }, 'strict recall, of 16'));
    root.append(svg('text', {
      x: W - padR, y: H - 8, class: 'chart-axis-label', 'text-anchor': 'end', fill: 'var(--mute)',
    }, 'provider input tokens, log scale'));

    const isRetrieval = (arm) => /^(rag|top)/.test(String(arm || ''));
    const points = rows
      .map((run) => ({
        arm: String(run.arm ?? ''),
        tokens: Number(run.input_tokens),
        recall: recallOf(run.strict),
      }))
      .filter((point) => Number.isFinite(point.tokens) && point.tokens > 0 && point.recall != null)
      .sort((a, b) => a.tokens - b.tokens);

    const main = points.filter((point) => !isRetrieval(point.arm));
    if (main.length > 1) {
      root.append(svg('polyline', {
        points: main.map((point) => `${x(point.tokens)},${y(point.recall)}`).join(' '),
        fill: 'none', stroke: 'var(--paper)', 'stroke-width': 1.5, 'stroke-linejoin': 'round',
      }));
    }

    const offsets = {
      '100k': [0, -10, 'middle'],
      '200k': [0, -10, 'middle'],
      '400k': [0, -10, 'middle'],
      '700k': [0, 16, 'middle'],
      '1m': [0, 16, 'middle'],
      whole: [0, -10, 'middle'],
      'top-k': [8, -5, 'start'],
      'rag-iter-200k': [8, -5, 'start'],
    };

    for (const point of points) {
      const retrieval = isRetrieval(point.arm);
      const whole = point.arm === 'whole';
      const marker = svg('rect', {
        x: x(point.tokens) - 3,
        y: y(point.recall) - 3,
        width: 6,
        height: 6,
        fill: whole ? 'var(--signal)' : 'var(--void)',
        stroke: whole ? 'var(--signal)' : retrieval ? 'var(--mute)' : 'var(--paper)',
        'stroke-width': 1.2,
      });
      marker.append(svg('title', {}, `${point.arm} · ${fmtInt(point.tokens)} tokens · strict ${point.recall}/16`));
      root.append(marker);

      const [dx, dy, anchor] = offsets[point.arm] || [0, -10, 'middle'];
      root.append(svg('text', {
        x: x(point.tokens) + dx,
        y: y(point.recall) + dy,
        class: 'chart-ann',
        'text-anchor': anchor,
        fill: whole ? 'var(--signal)' : retrieval ? 'var(--mute)' : 'var(--paper)',
      }, point.arm));
    }

    mount.replaceChildren(root);
  }

  /* --------------------------------------------------------------- drawer */

  const drawer = { node: null, token: 0, lastFocus: null };

  function openReceipt(run, { updateUrl = true } = {}) {
    closeDrawer({ restoreFocus: false });
    drawer.lastFocus = document.activeElement;
    const token = ++drawer.token;

    const closeBtn = el('button', { class: 'drawer-close', type: 'button' }, 'Close');
    closeBtn.addEventListener('click', () => closeDrawer());

    const body = el('div', { class: 'drawer-body', id: 'drawer-body' },
      el('p', { class: 'figure-status' }, loadingLine(`reading /api/run/${run.scenario}/${run.arm}`))
    );

    const aside = el('aside', {
      class: 'drawer',
      role: 'dialog',
      'aria-modal': 'true',
      'aria-labelledby': 'drawer-title',
      tabindex: '-1',
    },
      el('header', { class: 'drawer-head' },
        el('div', { class: 'drawer-head-top' },
          el('p', { class: 'drawer-label' }, 'Receipt'),
          closeBtn
        ),
        el('div', { class: 'drawer-head-main' },
          el('div', {},
            el('h2', { id: 'drawer-title' }, run.scenario ?? 'Run'),
            el('p', { class: 'drawer-sub' }, [run.arm, run.source, run.outcome].filter(Boolean).join(' · ') || '–')
          ),
          el('p', { class: 'drawer-score' },
            el('span', { class: 'drawer-score-value' }, run.strict ?? '–'),
            el('span', { class: 'drawer-score-label' }, 'strict')
          )
        )
      ),
      body
    );

    const scrim = el('div', { class: 'drawer-scrim' }, aside);
    scrim.addEventListener('mousedown', (event) => {
      if (event.target === scrim) closeDrawer();
    });

    $('#drawer-root').replaceChildren(scrim);
    document.body.classList.add('drawer-open');
    drawer.node = aside;
    aside.focus();
    if (updateUrl) writeParams({ run: `${run.scenario}/${run.arm}` });
    loadReceipt(run, token);
  }

  function closeDrawer({ restoreFocus = true } = {}) {
    if (!drawer.node) return;
    const last = drawer.lastFocus;
    drawer.node = null;
    drawer.token += 1;
    $('#drawer-root').replaceChildren();
    document.body.classList.remove('drawer-open');
    writeParams({ run: null });
    if (restoreFocus && last && document.contains(last)) last.focus();
  }

  function trapFocus(event) {
    const node = drawer.node;
    if (!node) return;
    const focusables = $$('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])', node)
      .filter((n) => n.offsetParent !== null || n === node);
    if (!focusables.length) return;
    const first = focusables[0];
    const last = focusables[focusables.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === node)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  async function loadReceipt(run, token) {
    const body = $('#drawer-body');
    if (!body) return;
    try {
      const data = await api(`/api/run/${encodeURIComponent(run.scenario)}/${encodeURIComponent(run.arm)}`);
      if (token !== drawer.token) return;
      body.replaceChildren(receiptContent(data || {}, run));
    } catch (err) {
      if (token !== drawer.token) return;
      body.replaceChildren(el('p', { class: 'status-line status-error' },
        `Could not load this receipt: ${err.message} `,
        el('button', { class: 'text-btn', type: 'button', onclick: () => loadReceipt(run, token) }, 'Retry')
      ));
    }
  }

  function metaItem(label, value, { tone = '', title } = {}) {
    return el('div', { class: 'meta' },
      el('span', { class: 'meta-label' }, label),
      el('span', { class: `meta-value${tone ? ` ${tone}` : ''}`, title: title || null }, String(value ?? '–'))
    );
  }

  function receiptSection(title, ...children) {
    return el('section', { class: 'receipt-section' },
      el('h3', { class: 'receipt-title' }, title),
      ...children
    );
  }

  function checkRow(label, data) {
    if (!data) return null;
    const total = num0(data.checked ?? data.total);
    const ok = data.ok != null ? num0(data.ok) : Math.max(0, total - num0(data.bad));
    const bad = data.bad != null ? num0(data.bad) : Math.max(0, total - ok);
    return el('div', { class: `check${bad ? ' has-bad' : ''}` },
      el('span', { class: 'check-label' }, label),
      el('span', { class: 'check-nums' }, `${fmtInt(ok)}/${fmtInt(total)}`),
      el('span', { class: 'check-note' }, total === 0 ? 'none checked' : bad ? `${fmtInt(bad)} not ok` : 'all ok')
    );
  }

  function shortStatus(status) {
    const raw = String(status ?? 'unknown');
    const value = raw.toLowerCase();
    if (value.startsWith('covered')) return { word: 'covered', tone: 'ok' };
    if (/(ungrounded|missing|bad|failed|not ok)/.test(value)) return { word: 'failed', tone: 'bad' };
    if (value.includes('partial')) return { word: 'partial', tone: '' };
    return { word: value.split(/[^a-z]+/).filter(Boolean)[0] || 'unknown', tone: '' };
  }

  function factRow(row) {
    const meta = [];
    const term = Number(row.term_ratio);
    if (row.term_ratio != null && Number.isFinite(term)) meta.push(`term ${(term * 100).toFixed(0)}%`);
    if (row.grounded_quote === true) meta.push('quote grounded');
    else if (row.grounded_quote === false) meta.push('quote not grounded');

    const status = shortStatus(row.status);

    return el('article', { class: 'fact' },
      el('p', { class: 'fact-line' },
        el('span', { class: `fact-status${status.tone ? ` is-${status.tone}` : ''}`, title: String(row.status ?? '') }, status.word),
        row.path ? el('span', { class: 'fact-path' }, row.path) : null
      ),
      row.claim ? el('p', { class: 'fact-claim' }, row.claim) : null,
      meta.length ? el('p', { class: 'fact-meta' }, meta.join(' · ')) : null
    );
  }

  function receiptContent(data, run) {
    const score = data.score || {};
    const providerTokens = data.usage?.input ?? data.session?.tokens?.input ?? run.input_tokens;
    const sessionId = data.session?.id ?? run.session_id;
    const out = document.createDocumentFragment();

    out.append(receiptSection('The record',
      el('div', { class: 'meta-grid' },
        metaItem('Provider tokens', fmtInt(providerTokens)),
        metaItem('Session', sessionId || '–', { title: sessionId || '' }),
        metaItem('Strict', score.strict ?? data.strict ?? run.strict ?? '–'),
        metaItem('Lexical', score.lexical ?? data.lexical ?? run.lexical ?? '–'),
        metaItem('Ceiling', ceilingText(data.ceiling ?? run.ceiling)),
        metaItem('Duration', fmtDuration(data.duration_s)),
        metaItem('Model', data.model || '–'),
        metaItem('Key sha256', data.key_sha256 ? `${String(data.key_sha256).slice(0, 12)}…` : '–', { title: data.key_sha256 || '' })
      )
    ));

    const checks = [checkRow('Citations', score.citations), checkRow('Quotes', score.quotes)].filter(Boolean);
    if (checks.length) {
      out.append(receiptSection('Checks', el('div', { class: 'check-grid' }, checks)));
    }

    const strictRows = Array.isArray(score.strict_rows) ? score.strict_rows : [];
    const lexicalRows = Array.isArray(score.lexical_rows) ? score.lexical_rows : [];
    if (strictRows.length || lexicalRows.length) {
      let mode = strictRows.length ? 'strict' : 'lexical';
      const list = el('div', {});
      const note = el('span', { class: 'receipt-note' });
      const paint = () => {
        const rows = mode === 'strict' ? strictRows : lexicalRows;
        note.textContent = `${rows.length} fact${rows.length === 1 ? '' : 's'} · ${mode}`;
        list.replaceChildren(...rows.map((row) => factRow(row)));
      };

      let toggle = null;
      if (strictRows.length && lexicalRows.length) {
        const strictBtn = el('button', { type: 'button', 'aria-pressed': 'true' }, 'strict');
        const lexBtn = el('button', { type: 'button', 'aria-pressed': 'false' }, 'lexical');
        strictBtn.addEventListener('click', () => {
          mode = 'strict';
          strictBtn.setAttribute('aria-pressed', 'true');
          lexBtn.setAttribute('aria-pressed', 'false');
          paint();
        });
        lexBtn.addEventListener('click', () => {
          mode = 'lexical';
          strictBtn.setAttribute('aria-pressed', 'false');
          lexBtn.setAttribute('aria-pressed', 'true');
          paint();
        });
        toggle = el('div', { class: 'segmented', role: 'group', 'aria-label': 'Scoring mode' }, strictBtn, lexBtn);
      }

      paint();
      out.append(receiptSection('Per-fact',
        el('div', { class: 'receipt-tools' }, toggle, note),
        list
      ));
    }

    const answer = typeof data.answer_text === 'string' ? data.answer_text : '';
    out.append(receiptSection('Answer',
      el('details', { class: 'answer-details' },
        el('summary', {}, `Answer -- ${intFormat.format(answer.length)} characters`),
        el('pre', { class: 'answer', tabindex: '0' }, answer || '(no answer text in this record)')
      )
    ));

    return out;
  }

  /* ------------------------------------------------------------ benchmark */

  const bench = {
    loaded: false,
    runs: [],
    counts: {},
    sortKey: 'scenario',
    sortDir: 1,
    filters: { scenario: '', source: '', text: '' },
  };

  const benchEls = {};

  function initBenchmark() {
    benchEls.rows = $('#bench-rows');
    benchEls.counts = $('#bench-counts');
    benchEls.shown = $('#bench-shown');
    benchEls.status = $('#bench-status');
    benchEls.scenario = $('#filter-scenario');
    benchEls.source = $('#filter-source');
    benchEls.text = $('#filter-text');
    benchEls.reset = $('#filter-reset');

    const params = readParams();
    bench.filters = {
      scenario: params.get('scenario') || '',
      source: params.get('source') || '',
      text: params.get('q') || '',
    };
    benchEls.text.value = bench.filters.text;

    benchEls.scenario.addEventListener('change', () => {
      bench.filters.scenario = benchEls.scenario.value;
      renderBenchmark();
    });
    benchEls.source.addEventListener('change', () => {
      bench.filters.source = benchEls.source.value;
      renderBenchmark();
    });
    benchEls.text.addEventListener('input', () => {
      bench.filters.text = benchEls.text.value;
      renderBenchmark();
    });
    benchEls.reset.addEventListener('click', () => {
      bench.filters = { scenario: '', source: '', text: '' };
      benchEls.scenario.value = '';
      benchEls.source.value = '';
      benchEls.text.value = '';
      renderBenchmark();
      benchEls.text.focus();
    });

    for (const btn of $$('#bench-table thead .sort')) {
      btn.addEventListener('click', () => {
        const key = btn.dataset.sort;
        if (bench.sortKey === key) bench.sortDir *= -1;
        else {
          bench.sortKey = key;
          bench.sortDir = 1;
        }
        renderBenchmark();
      });
    }

    benchEls.rows.replaceChildren(el('tr', {}, el('td', { colspan: '6' },
      el('p', { class: 'figure-status' }, loadingLine('reading /api/summary')))));
  }

  function setSummary(data) {
    bench.runs = Array.isArray(data.runs) ? data.runs : [];
    bench.counts = data && typeof data.counts === 'object' && data.counts ? data.counts : {};
    bench.loaded = true;
  }

  function syncFilterOptions() {
    const scenarios = [...new Set(bench.runs.map((run) => run.scenario).filter(Boolean))].sort();
    const sources = [...new Set(bench.runs.map((run) => run.source).filter(Boolean))].sort();
    bench.filters.scenario = setSelectOptions(benchEls.scenario, scenarios, bench.filters.scenario, 'All scenarios');
    bench.filters.source = setSelectOptions(benchEls.source, sources, bench.filters.source, 'All sources');
  }

  function setSelectOptions(select, values, current, placeholder) {
    const signature = values.join('\u0000');
    if (select.dataset.sig !== signature) {
      select.replaceChildren(
        el('option', { value: '' }, placeholder),
        ...values.map((value) => el('option', { value }, value))
      );
      select.dataset.sig = signature;
    }
    const effective = values.includes(current) ? current : '';
    select.value = effective;
    return effective;
  }

  function filteredRuns() {
    const q = bench.filters.text.trim().toLowerCase();
    return bench.runs.filter((run) => {
      if (bench.filters.scenario && run.scenario !== bench.filters.scenario) return false;
      if (bench.filters.source && run.source !== bench.filters.source) return false;
      if (!q) return true;
      return [run.scenario, run.arm, run.source, run.outcome, run.session_id]
        .filter(Boolean)
        .join(' ')
        .toLowerCase()
        .includes(q);
    });
  }

  function armRank(arm) {
    const a = String(arm ?? '').toLowerCase();
    if (a === 'whole') return -1;
    const m = a.match(/^(\d+(?:\.\d+)?)\s*([km])$/);
    if (m) return Number(m[1]) * (m[2] === 'm' ? 1000000 : 1000);
    if (a.startsWith('rag')) return 1e9;
    if (a.startsWith('top')) return 1e9 + 1;
    return 1e8;
  }

  function compareRuns(a, b) {
    const key = bench.sortKey;
    let result = 0;
    if (key === 'scenario') {
      result = String(a.scenario ?? '').localeCompare(String(b.scenario ?? '')) || armRank(a.arm) - armRank(b.arm);
    } else if (key === 'arm') {
      result = String(a.scenario ?? '').localeCompare(String(b.scenario ?? '')) || armRank(a.arm) - armRank(b.arm) || String(a.arm ?? '').localeCompare(String(b.arm ?? ''));
    } else if (key === 'source' || key === 'outcome') {
      result = String(a[key] ?? '').localeCompare(String(b[key] ?? ''));
    } else if (key === 'input_tokens') {
      result = num(a.input_tokens) - num(b.input_tokens);
    } else if (key === 'strict' || key === 'lexical') {
      result = (parseFraction(a[key]) ?? -1) - (parseFraction(b[key]) ?? -1);
    } else if (key === 'ceiling') {
      result = ceilingSort(a.ceiling) - ceilingSort(b.ceiling);
    } else if (key === 'citations') {
      result = num(a.citations_checked) - num(b.citations_checked) || num(a.citations_ok) - num(b.citations_ok);
    }
    if (result === 0) {
      result = String(a.scenario ?? '').localeCompare(String(b.scenario ?? '')) || armRank(a.arm) - armRank(b.arm);
    }
    return result * bench.sortDir;
  }

  function citationsText(run) {
    const ok = run.citations_ok;
    const checked = run.citations_checked;
    if (ok == null && checked == null) return '–';
    return `${ok == null ? '–' : fmtInt(ok)}/${checked == null ? '–' : fmtInt(checked)}`;
  }

  function runRow(run) {
    const tr = el('tr', {});
    tr.addEventListener('click', () => openReceipt(run));
    tr.append(
      el('td', { class: 'run-cell' },
        el('button', { class: 'row-open', type: 'button' },
          run.scenario ?? '–',
          el('span', { class: 'row-chevron', 'aria-hidden': 'true' }, '›')
        ),
        run.arm ? el('span', { class: 'row-arm' }, run.arm) : null
      ),
      el('td', { class: 'source-cell', 'data-label': 'Source' }, run.source ?? '–'),
      el('td', { class: 'num', 'data-label': 'Input tokens' }, fmtInt(run.input_tokens)),
      el('td', { class: 'num', 'data-label': 'Strict' }, run.strict ?? '–'),
      el('td', { class: 'num', 'data-label': 'Ceiling' }, ceilingText(run.ceiling)),
      el('td', { class: 'num', 'data-label': 'Citations' }, citationsText(run))
    );
    return tr;
  }

  function renderBenchmark() {
    if (!benchEls.rows) return;

    for (const th of $$('#bench-table thead th')) {
      const btn = th.querySelector('.sort');
      if (!btn) continue;
      const mark = btn.querySelector('.sort-mark');
      const active = btn.dataset.sort === bench.sortKey;
      th.removeAttribute('aria-sort');
      if (mark) mark.textContent = active ? (bench.sortDir === 1 ? '↑' : '↓') : '';
      if (active) th.setAttribute('aria-sort', bench.sortDir === 1 ? 'ascending' : 'descending');
    }

    if (!bench.loaded) {
      benchEls.shown.textContent = 'reading the record';
      return;
    }

    syncFilterOptions();
    const rows = filteredRuns().sort(compareRuns);
    benchEls.rows.replaceChildren(...rows.map(runRow));
    if (!rows.length) {
      benchEls.rows.replaceChildren(el('tr', {}, el('td', { class: 'empty-cell', colspan: '6' },
        emptyState(
          bench.runs.length ? 'No runs match these filters.' : 'No runs recorded.',
          bench.runs.length ? 'Clear a filter, or reset the bar above.' : 'The summary endpoint returned an empty matrix.'
        )
      )));
    }

    benchEls.shown.textContent = `showing ${fmtInt(rows.length)} of ${fmtInt(bench.runs.length)}`;
    benchEls.counts.textContent = '';
    benchEls.status.replaceChildren();
    renderSummary();

    if (activeTab === 'benchmark') {
      writeParams({
        scenario: bench.filters.scenario,
        source: bench.filters.source,
        q: bench.filters.text.trim(),
      });
    }
  }

  function meanStrict(runs) {
    const values = runs.map((run) => parseFraction(run.strict)).filter((value) => value != null);
    return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
  }

  function renderSummary() {
    const runsEl = $('#sum-runs');
    if (!runsEl) return;
    const counts = bench.counts || {};
    const runs = bench.runs || [];
    const mean = counts.strict_recall_mean != null ? Number(counts.strict_recall_mean) : meanStrict(runs);
    $('#sum-runs').textContent = fmtInt(counts.runs ?? runs.length);
    $('#sum-scenarios').textContent = fmtInt(counts.scenarios ?? new Set(runs.map((run) => run.scenario)).size);
    $('#sum-mean').textContent = mean == null || !Number.isFinite(mean) ? '–' : mean.toFixed(2);

    const whole = meanStrict(runs.filter((run) => run.arm === 'whole'));
    const capped = meanStrict(runs.filter((run) => run.arm !== 'whole'));
    const take = whole != null && capped != null
      ? `Whole-repo requests average ${whole.toFixed(2)} strict recall; capped arms average ${capped.toFixed(2)}.`
      : 'Open a row to see the provider tokens, checks and sealed-key facts behind it.';
    $('#sum-take').textContent = take;
  }

  function maybeOpenRunFromUrl() {
    if (activeTab !== 'benchmark') return;
    const runParam = readParams().get('run');
    if (!runParam) return;
    const [scenario, arm] = runParam.split('/');
    const run = bench.runs.find((r) => r.scenario === scenario && r.arm === arm);
    if (run) openReceipt(run, { updateUrl: false });
  }

  /* ------------------------------------------------------------------ try */

  let tryReady = false;
  const tryEls = {};

  function initTry() {
    if (tryReady) return;
    tryReady = true;
    tryEls.repo = $('#try-repo');
    tryEls.hint = $('#try-repo-hint');
    tryEls.budget = $('#try-budget');
    tryEls.task = $('#try-task');
    tryEls.taskError = $('#try-task-error');
    tryEls.manifest = $('#try-manifest');
    tryEls.dose = $('#try-dose');
    tryEls.output = $('#try-output');
    tryEls.recorderTitle = $('#recorder-title');
    tryEls.copy = $('#try-copy');
    tryEls.status = $('#try-status');

    tryEls.manifest.addEventListener('click', () => runDemo('manifest'));
    tryEls.dose.addEventListener('click', () => runDemo('dose'));
    tryEls.task.addEventListener('input', () => {
      if (tryEls.task.value.trim()) tryEls.taskError.hidden = true;
    });
    tryEls.copy.addEventListener('click', copyRecorder);
    tryEls.repo.addEventListener('change', () => updateRepoHint(tryEls.repo, tryEls.hint));
    updateTryButtons();
  }

  function ensureTryRepos(force = false) {
    loadRepos(force)
      .then(() => paintRepoSelects())
      .catch((err) => {
        for (const id of ['try-repo', 'verify-repo']) {
          const select = document.getElementById(id);
          if (!select) continue;
          select.disabled = true;
          select.replaceChildren(el('option', { value: '' }, 'Repositories unavailable'));
        }
        const status = $('#try-status');
        if (status) status.replaceChildren(statusLine(err.message || 'Could not load demo repositories.', 'error', () => ensureTryRepos(true)));
      });
  }

  function paintRepoSelects() {
    const repos = store.repos || [];
    for (const select of [$('#try-repo'), $('#verify-repo')]) {
      if (!select) continue;
      const current = select.value;
      select.replaceChildren(...repos.map((repo) => el('option', { value: repo.id }, repo.id)));
      if (repos.some((repo) => repo.id === current)) select.value = current;
      select.disabled = repos.length === 0;
      if (!repos.length) select.replaceChildren(el('option', { value: '' }, 'No demo repositories'));
    }
    updateRepoHint($('#try-repo'), $('#try-repo-hint'));
    updateRepoHint($('#verify-repo'), $('#verify-repo-hint'));
    updateTryButtons();
    updateVerifyButtons();
  }

  function updateRepoHint(select, hint) {
    if (!select || !hint) return;
    const repo = (store.repos || []).find((r) => r.id === select.value);
    if (!repo) {
      hint.textContent = '';
      return;
    }
    const bits = [];
    if (repo.files != null) bits.push(`${fmtInt(repo.files)} files`);
    if (repo.tokens != null) bits.push(`~${fmtInt(repo.tokens)} tokens`);
    if (repo.why) bits.push(repo.why);
    hint.textContent = bits.join(' · ');
  }

  function updateTryButtons() {
    if (!tryReady) return;
    const hasRepo = Boolean(store.repos) && Boolean(tryEls.repo.value) && !tryEls.repo.disabled;
    const busy = tryEls.manifest.dataset.busy === '1' || tryEls.dose.dataset.busy === '1';
    tryEls.manifest.disabled = !hasRepo || busy;
    tryEls.dose.disabled = !hasRepo || busy;
  }

  function setBusy(button, busy, busyLabel) {
    if (!button) return;
    if (busy) {
      if (!button.dataset.idle) button.dataset.idle = button.textContent;
      button.disabled = true;
      button.textContent = busyLabel || button.dataset.idle;
    } else {
      button.disabled = false;
      if (button.dataset.idle) button.textContent = button.dataset.idle;
    }
  }

  async function runDemo(kind) {
    const repo = tryEls.repo.value;
    if (!repo) return;
    const budgetRaw = tryEls.budget.value;
    const budget = budgetRaw === 'whole' ? 'whole' : Number(budgetRaw);
    let endpoint;
    let payload;
    let label;
    let command;

    if (kind === 'manifest') {
      endpoint = '/api/demo/manifest';
      payload = { repo, budget };
      label = 'manifest';
      command = `resident manifest --repo ${repo} --budget ${budget}`;
    } else {
      const task = tryEls.task.value.trim();
      if (!task) {
        tryEls.taskError.hidden = false;
        tryEls.task.focus();
        return;
      }
      endpoint = '/api/demo/dose';
      payload = { repo, task, budgets: [budget] };
      label = 'dose';
      command = `resident dose --repo ${repo} --budget ${budget}`;
    }

    const button = kind === 'manifest' ? tryEls.manifest : tryEls.dose;
    tryEls.status.replaceChildren();
    tryEls.manifest.dataset.busy = '1';
    tryEls.dose.dataset.busy = '1';
    setBusy(button, true, kind === 'manifest' ? 'Manifesting' : 'Measuring');
    updateTryButtons();

    tryEls.recorderTitle.textContent = `resident · ${label}`;
    tryEls.output.className = 'recorder-out is-pending';
    tryEls.output.textContent = `$ ${command}\n\nrunning`;
    tryEls.copy.disabled = true;

    try {
      const data = await api(endpoint, { method: 'POST', body: payload, timeout: 120000 });
      tryEls.output.className = 'recorder-out';
      tryEls.output.textContent = data && typeof data.text === 'string' && data.text ? data.text : '(no output)';
      tryEls.copy.disabled = false;
    } catch (err) {
      tryEls.output.className = 'recorder-out is-error';
      tryEls.output.textContent = `$ ${command}\n\nerror: ${err.message}`;
      tryEls.status.replaceChildren(statusLine(`${kind === 'manifest' ? 'Manifest' : 'Dose coverage'} failed: ${err.message}`));
    } finally {
      tryEls.manifest.dataset.busy = '0';
      tryEls.dose.dataset.busy = '0';
      setBusy(button, false);
      updateTryButtons();
    }
  }

  async function copyRecorder() {
    const text = tryEls.output.textContent || '';
    try {
      await navigator.clipboard.writeText(text);
      tryEls.copy.textContent = 'Copied';
      setTimeout(() => { tryEls.copy.textContent = 'Copy'; }, 1400);
    } catch {
      tryEls.copy.textContent = 'Copy failed';
    }
  }

  /* --------------------------------------------------------------- verify */

  let verifyReady = false;
  const verifyEls = {};

  function initVerify() {
    if (verifyReady) return;
    verifyReady = true;
    verifyEls.repo = $('#verify-repo');
    verifyEls.hint = $('#verify-repo-hint');
    verifyEls.answer = $('#verify-answer');
    verifyEls.answerError = $('#verify-answer-error');
    verifyEls.run = $('#verify-run');
    verifyEls.status = $('#verify-status');
    verifyEls.result = $('#verify-result');
    verifyEls.form = $('#verify-form');

    verifyEls.form.addEventListener('submit', (event) => {
      event.preventDefault();
      runVerify();
    });
    verifyEls.answer.addEventListener('input', () => {
      if (verifyEls.answer.value.trim()) verifyEls.answerError.hidden = true;
    });
    verifyEls.repo.addEventListener('change', () => updateRepoHint(verifyEls.repo, verifyEls.hint));
    updateVerifyButtons();
  }

  function ensureVerifyRepos(force = false) {
    loadRepos(force).then(() => paintRepoSelects());
  }

  function updateVerifyButtons() {
    if (!verifyReady) return;
    const hasRepo = Boolean(store.repos) && Boolean(verifyEls.repo.value) && !verifyEls.repo.disabled;
    verifyEls.run.disabled = !hasRepo || verifyEls.run.dataset.busy === '1';
  }

  async function runVerify() {
    const repo = verifyEls.repo.value;
    const answer = verifyEls.answer.value.trim();
    if (!answer) {
      verifyEls.answerError.hidden = false;
      verifyEls.answer.focus();
      return;
    }
    if (!repo) return;

    verifyEls.status.replaceChildren();
    verifyEls.run.dataset.busy = '1';
    setBusy(verifyEls.run, true, 'Verifying');
    updateVerifyButtons();
    verifyEls.result.setAttribute('aria-busy', 'true');
    verifyEls.result.replaceChildren(el('p', { class: 'figure-status' }, loadingLine('checking citations and quotes')));

    try {
      const data = await api('/api/demo/verify', { method: 'POST', body: { repo, answer }, timeout: 120000 });
      renderVerify(data || {});
    } catch (err) {
      verifyEls.result.replaceChildren();
      verifyEls.status.replaceChildren(statusLine(`Verification failed: ${err.message}`));
    } finally {
      verifyEls.run.dataset.busy = '0';
      setBusy(verifyEls.run, false);
      updateVerifyButtons();
      verifyEls.result.setAttribute('aria-busy', 'false');
    }
  }

  function normalizeCheck(obj) {
    if (!obj || typeof obj !== 'object') return null;
    const rows = Array.isArray(obj.rows) ? obj.rows : [];
    const total = num0(obj.total ?? obj.checked ?? rows.length);
    const bad = num0(obj.bad ?? rows.filter((row) => String(row.status ?? 'ok').toLowerCase() !== 'ok').length);
    const ok = obj.ok != null ? num0(obj.ok) : Math.max(0, total - bad);
    return { ...obj, rows, total, bad, ok };
  }

  function rangeText(row) {
    if (row.start == null) return '–';
    return row.end != null && row.end !== row.start ? `${row.start}–${row.end}` : String(row.start);
  }

  function parseFlaggedRows(text, kind) {
    if (typeof text !== 'string' || !text) return [];
    const marker = kind === 'quote' ? '[QUOTE]' : '[BAD]';
    const rows = [];
    for (const raw of text.split('\n')) {
      const line = raw.trim();
      if (!line.startsWith(`- ${marker}`)) continue;
      const rest = line.slice(2 + marker.length).trim();
      const sep = rest.indexOf(' -- ');
      if (sep < 0) continue;
      const location = rest.slice(0, sep).trim();
      const detail = rest.slice(sep + 4).trim();
      const m = location.match(/^(.*):(\d+)$/);
      const path = m ? m[1] : location;
      const lineNo = m ? Number(m[2]) : null;
      if (kind === 'quote') rows.push({ path, line: lineNo, quote: detail, status: 'not near' });
      else rows.push({ path, start: lineNo, end: null, status: detail });
    }
    return rows;
  }

  function checkBlock(name, data, kind) {
    const counts = el('div', { class: 'check-counts' },
      el('span', { class: 'is-good' }, `${fmtInt(data.ok)} ok`),
      el('span', { class: data.bad ? 'is-bad' : '' }, `${fmtInt(data.bad)} bad`),
      el('span', {}, `${fmtInt(data.total)} total`)
    );
    const block = el('section', { class: 'check-block' },
      el('div', { class: 'check-head' }, el('h3', {}, name), counts)
    );

    if (!data.rows.length) {
      block.append(emptyState(
        data.total ? 'Summary counts only.' : `No ${kind}s checked.`,
        data.total
          ? 'Per-row detail is not in this response. The verifier output below lists the flagged lines.'
          : 'The verifier found nothing to check in this answer.'
      ));
      return block;
    }

    const tbody = el('tbody');
    for (const row of data.rows) {
      const status = String(row.status ?? 'ok');
      const good = status.toLowerCase() === 'ok';
      if (kind === 'quote') {
        tbody.append(el('tr', {},
          el('td', {}, el('span', { class: 'cell-mark' }, el('span', { class: `mark ${good ? 'mark-signal' : 'mark-alarm'}`, 'aria-hidden': 'true' }), status)),
          el('td', {}, `${row.path ?? '–'}${row.line != null ? `:${row.line}` : ''}`),
          el('td', { class: 'num' }, row.answer_line != null ? `L${row.answer_line}` : '–'),
          el('td', {}, el('span', { class: 'quote-text', title: row.quote || '' }, row.quote || '–'))
        ));
      } else {
        tbody.append(el('tr', {},
          el('td', {}, el('span', { class: 'cell-mark' }, el('span', { class: `mark ${good ? 'mark-signal' : 'mark-alarm'}`, 'aria-hidden': 'true' }), status)),
          el('td', {}, row.path ?? '–'),
          el('td', { class: 'num' }, rangeText(row)),
          el('td', { class: 'num' }, row.file_lines != null ? `${fmtInt(row.file_lines)} lines` : '–')
        ));
      }
    }

    const head = kind === 'quote'
      ? ['Status', 'Location', 'Answer line', 'Quote']
      : ['Status', 'Path', 'Range', 'File'];

    block.append(el('table', { class: 'plain-table' },
      el('thead', {}, el('tr', {}, head.map((label, i) => el('th', { scope: 'col', class: i >= 2 && kind !== 'quote' ? 'num' : '' }, label)))),
      tbody
    ));
    if (data.flaggedOnly) {
      block.append(el('p', { class: 'pane-note' }, 'The verifier output lists only the flagged rows; the counts above cover everything checked.'));
    }
    return block;
  }

  function renderVerify(data) {
    const citations = normalizeCheck(data.citations);
    const quotes = normalizeCheck(data.quotes);
    const parts = [];

    if (citations && !citations.rows.length) {
      const rows = parseFlaggedRows(data.text, 'citation');
      if (rows.length) {
        citations.rows = rows;
        citations.flaggedOnly = true;
      }
    }
    if (quotes && !quotes.rows.length) {
      const rows = parseFlaggedRows(data.text, 'quote');
      if (rows.length) {
        quotes.rows = rows;
        quotes.flaggedOnly = true;
      }
    }

    if (citations || quotes) {
      const citBad = citations ? citations.bad : 0;
      const quoteBad = quotes ? quotes.bad : 0;
      parts.push(el('p', { class: `status-line ${citBad || quoteBad ? 'status-warn' : 'status-ok'}` },
        citBad || quoteBad
          ? `${fmtInt(citBad)} bad citation${citBad === 1 ? '' : 's'}, ${fmtInt(quoteBad)} quote${quoteBad === 1 ? '' : 's'} not near`
          : 'Every citation resolves and every quote sits near the line it cites.'
      ));
    }
    if (citations) parts.push(checkBlock('Citations', citations, 'citation'));
    if (quotes) parts.push(checkBlock('Quotes', quotes, 'quote'));
    if (!citations && !quotes) parts.push(emptyState('Nothing to show.', 'The verifier returned no citation or quote payload.'));

    if (typeof data.text === 'string' && data.text.trim()) {
      parts.push(el('details', { class: 'output-details' },
        el('summary', {}, 'Verifier output'),
        el('pre', {}, data.text)
      ));
    }

    verifyEls.result.replaceChildren(...parts);
  }

  /* --------------------------------------------------------------- ledger */

  const ledgerEls = {};
  let ledgerReady = false;

  function initLedger() {
    if (ledgerReady) return;
    ledgerReady = true;
    ledgerEls.list = $('#ledger-list');
    ledgerEls.count = $('#ledger-count');
    ledgerEls.status = $('#ledger-status');
    ledgerEls.search = $('#ledger-search');
    ledgerEls.search.addEventListener('input', renderLedger);
  }

  function ensureClaims(force = false) {
    if (!ledgerEls.list) return;
    loadClaims(force)
      .then(() => {
        renderLedger();
      })
      .catch((err) => {
        ledgerEls.status.replaceChildren(statusLine(`Could not load the ledger: ${err.message}`, 'error', () => ensureClaims(true)));
        ledgerEls.list.replaceChildren();
        ledgerEls.count.textContent = '';
      });
  }

  function renderLedger() {
    if (!ledgerEls.list) return;
    if (!store.claims) {
      ledgerEls.list.replaceChildren(el('li', {}, el('p', { class: 'figure-status' }, loadingLine('reading /api/claims'))));
      return;
    }
    ledgerEls.status.replaceChildren();
    const q = ledgerEls.search.value.trim().toLowerCase();
    const rows = store.claims.filter((row) => !q
      || [row.claim, row.artifact, row.status].filter(Boolean).join(' ').toLowerCase().includes(q));
    ledgerEls.count.textContent = `${fmtInt(rows.length)} of ${fmtInt(store.claims.length)}`;
    ledgerEls.list.replaceChildren(...rows.map(claimRow));
    if (!rows.length) {
      ledgerEls.list.append(el('li', {},
        emptyState(
          store.claims.length ? 'No claims match that search.' : 'The ledger is empty.',
          store.claims.length ? 'Try a different word, or clear the search.' : 'The claims endpoint returned no rows.'
        )
      ));
    }
  }

  function claimRow(row) {
    const full = String(row.status ?? 'unknown');
    const kind = statusKind(full);
    const mark = kind === 'supported' ? 'mark-mute' : markClass(kind);
    return el('li', { class: 'claim' },
      el('span', { class: 'claim-status' },
        el('span', { class: `mark ${mark}`, 'aria-hidden': 'true' }),
        full
      ),
      el('p', { class: 'claim-text' }, row.claim || '–'),
      el('p', { class: 'claim-artifact' }, row.artifact || '')
    );
  }

  /* -------------------------------------------------------------- routing */

  const TABS = ['benchmark', 'try', 'verify', 'ledger'];
  let activeTab = 'benchmark';

  function tabFromUrl() {
    const tab = readParams().get('tab');
    return TABS.includes(tab) ? tab : 'benchmark';
  }

  function selectTab(name, { updateUrl = true } = {}) {
    if (!TABS.includes(name)) name = 'benchmark';
    activeTab = name;
    for (const link of $$('.rail-link')) {
      const tab = link.dataset.tab;
      const active = tab === name;
      if (active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
      const pane = $(`#pane-${tab}`);
      if (pane) pane.hidden = !active;
    }
    if (updateUrl) {
      writeParams({ tab: name, run: name === 'benchmark' ? readParams().get('run') : null });
    }
    if (name === 'benchmark') renderBenchmark();
    if (name === 'try') ensureTryRepos();
    if (name === 'verify') ensureVerifyRepos();
    if (name === 'ledger') {
      initLedger();
      ensureClaims();
    }
    document.title = `${capitalize(name === 'try' ? 'Try it' : name)} -- Resident Console`;
  }

  function initRail() {
    for (const link of $$('.rail-link')) {
      link.addEventListener('click', (event) => {
        event.preventDefault();
        selectTab(link.dataset.tab);
      });
    }
  }

  /* --------------------------------------------------------------- health */

  async function checkHealth(boxId, labelId) {
    const box = document.getElementById(boxId);
    const label = document.getElementById(labelId);
    if (!box || !label) return;
    try {
      const data = await api('/healthz', { timeout: 5000 });
      box.classList.add(data && data.ok ? 'is-ok' : 'is-bad');
      label.textContent = data && data.ok ? 'API online' : 'API reached';
    } catch {
      box.classList.add('is-bad');
      label.textContent = 'API offline';
    }
  }

  /* ----------------------------------------------------------------- init */

  function init() {
    const path = location.pathname.replace(/\/+$/, '') || '/';
    const onConsole = path === '/console';

    if (onConsole) {
      $('#page-cover').hidden = true;
      $('#page-console').hidden = false;
      initRail();
      initBenchmark();
      initTry();
      initVerify();
      initLedger();
      checkHealth('rail-health', 'rail-health-label');
      selectTab(tabFromUrl(), { updateUrl: false });
      ensureClaims();
      loadRepos().then(() => paintRepoSelects()).catch(() => {});
      loadSummary()
        .then((data) => {
          setSummary(data);
          renderBenchmark();
          maybeOpenRunFromUrl();
        })
        .catch((err) => {
          bench.loaded = false;
          benchEls.status.replaceChildren(statusLine(`Could not load /api/summary: ${err.message}`, 'error', () => {
            loadSummary(true).then((data) => {
              setSummary(data);
              renderBenchmark();
            }).catch((retryErr) => {
              benchEls.status.replaceChildren(statusLine(`Could not load /api/summary: ${retryErr.message}`));
            });
          }));
        });
    } else {
      $('#page-cover').hidden = false;
      $('#page-console').hidden = true;
      checkHealth('cover-health', 'cover-health-label');
      drawCover();
    }

    document.addEventListener('keydown', (event) => {
      if (!drawer.node) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        closeDrawer();
      } else if (event.key === 'Tab') {
        trapFocus(event);
      }
    });
  }

  init();
})();
