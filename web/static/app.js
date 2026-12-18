/* Resident console.
   Vanilla JS, no build step, no dependencies. Dynamic text reaches the page
   through textContent only; innerHTML is never used. */
(() => {
  'use strict';

  const WINDOW_TOKENS = 4194304;
  const RECALL_TOTAL = 16;
  const TABS = ['benchmark', 'try', 'verify', 'ledger'];
  const TAB_TITLES = { benchmark: 'Recorded runs', try: 'Manifest and dose', verify: 'Verify an answer', ledger: 'Claims' };
  const COVER_RUNS = ['aiohttp-pool/whole', 'aiohttp-timeout/200k', 'prometheus-tsdb/whole'];
  const intFormat = new Intl.NumberFormat('en-US');

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const enc = encodeURIComponent;

  /* ------------------------------------------------------------ DOM helpers */

  function append(node, children) {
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
      else if (key === 'text') node.textContent = String(value);
      else if (key === 'style' && typeof value === 'object') Object.assign(node.style, value);
      else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? '' : String(value));
    }
    append(node, children);
    return node;
  }

  function svg(tag, attrs = {}, ...children) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value == null || value === false) continue;
      node.setAttribute(key, String(value));
    }
    append(node, children);
    return node;
  }

  function notice(message, { kind = 'error', retry } = {}) {
    return el('span', { class: `notice-inline is-${kind}` },
      message,
      retry ? el('button', { class: 'text-button', type: 'button', onclick: retry }, 'Retry') : null
    );
  }

  function setNotice(node, message, options) {
    if (!node) return;
    node.className = `notice ${options && options.kind ? `is-${options.kind}` : 'is-error'}`;
    node.replaceChildren(...(message ? [notice(message, options)] : []));
    if (!message) node.className = 'notice';
  }

  function emptyBlock(title, hint) {
    return el('div', { class: 'empty' },
      el('p', { class: 'empty-title' }, title),
      hint ? el('p', { class: 'empty-hint' }, hint) : null
    );
  }

  /* --------------------------------------------------------------- format */

  const fmtInt = (value) => {
    const n = Number(value);
    return value == null || value === '' || !Number.isFinite(n) ? '–' : intFormat.format(n);
  };
  const numOrNull = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);

  function parseFraction(value) {
    if (typeof value !== 'string') return null;
    const m = value.trim().match(/^(\d+)\s*\/\s*(\d+)$/);
    return m ? { num: Number(m[1]), den: Number(m[2]) } : null;
  }

  function fractionText(ok, total) {
    return numOrNull(ok) != null && numOrNull(total) != null ? `${fmtInt(ok)} of ${fmtInt(total)}` : '–';
  }

  function fractionValue(ok, total) {
    const o = numOrNull(ok);
    const t = numOrNull(total);
    return o != null && t ? o / t : null;
  }

  function ceilingText(ceiling) {
    if (typeof ceiling === 'string') return ceiling;
    if (ceiling && typeof ceiling === 'object' && ceiling.visible != null && ceiling.total != null) {
      return `${ceiling.visible}/${ceiling.total}`;
    }
    return '–';
  }

  function fmtDuration(seconds) {
    const s = Number(seconds);
    if (!Number.isFinite(s)) return '–';
    if (s < 60) return `${s.toFixed(1)} s`;
    return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;
  }

  const pct = (fraction) => `${(fraction * 100).toFixed(1)}%`;

  /* Status words map to one of four tones. Colour always comes with the word. */
  function toneOf(status) {
    const s = String(status ?? '').toLowerCase();
    if (['ok', 'covered', 'supported', 'succeeded', 'unique', 'pass'].includes(s)) return 'good';
    if (['partial', 'weak', 'ambiguous', 'estimate', 'not-discriminating'].includes(s)) return 'partial';
    if (['bad', 'ungrounded', 'path-missing', 'missing', 'unsupported', 'failed', 'not near'].includes(s)) return 'bad';
    return 'neutral';
  }

  function toneSpan(status) {
    return el('span', { class: `tone tone-${toneOf(status)}` }, status);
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
      if (err.name === 'AbortError') throw new ApiError(`no reply after ${Math.round(timeout / 1000)} s`, 0);
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  /* -------------------------------------------------------- cached loaders */

  const store = {
    summary: null, summaryPending: null,
    repos: null, reposPending: null,
    claims: null, claimsPending: null,
  };

  function cached(key, path, fallback) {
    const pendingKey = `${key}Pending`;
    return (force = false) => {
      if (store[key] && !force) return Promise.resolve(store[key]);
      if (store[pendingKey] && !force) return store[pendingKey];
      store[pendingKey] = api(path)
        .then((data) => {
          store[key] = data ?? fallback;
          return store[key];
        })
        .finally(() => { store[pendingKey] = null; });
      return store[pendingKey];
    };
  }

  const loadSummary = cached('summary', '/api/summary', { counts: {}, runs: [] });
  const loadRepos = cached('repos', '/api/demo/repos', []);
  const loadClaims = cached('claims', '/api/claims', []);

  /* ----------------------------------------------------------- URL state */

  const params = () => new URLSearchParams(location.search);

  function setParams(updates) {
    const next = params();
    for (const [key, value] of Object.entries(updates)) {
      if (value == null || value === '') next.delete(key);
      else next.set(key, value);
    }
    const query = next.toString();
    history.replaceState(null, '', location.pathname + (query ? `?${query}` : ''));
  }

  const currentTab = () => {
    const tab = params().get('tab');
    return TABS.includes(tab) ? tab : 'benchmark';
  };

  /* -------------------------------------------------------------- health */

  async function checkHealth(selector) {
    const node = $(selector);
    if (!node) return;
    let ok = false;
    try {
      const data = await api('/healthz', { timeout: 8000 });
      ok = Boolean(data && data.ok === true);
    } catch {
      ok = false;
    }
    node.textContent = ok ? 'API responding' : 'API not responding';
    node.dataset.state = ok ? 'good' : 'bad';
  }

  /* ---------------------------------------------------------------- cover */

  function loadCover(force = false) {
    const mounts = ['#window-mount', '#recall-mount', '#receipts-mount'].map((s) => $(s)).filter(Boolean);
    for (const mount of mounts) mount.replaceChildren(el('p', { class: 'status' }, 'Loading the record.'));
    loadSummary(force)
      .then((data) => {
        const runs = Array.isArray(data.runs) ? data.runs : [];
        renderStats(runs);
        renderWindowBars(runs);
        renderRecall(runs);
        renderCoverReceipts(runs);
      })
      .catch((err) => {
        for (const mount of mounts) {
          mount.replaceChildren(notice(`The record did not load: ${err.message}.`, { retry: () => loadCover(true) }));
        }
      });
  }

  function renderStats(runs) {
    const tokens = runs.map((r) => ({ t: numOrNull(r.input_tokens), r })).filter((x) => x.t != null);
    const top = tokens.reduce((best, x) => (!best || x.t > best.t ? x : best), null);
    const ok = runs.reduce((sum, r) => sum + (numOrNull(r.citations_ok) ?? 0), 0);
    const checked = runs.reduce((sum, r) => sum + (numOrNull(r.citations_checked) ?? 0), 0);
    const set = (id, text) => { const n = $(id); if (n) n.textContent = text; };
    set('#stat-largest', top ? `${fmtInt(top.t)} (${pct(top.t / WINDOW_TOKENS)})` : '–');
    set('#stat-runs', fmtInt(runs.length));
    set('#stat-cites', checked ? `${fmtInt(ok)} of ${fmtInt(checked)}` : '–');
  }

  const SCALE_TICKS = [0, 1000000, 2000000, 3000000, 4000000];

  function tickMarks(showLabels) {
    const frag = document.createDocumentFragment();
    for (const v of SCALE_TICKS) {
      const left = Math.min(1, v / WINDOW_TOKENS) * 100;
      frag.append(el('span', { class: 'bar-tick', style: { left: `${left}%` } }));
      if (showLabels) {
        const shift = v === 0 ? 'none' : v === SCALE_TICKS[SCALE_TICKS.length - 1] ? 'translateX(-100%)' : 'translateX(-50%)';
        frag.append(el('span', { class: 'bar-tick-label', style: { left: `${left}%`, transform: shift } },
          v === 0 ? '0' : `${v / 1000000}M`));
      }
    }
    return frag;
  }

  function renderWindowBars(runs) {
    const mount = $('#window-mount');
    if (!mount) return;
    const largest = new Map();
    for (const run of runs) {
      const tokens = numOrNull(run.input_tokens);
      if (tokens == null) continue;
      const prev = largest.get(run.scenario);
      if (!prev || tokens > prev.tokens) largest.set(run.scenario, { tokens, arm: run.arm });
    }
    if (!largest.size) {
      mount.replaceChildren(emptyBlock('No runs with provider token counts.', 'The record has no input token counts to draw.'));
      return;
    }

    const rows = [...largest.entries()].sort((a, b) => b[1].tokens - a[1].tokens);
    const list = el('ul', { class: 'bars' });

    list.append(el('li', { class: 'bar-row bar-axis', 'aria-hidden': 'true' },
      el('span', { class: 'bar-name' }, ''),
      el('span', { class: 'bar-track' }, tickMarks(true)),
      el('span', { class: 'bar-value' }, 'tokens')
    ));

    list.append(el('li', { class: 'bar-row bar-window' },
      el('span', { class: 'bar-name' }, 'Window'),
      el('span', { class: 'bar-track', 'aria-hidden': 'true' }),
      el('span', { class: 'bar-value' }, `${fmtInt(WINDOW_TOKENS)} tokens`)
    ));

    rows.forEach(([scenario, { tokens, arm }], i) => {
      const share = Math.min(1, tokens / WINDOW_TOKENS);
      list.append(el('li', { class: 'bar-row' + (i === 0 ? ' is-largest' : '') },
        el('span', { class: 'bar-name' }, scenario),
        el('span', {
          class: 'bar-track',
          role: 'img',
          'aria-label': `${scenario}, arm ${arm}: ${fmtInt(tokens)} tokens, ${pct(share)} of the window`,
          title: `${arm}: ${fmtInt(tokens)} of ${fmtInt(WINDOW_TOKENS)} tokens`,
        }, el('span', { class: 'bar-fill', style: { width: pct(share) } })),
        el('span', { class: 'bar-value' }, `${fmtInt(tokens)} tokens, ${pct(share)}`)
      ));
    });
    mount.replaceChildren(list);
  }

  function recallCount(run) {
    const fraction = parseFraction(run.strict);
    if (fraction) return fraction.num;
    return typeof run.strict_recall === 'number' ? Math.round(run.strict_recall * RECALL_TOTAL) : null;
  }

  const isRetrievalArm = (arm) => /rag|top|retriev/i.test(String(arm ?? ''));

  function renderRecall(runs) {
    const mount = $('#recall-mount');
    if (!mount) return;
    const points = runs
      .filter((run) => run.scenario === 'aiohttp-timeout')
      .map((run) => ({ arm: run.arm, x: numOrNull(run.input_tokens), y: recallCount(run) }))
      .filter((p) => p.x != null && p.x > 0 && p.y != null)
      .sort((a, b) => a.x - b.x);

    if (!points.length) {
      mount.replaceChildren(emptyBlock('No aiohttp-timeout runs in the record.', 'The chart needs at least one recorded arm with recall and token counts.'));
      return;
    }

    const W = 760;
    const H = 340;
    const L = 54;
    const R = 26;
    const T = 30;
    const B = 58;
    const plotW = W - L - R;
    const plotH = H - T - B;
    const xMin = 30000;
    const xMax = 5000000;
    const lx = (v) => Math.log10(Math.max(v, xMin));
    const px = (v) => L + ((lx(v) - lx(xMin)) / (lx(xMax) - lx(xMin))) * plotW;
    const py = (v) => T + plotH - (v / RECALL_TOTAL) * plotH;

    const root = svg('svg', {
      viewBox: `0 0 ${W} ${H}`,
      role: 'img',
      'aria-label': `Strict recall of 16 facts against provider input tokens, aiohttp-timeout, ${points.length} recorded arms. The table below lists every value.`,
    });

    root.append(svg('text', { class: 'chart-axis', x: L, y: T - 12, 'text-anchor': 'start' }, 'Facts recalled, of 16'));
    root.append(svg('line', { class: 'chart-axis-line', x1: L, x2: L, y1: T, y2: py(0) }));

    for (let v = 0; v <= RECALL_TOTAL; v += 4) {
      root.append(svg('line', { class: 'chart-grid', x1: L, x2: W - R, y1: py(v), y2: py(v) }));
      root.append(svg('text', { class: 'chart-axis', x: L - 8, y: py(v) + 4, 'text-anchor': 'end' }, String(v)));
    }

    const major = [[100000, '100k'], [1000000, '1M'], [4000000, '4M']];
    const minor = [50000, 200000, 500000, 2000000];
    root.append(svg('line', { class: 'chart-axis-line', x1: L, x2: W - R, y1: py(0), y2: py(0) }));
    for (const value of minor) {
      root.append(svg('line', { class: 'chart-axis-line', x1: px(value), x2: px(value), y1: py(0), y2: py(0) + 4 }));
    }
    for (const [value, label] of major) {
      root.append(svg('line', { class: 'chart-axis-line', x1: px(value), x2: px(value), y1: py(0), y2: py(0) + 6 }));
      root.append(svg('text', { class: 'chart-axis', x: px(value), y: H - 20, 'text-anchor': 'middle' }, label));
    }

    const edge = px(WINDOW_TOKENS);
    root.append(svg('line', { class: 'chart-window', x1: edge, x2: edge, y1: T, y2: py(0) }));
    root.append(svg('text', { class: 'chart-window-label', x: edge - 6, y: T - 12, 'text-anchor': 'end' }, '4M window'));

    root.append(svg('text', { class: 'chart-axis', x: L, y: H - 4, 'text-anchor': 'start' }, 'Provider input tokens, log scale'));

    const direct = points.filter((p) => !isRetrievalArm(p.arm));
    if (direct.length > 1) {
      const line = direct.map((p) => `${px(p.x).toFixed(1)},${py(p.y).toFixed(1)}`);
      root.append(svg('path', {
        class: 'chart-area',
        d: `M ${line[0]} L ${line.slice(1).join(' L ')} L ${px(direct[direct.length - 1].x).toFixed(1)},${py(0)} L ${px(direct[0].x).toFixed(1)},${py(0)} Z`,
      }));
      root.append(svg('polyline', { class: 'chart-line', points: line.join(' ') }));
    }

    let lastLabelX = -Infinity;
    for (const p of points) {
      const open = isRetrievalArm(p.arm);
      const cx = px(p.x);
      const cy = py(p.y);
      root.append(svg('circle', { class: open ? 'chart-point-open' : 'chart-point', cx: cx.toFixed(1), cy: cy.toFixed(1), r: 5.5 }));
      const below = cx - lastLabelX < 38;
      root.append(svg('text', {
        class: 'chart-label',
        x: cx.toFixed(1),
        y: (below ? cy + 20 : cy - 12).toFixed(1),
        'text-anchor': cx > W - R - 40 ? 'end' : 'middle',
      }, p.arm));
      lastLabelX = cx;
    }

    const table = el('table', { class: 'data' },
      el('thead', {}, el('tr', {},
        el('th', { scope: 'col' }, 'Arm'),
        el('th', { scope: 'col', class: 'num' }, 'Input tokens'),
        el('th', { scope: 'col', class: 'num' }, 'Strict recall')
      )),
      el('tbody', {}, points.map((p) => el('tr', {},
        el('th', { scope: 'row' }, p.arm),
        el('td', { class: 'num' }, fmtInt(p.x)),
        el('td', { class: 'num' }, `${p.y} of ${RECALL_TOTAL}`)
      )))
    );

    mount.replaceChildren(
      root,
      el('p', { class: 'chart-legend' },
        el('span', {}, el('span', { class: 'legend-dot' }), ' truncation or dose arm (connected)'),
        el('span', {}, el('span', { class: 'legend-dot is-open' }), ' retrieval arm at the same budget')
      ),
      el('details', {}, el('summary', {}, 'Show the values'), el('div', { class: 'table-scroll' }, table))
    );
  }

  function renderCoverReceipts(runs) {
    const mount = $('#receipts-mount');
    if (!mount) return;
    const byKey = new Map(runs.map((run) => [`${run.scenario}/${run.arm}`, run]));
    const rows = COVER_RUNS.map((key) => {
      const run = byKey.get(key);
      const [scenario, arm] = key.split('/');
      if (!run) {
        return el('tr', {},
          el('th', { scope: 'row' }, scenario),
          el('td', {}, arm),
          el('td', { colspan: 3 }, 'Not in the record.')
        );
      }
      return el('tr', {},
        el('th', { scope: 'row' },
          el('a', { href: `/console?tab=benchmark&run=${enc(key)}` }, scenario)
        ),
        el('td', {}, arm),
        el('td', { class: 'num' }, `${fmtInt(run.input_tokens)} tokens`),
        el('td', { class: 'num' }, run.strict ?? '–'),
        el('td', { class: 'num' }, fractionText(run.citations_ok, run.citations_checked))
      );
    });
    mount.replaceChildren(el('table', { class: 'data receipts-table' },
      el('thead', {}, el('tr', {},
        el('th', { scope: 'col' }, 'Scenario'),
        el('th', { scope: 'col' }, 'Arm'),
        el('th', { scope: 'col', class: 'num' }, 'Input tokens'),
        el('th', { scope: 'col', class: 'num' }, 'Strict'),
        el('th', { scope: 'col', class: 'num' }, 'Citations')
      )),
      el('tbody', {}, rows)
    ));
  }

  /* ------------------------------------------------------------- benchmark */

  const bench = {
    sortKey: 'scenario',
    sortDir: 1,
    filters: { scenario: '', source: '', text: '' },
    built: false,
  };

  const SORTS = {
    scenario: { get: (r) => r.scenario ?? '', text: true },
    arm: { get: (r) => r.arm ?? '', text: true },
    source: { get: (r) => r.source ?? '', text: true },
    outcome: { get: (r) => r.outcome ?? '', text: true },
    input_tokens: { get: (r) => numOrNull(r.input_tokens) },
    strict: { get: (r) => numOrNull(r.strict_recall) },
    ceiling: { get: (r) => { const f = parseFraction(r.ceiling); return f && f.den ? f.num / f.den : null; } },
    citations: { get: (r) => fractionValue(r.citations_ok, r.citations_checked) },
  };

  function sortRuns(runs) {
    const sort = SORTS[bench.sortKey] || SORTS.scenario;
    return runs.slice().sort((x, y) => {
      const a = sort.get(x);
      const b = sort.get(y);
      if (a == null || b == null) {
        if (a == null && b == null) return 0;
        return a == null ? 1 : -1;
      }
      let cmp = typeof a === 'string' ? a.localeCompare(b) : a - b;
      cmp *= bench.sortDir;
      if (cmp) return cmp;
      return `${x.scenario}/${x.arm}`.localeCompare(`${y.scenario}/${y.arm}`);
    });
  }

  function filteredRuns(runs) {
    const { scenario, source, text } = bench.filters;
    const q = text.trim().toLowerCase();
    return runs.filter((run) => {
      if (scenario && run.scenario !== scenario) return false;
      if (source && run.source !== source) return false;
      if (!q) return true;
      return [run.scenario, run.arm, run.session_id, run.source, run.outcome]
        .some((value) => String(value ?? '').toLowerCase().includes(q));
    });
  }

  function fillSelect(select, values, placeholder) {
    select.replaceChildren(el('option', { value: '' }, placeholder));
    for (const value of values) select.append(el('option', { value }, value));
  }

  function buildBenchControls() {
    if (bench.built) return;
    bench.built = true;

    $('#filter-scenario').addEventListener('change', (e) => { bench.filters.scenario = e.target.value; renderBench(); });
    $('#filter-source').addEventListener('change', (e) => { bench.filters.source = e.target.value; renderBench(); });
    $('#filter-text').addEventListener('input', (e) => { bench.filters.text = e.target.value; renderBench(); });
    $('#filter-reset').addEventListener('click', () => {
      bench.filters = { scenario: '', source: '', text: '' };
      $('#filter-scenario').value = '';
      $('#filter-source').value = '';
      $('#filter-text').value = '';
      renderBench();
    });

    for (const button of $$('#bench-table button.sort')) {
      button.addEventListener('click', () => {
        const key = button.dataset.sort;
        if (bench.sortKey === key) {
          bench.sortDir *= -1;
        } else {
          bench.sortKey = key;
          bench.sortDir = SORTS[key] && SORTS[key].text ? 1 : -1;
        }
        renderBench();
      });
    }
  }

  function renderBench() {
    const counts = $('#bench-counts');
    const rowsEl = $('#bench-rows');
    if (!rowsEl) return;
    const data = store.summary;
    if (!data) {
      counts.textContent = '';
      rowsEl.replaceChildren();
      return;
    }

    const all = Array.isArray(data.runs) ? data.runs : [];
    const scenarios = [...new Set(all.map((r) => r.scenario).filter(Boolean))].sort();
    const sources = [...new Set(all.map((r) => r.source).filter(Boolean))].sort();
    const current = bench.filters;
    fillSelect($('#filter-scenario'), scenarios, 'All scenarios');
    fillSelect($('#filter-source'), sources, 'All sources');
    $('#filter-scenario').value = current.scenario;
    $('#filter-source').value = current.source;

    const shown = sortRuns(filteredRuns(all));
    counts.textContent = shown.length === all.length
      ? `${fmtInt(all.length)} runs`
      : `${fmtInt(shown.length)} of ${fmtInt(all.length)} runs`;

    for (const button of $$('#bench-table button.sort')) {
      const th = button.closest('th');
      if (button.dataset.sort === bench.sortKey) {
        th.setAttribute('aria-sort', bench.sortDir > 0 ? 'ascending' : 'descending');
      } else {
        th.removeAttribute('aria-sort');
      }
    }

    if (!shown.length) {
      rowsEl.replaceChildren(el('tr', {}, el('td', { colspan: 8 },
        emptyBlock('No runs match these filters.', 'Clear the filters to see the full record.')
      )));
      return;
    }

    rowsEl.replaceChildren(...shown.map((run) => el('tr', {},
      el('th', { scope: 'row' },
        el('button', { class: 'row-link', type: 'button', onclick: () => openReceipt(run) }, run.scenario ?? '–')
      ),
      el('td', {}, run.arm ?? '–'),
      el('td', {}, run.source ?? '–'),
      el('td', {}, run.outcome ? toneSpan(run.outcome) : '–'),
      el('td', { class: 'num' }, fmtInt(run.input_tokens)),
      el('td', { class: 'num' }, run.strict ?? '–'),
      el('td', { class: 'num' }, run.ceiling ?? '–'),
      el('td', { class: 'num' }, fractionText(run.citations_ok, run.citations_checked))
    )));
  }

  function loadBench() {
    setNotice($('#bench-status'), '');
    if (store.summary) {
      renderBench();
      return;
    }
    $('#bench-counts').textContent = 'Loading the record.';
    loadSummary()
      .then(() => {
        renderBench();
        maybeOpenRunFromUrl();
      })
      .catch((err) => {
        $('#bench-counts').textContent = '';
        setNotice($('#bench-status'), `Could not load the runs: ${err.message}.`, {
          retry: () => {
            setNotice($('#bench-status'), '');
            loadSummary(true).then(() => renderBench()).catch((e) => {
              setNotice($('#bench-status'), `Could not load the runs: ${e.message}.`);
            });
          },
        });
      });
  }

  function maybeOpenRunFromUrl() {
    const value = params().get('run');
    if (!value || drawer.node) return;
    const [scenario, arm] = value.split('/');
    const run = (store.summary?.runs || []).find((r) => r.scenario === scenario && r.arm === arm);
    if (run) openReceipt(run, { updateUrl: false });
  }

  /* --------------------------------------------------------------- drawer */

  const drawer = { node: null, opener: null, token: 0 };

  function openReceipt(run, { updateUrl = true } = {}) {
    const opener = drawer.node ? drawer.opener : document.activeElement;
    closeDrawer({ restoreFocus: false });
    drawer.opener = opener;
    const token = ++drawer.token;

    const subline = [run.arm, run.source, run.outcome].filter(Boolean).join(', ');
    const body = el('div', { class: 'drawer-body' },
      el('p', { class: 'status' }, `Reading the record for ${run.scenario}, arm ${run.arm}.`)
    );

    const panel = el('aside', {
      class: 'drawer-panel',
      role: 'dialog',
      'aria-modal': 'true',
      'aria-labelledby': 'drawer-title',
      tabindex: '-1',
    },
      el('header', { class: 'drawer-head' },
        el('div', {},
          el('h2', { id: 'drawer-title' }, `${run.scenario ?? 'Run'}`),
          el('p', { class: 'drawer-sub' }, subline || '–')
        ),
        el('button', { class: 'button button-quiet button-small', type: 'button', onclick: () => closeDrawer() }, 'Close')
      ),
      body
    );

    const scrim = el('div', { class: 'drawer-scrim' }, panel);
    scrim.addEventListener('mousedown', (event) => {
      if (event.target === scrim) closeDrawer();
    });

    $('#drawer-root').replaceChildren(scrim);
    document.body.classList.add('is-locked');
    drawer.node = panel;
    panel.focus();

    if (updateUrl) setParams({ run: `${run.scenario}/${run.arm}` });

    api(`/api/run/${enc(run.scenario)}/${enc(run.arm)}`)
      .then((data) => {
        if (token !== drawer.token) return;
        body.replaceChildren(receiptBody(data, run));
      })
      .catch((err) => {
        if (token !== drawer.token) return;
        body.replaceChildren(notice(`The receipt did not load: ${err.message}.`));
      });
  }

  function closeDrawer({ restoreFocus = true } = {}) {
    if (!drawer.node) return;
    drawer.token += 1;
    const opener = drawer.opener;
    drawer.node = null;
    drawer.opener = null;
    $('#drawer-root').replaceChildren();
    document.body.classList.remove('is-locked');
    if (restoreFocus) {
      setParams({ run: null });
      if (opener && opener.isConnected) opener.focus();
    }
  }

  function receiptSection(title, ...children) {
    return el('section', { class: 'receipt-section' }, el('h3', {}, title), ...children);
  }

  function fact(label, value) {
    return el('div', {}, el('dt', {}, label), el('dd', {}, value ?? '–'));
  }

  function checkRow(label, data) {
    if (!data) return null;
    const total = numOrNull(data.checked ?? data.total) ?? 0;
    const bad = numOrNull(data.bad) ?? 0;
    const ok = numOrNull(data.ok) ?? Math.max(0, total - bad);
    const result = total === 0 ? 'None checked' : bad ? `${fmtInt(bad)} not ok` : 'All ok';
    return el('tr', {},
      el('th', { scope: 'row' }, label),
      el('td', { class: 'num' }, fmtInt(ok)),
      el('td', { class: 'num' }, fmtInt(total)),
      el('td', { class: bad ? 'tone tone-bad' : '' }, result)
    );
  }

  function factItem(row, index) {
    const bits = [];
    const term = Number(row.term_ratio);
    if (row.term_ratio != null && Number.isFinite(term)) bits.push(`term ${(term * 100).toFixed(0)}%`);
    if (row.path_cited === false) bits.push('path not cited');
    if (row.grounded_quote === true) bits.push('quote grounded');
    else if (row.grounded_quote === false) bits.push('quote not grounded');

    const status = String(row.status ?? 'unknown');
    const tone = status.toLowerCase() === 'covered' ? 'good' : status.toLowerCase() === 'partial' ? 'partial' : 'bad';

    return el('article', { class: 'fact' },
      el('p', { class: 'fact-head' },
        el('span', { class: 'fact-id' }, `F${String(index + 1).padStart(2, '0')}`),
        el('span', { class: `tone tone-${tone}` }, status),
        row.path ? el('span', { class: 'fact-path' }, row.path) : null
      ),
      row.claim ? el('p', { class: 'fact-claim' }, row.claim) : null,
      bits.length ? el('p', { class: 'fact-meta' }, bits.join('; ')) : null
    );
  }

  function receiptBody(data, run) {
    const score = data.score || {};
    const providerTokens = data.usage?.input ?? data.session?.tokens?.input ?? run.input_tokens;
    const sessionId = data.session?.id ?? run.session_id;
    const out = document.createDocumentFragment();

    out.append(receiptSection('The record',
      el('dl', { class: 'facts' },
        fact('Provider input tokens', fmtInt(providerTokens)),
        fact('Session', sessionId),
        fact('Strict', score.strict ?? data.strict ?? run.strict),
        fact('Lexical', score.lexical ?? data.lexical ?? run.lexical),
        fact('Ceiling', ceilingText(data.ceiling ?? run.ceiling)),
        fact('Duration', fmtDuration(data.duration_s)),
        fact('Model', data.model),
        fact('Key fingerprint', data.key_sha256 ? `${String(data.key_sha256).slice(0, 12)}…` : null)
      )
    ));

    const checks = [checkRow('Citations', score.citations), checkRow('Quotes', score.quotes)].filter(Boolean);
    if (checks.length) {
      out.append(receiptSection('Checks',
        el('div', { class: 'table-scroll' },
          el('table', { class: 'data' },
            el('thead', {}, el('tr', {},
              el('th', { scope: 'col' }, 'Check'),
              el('th', { scope: 'col', class: 'num' }, 'Ok'),
              el('th', { scope: 'col', class: 'num' }, 'Checked'),
              el('th', { scope: 'col' }, 'Result')
            )),
            el('tbody', {}, checks)
          )
        )
      ));
    }

    const strictRows = Array.isArray(score.strict_rows) ? score.strict_rows : [];
    const lexicalRows = Array.isArray(score.lexical_rows) ? score.lexical_rows : [];
    if (strictRows.length || lexicalRows.length) {
      let mode = strictRows.length ? 'strict' : 'lexical';
      const list = el('div', {});
      const count = el('span', { class: 'receipt-note' });
      const paint = () => {
        const rows = mode === 'strict' ? strictRows : lexicalRows;
        count.textContent = `${rows.length} ${rows.length === 1 ? 'fact' : 'facts'}, ${mode} scoring`;
        list.replaceChildren(...rows.map((row, i) => factItem(row, i)));
      };

      let toggle = null;
      if (strictRows.length && lexicalRows.length) {
        const strictBtn = el('button', { type: 'button', 'aria-pressed': 'true' }, 'Strict');
        const lexBtn = el('button', { type: 'button', 'aria-pressed': 'false' }, 'Lexical');
        const choose = (next) => {
          mode = next;
          strictBtn.setAttribute('aria-pressed', String(next === 'strict'));
          lexBtn.setAttribute('aria-pressed', String(next === 'lexical'));
          paint();
        };
        strictBtn.addEventListener('click', () => choose('strict'));
        lexBtn.addEventListener('click', () => choose('lexical'));
        toggle = el('div', { class: 'segmented', role: 'group', 'aria-label': 'Scoring mode' }, strictBtn, lexBtn);
      }

      paint();
      out.append(receiptSection('Per fact',
        el('div', { class: 'receipt-tools' }, toggle, count),
        list
      ));
    }

    const answer = typeof data.answer_text === 'string' ? data.answer_text : '';
    out.append(receiptSection('Answer',
      el('div', { class: 'receipt-tools' }, el('span', { class: 'receipt-note' }, `${fmtInt(answer.length)} characters`)),
      el('pre', { class: 'answer', tabindex: '0' }, answer || 'No answer text in this record.')
    ));

    return out;
  }

  /* ------------------------------------------------------------------ try */

  const tryEls = {};
  let tryReady = false;
  const demo = { busy: false };

  function fillRepoSelect(select, repos, hintEl) {
    if (!select) return;
    select.replaceChildren(el('option', { value: '' }, repos.length ? 'Choose a repository' : 'No repositories available'));
    for (const repo of repos) {
      select.append(el('option', { value: repo.id },
        `${repo.id} (${fmtInt(repo.files)} files, ${fmtInt(repo.tokens)} tokens)`));
    }
    select.disabled = repos.length === 0;
    if (hintEl) hintEl.textContent = '';
  }

  function updateRepoHint(select, hintEl) {
    if (!hintEl) return;
    const repo = (store.repos || []).find((r) => r.id === select.value);
    hintEl.textContent = repo && repo.why ? repo.why : '';
  }

  function ensureRepos() {
    return loadRepos()
      .then((repos) => {
        fillRepoSelect($('#try-repo'), repos, $('#try-repo-hint'));
        fillRepoSelect($('#verify-repo'), repos, $('#verify-repo-hint'));
        updateTryButtons();
        updateVerifyButton();
      })
      .catch((err) => {
        for (const id of ['#try-repo', '#verify-repo']) {
          const select = $(id);
          if (select) {
            select.replaceChildren(el('option', { value: '' }, 'Repositories did not load'));
            select.disabled = true;
          }
        }
        setNotice($('#try-status'), `Could not load the demo repositories: ${err.message}.`, {
          retry: () => { setNotice($('#try-status'), ''); ensureRepos(); },
        });
      });
  }

  function updateTryButtons() {
    if (!tryEls.manifest) return;
    const hasRepo = Boolean(tryEls.repo && tryEls.repo.value);
    tryEls.manifest.disabled = !hasRepo || demo.busy;
    tryEls.dose.disabled = !hasRepo || demo.busy;
  }

  function initTry() {
    if (tryReady) return;
    tryReady = true;
    Object.assign(tryEls, {
      repo: $('#try-repo'),
      hint: $('#try-repo-hint'),
      budget: $('#try-budget'),
      task: $('#try-task'),
      taskError: $('#try-task-error'),
      manifest: $('#try-manifest'),
      dose: $('#try-dose'),
      output: $('#try-output'),
      copy: $('#try-copy'),
    });

    tryEls.repo.addEventListener('change', () => {
      updateRepoHint(tryEls.repo, tryEls.hint);
      updateTryButtons();
    });
    tryEls.task.addEventListener('input', () => { tryEls.taskError.hidden = true; });
    tryEls.manifest.addEventListener('click', () => runDemo('manifest'));
    tryEls.dose.addEventListener('click', () => runDemo('dose'));
    tryEls.copy.addEventListener('click', copyOutput);

    ensureRepos();
  }

  function setBusy(busy) {
    demo.busy = busy;
    updateTryButtons();
  }

  async function runDemo(kind) {
    const repo = tryEls.repo.value;
    if (!repo || demo.busy) return;

    const budgetRaw = tryEls.budget.value;
    const budget = budgetRaw === 'whole' ? 'whole' : Number(budgetRaw);
    let endpoint;
    let payload;
    let command;

    if (kind === 'manifest') {
      endpoint = '/api/demo/manifest';
      payload = { repo, budget };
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
      command = `resident dose --repo ${repo} --budget ${budget}`;
    }

    setNotice($('#try-status'), '');
    setBusy(true);
    tryEls.output.className = 'output-pre is-pending';
    tryEls.output.textContent = `$ ${command}\n\nRunning.`;
    tryEls.copy.disabled = true;

    try {
      const data = await api(endpoint, { method: 'POST', body: payload, timeout: 120000 });
      tryEls.output.className = 'output-pre';
      tryEls.output.textContent = data && typeof data.text === 'string' && data.text ? data.text : '(no output)';
      tryEls.copy.disabled = false;
    } catch (err) {
      tryEls.output.className = 'output-pre is-error';
      tryEls.output.textContent = `$ ${command}\n\nError: ${err.message}`;
      setNotice($('#try-status'), `${kind === 'manifest' ? 'Manifest' : 'Dose coverage'} failed: ${err.message}.`);
    } finally {
      setBusy(false);
    }
  }

  async function copyOutput() {
    const text = tryEls.output.textContent || '';
    const original = 'Copy';
    try {
      await navigator.clipboard.writeText(text);
      tryEls.copy.textContent = 'Copied';
    } catch {
      tryEls.copy.textContent = 'Copy failed';
    }
    setTimeout(() => { tryEls.copy.textContent = original; }, 1400);
  }

  /* --------------------------------------------------------------- verify */

  const verifyEls = {};
  let verifyReady = false;
  const verify = { busy: false };

  function updateVerifyButton() {
    if (!verifyEls.run) return;
    verifyEls.run.disabled = verify.busy || !verifyEls.repo.value;
  }

  function initVerify() {
    if (verifyReady) return;
    verifyReady = true;
    Object.assign(verifyEls, {
      repo: $('#verify-repo'),
      hint: $('#verify-repo-hint'),
      answer: $('#verify-answer'),
      answerError: $('#verify-answer-error'),
      run: $('#verify-run'),
      planted: $('#verify-planted'),
      plantedNote: $('#verify-planted-note'),
      result: $('#verify-result'),
      form: $('#verify-form'),
    });
    verifyEls.repo.addEventListener('change', () => {
      updateRepoHint(verifyEls.repo, verifyEls.hint);
      updateVerifyButton();
    });
    verifyEls.answer.addEventListener('input', () => { verifyEls.answerError.hidden = true; });
    verifyEls.planted.addEventListener('click', loadPlanted);
    verifyEls.form.addEventListener('submit', (event) => {
      event.preventDefault();
      runVerify();
    });
    ensureRepos();
  }

  /* Load the deliberately flawed answer and say what the verifier should catch.
     The answer is only loaded, never submitted: the judge still presses Verify. */
  async function loadPlanted() {
    if (verify.busy) return;
    const button = verifyEls.planted;
    const note = verifyEls.plantedNote;
    const label = button.textContent;
    button.disabled = true;
    button.textContent = 'Loading';
    note.hidden = true;
    note.textContent = '';
    setNotice($('#verify-status'), '');
    try {
      const data = await api('/api/demo/planted');
      const repo = typeof data.repo === 'string' ? data.repo : '';
      if (!store.repos) await ensureRepos();
      verifyEls.repo.value = repo;
      if (verifyEls.repo.value !== repo) throw new Error(`repository ${repo} is not in the demo list`);
      updateRepoHint(verifyEls.repo, verifyEls.hint);
      verifyEls.answer.value = typeof data.answer === 'string' ? data.answer : '';
      verifyEls.answerError.hidden = true;
      updateVerifyButton();

      const expect = data.expect && typeof data.expect === 'object' ? data.expect : {};
      const badCitations = Number(expect.citations_bad) || 0;
      const badQuotes = Number(expect.quotes_bad) || 0;
      note.textContent = `Planted answer: ${badCitations} bad ${badCitations === 1 ? 'citation' : 'citations'} and ${badQuotes} ${badQuotes === 1 ? 'quote' : 'quotes'} not in the cited file. Press Verify to catch them.`;
      note.hidden = false;
    } catch (err) {
      setNotice($('#verify-status'), `Could not load the planted example: ${err.message}.`);
    } finally {
      button.textContent = label;
      button.disabled = false;
    }
  }

  async function runVerify() {
    const repo = verifyEls.repo.value;
    const answer = verifyEls.answer.value;
    if (!answer.trim()) {
      verifyEls.answerError.hidden = false;
      verifyEls.answer.focus();
      return;
    }
    if (!repo) {
      setNotice($('#verify-status'), 'Choose a repository first.');
      return;
    }

    setNotice($('#verify-status'), '');
    verify.busy = true;
    updateVerifyButton();
    verifyEls.run.textContent = 'Verifying';
    verifyEls.result.setAttribute('aria-busy', 'true');
    verifyEls.result.replaceChildren(el('p', { class: 'status' }, 'Resolving citations and checking quotes.'));

    try {
      const data = await api('/api/demo/verify', { method: 'POST', body: { repo, answer }, timeout: 120000 });
      renderVerify(data || {});
    } catch (err) {
      verifyEls.result.replaceChildren();
      setNotice($('#verify-status'), `Verification failed: ${err.message}.`);
    } finally {
      verify.busy = false;
      verifyEls.run.textContent = 'Verify';
      verifyEls.result.setAttribute('aria-busy', 'false');
      updateVerifyButton();
    }
  }

  function normalizeCheck(obj) {
    if (!obj || typeof obj !== 'object') return null;
    const rows = Array.isArray(obj.rows) ? obj.rows : [];
    const total = numOrNull(obj.total ?? obj.checked) ?? rows.length;
    const bad = numOrNull(obj.bad) ?? rows.filter((row) => String(row.status ?? 'ok').toLowerCase() !== 'ok').length;
    const ok = numOrNull(obj.ok) ?? Math.max(0, total - bad);
    return { ...obj, rows, total, bad, ok };
  }

  function rangeText(row) {
    if (row.start == null) return '–';
    return row.end != null && row.end !== row.start ? `${row.start}–${row.end}` : String(row.start);
  }

  /* The verifier's text output lists flagged rows as "- [BAD] path:line -- detail"
     or "- [QUOTE] path:line -- quote". Used when the structured rows are empty. */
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

  function checkBlock(title, data, kind) {
    const block = el('section', { class: 'check-block' },
      el('div', { class: 'check-head' },
        el('h3', {}, title),
        el('span', { class: 'check-counts' },
          `${fmtInt(data.ok)} ok, `,
          el('span', { class: data.bad ? 'is-bad' : '' }, `${fmtInt(data.bad)} bad`),
          `, ${fmtInt(data.total)} checked`
        )
      )
    );

    if (!data.rows.length) {
      block.append(emptyBlock(
        data.total ? 'Summary counts only.' : `No ${kind}s checked.`,
        data.total
          ? 'Row detail is not in this response. The verifier output below lists the flagged lines.'
          : 'The verifier found nothing to check in this answer.'
      ));
      return block;
    }

    const rows = data.rows.map((row) => {
      const status = String(row.status ?? 'ok');
      if (kind === 'quote') {
        return el('tr', {},
          el('td', {}, toneSpan(status)),
          el('td', {}, `${row.path ?? '–'}${row.line != null ? `:${row.line}` : ''}`),
          el('td', { class: 'num' }, row.answer_line != null ? `line ${row.answer_line}` : '–'),
          el('td', { class: 'quote' }, row.quote || '–')
        );
      }
      return el('tr', {},
        el('td', {}, toneSpan(status)),
        el('td', {}, row.path ?? '–'),
        el('td', { class: 'num' }, rangeText(row)),
        el('td', { class: 'num' }, row.file_lines != null ? `${fmtInt(row.file_lines)} lines` : '–')
      );
    });

    const heads = kind === 'quote'
      ? [['Status'], ['Location'], ['Answer line', 'num'], ['Quote']]
      : [['Status'], ['Path'], ['Range', 'num'], ['File', 'num']];

    block.append(el('div', { class: 'table-scroll' },
      el('table', { class: 'data' },
        el('thead', {}, el('tr', {}, heads.map(([label, cls]) => el('th', { scope: 'col', class: cls || '' }, label)))),
        el('tbody', {}, rows)
      )
    ));
    if (data.flaggedOnly) {
      block.append(el('p', { class: 'note' }, 'The verifier output lists only the flagged rows. The counts cover everything checked.'));
    }
    return block;
  }

  function renderVerify(data) {
    const citations = normalizeCheck(data.citations);
    const quotes = normalizeCheck(data.quotes);

    if (citations && !citations.rows.length) {
      const rows = parseFlaggedRows(data.text, 'citation');
      if (rows.length) Object.assign(citations, { rows, flaggedOnly: true });
    }
    if (quotes && !quotes.rows.length) {
      const rows = parseFlaggedRows(data.text, 'quote');
      if (rows.length) Object.assign(quotes, { rows, flaggedOnly: true });
    }

    const parts = [];
    if (citations || quotes) {
      const citBad = citations ? citations.bad : 0;
      const quoteBad = quotes ? quotes.bad : 0;
      const summary = citBad || quoteBad
        ? `${fmtInt(citBad)} bad ${citBad === 1 ? 'citation' : 'citations'}, ${fmtInt(quoteBad)} ${quoteBad === 1 ? 'quote' : 'quotes'} not near the cited line.`
        : 'Every citation resolves, and every quote sits near the line it cites.';
      parts.push(el('p', { class: `notice ${citBad || quoteBad ? 'is-warn' : 'is-ok'}` }, summary));
    }
    if (citations) parts.push(checkBlock('Citations', citations, 'citation'));
    if (quotes) parts.push(checkBlock('Quotes', quotes, 'quote'));
    if (!citations && !quotes) parts.push(emptyBlock('Nothing to show.', 'The verifier returned no citation or quote data.'));

    if (typeof data.text === 'string' && data.text.trim()) {
      parts.push(el('details', {},
        el('summary', {}, 'Verifier output'),
        el('pre', { class: 'output-pre' }, data.text)
      ));
    }

    verifyEls.result.replaceChildren(...parts);
  }

  /* --------------------------------------------------------------- ledger */

  const ledger = { built: false };

  function loadLedger() {
    if (!ledger.built) {
      ledger.built = true;
      $('#ledger-search').addEventListener('input', renderLedger);
    }
    setNotice($('#ledger-status'), '');
    loadClaims()
      .then(renderLedger)
      .catch((err) => {
        $('#ledger-rows').replaceChildren();
        $('#ledger-count').textContent = '';
        setNotice($('#ledger-status'), `Could not load the claims: ${err.message}.`, { retry: () => { setNotice($('#ledger-status'), ''); loadLedger(); } });
      });
  }

  function renderLedger() {
    const claims = Array.isArray(store.claims) ? store.claims : [];
    const q = $('#ledger-search').value.trim().toLowerCase();
    const shown = claims.filter((row) => !q || [row.claim, row.artifact, row.status]
      .some((value) => String(value ?? '').toLowerCase().includes(q)));
    $('#ledger-count').textContent = shown.length === claims.length
      ? `${fmtInt(claims.length)} claims`
      : `${fmtInt(shown.length)} of ${fmtInt(claims.length)} claims`;

    const body = $('#ledger-rows');
    if (!shown.length) {
      body.replaceChildren(el('tr', {}, el('td', { colspan: 3 },
        emptyBlock(claims.length ? 'No claims match.' : 'No claims in the record.', claims.length ? 'Try a shorter search.' : 'The ledger reads docs/CLAIMS.md.')
      )));
      return;
    }
    body.replaceChildren(...shown.map((row) => el('tr', {},
      el('td', {}, row.claim ?? '–'),
      el('td', {}, el('code', {}, row.artifact ?? '–')),
      el('td', {}, row.status ? toneSpan(row.status) : '–')
    )));
  }

  /* ------------------------------------------------------------ console tabs */

  let activeTab = null;

  function selectTab(name, { updateUrl = true } = {}) {
    if (!TABS.includes(name)) name = 'benchmark';
    activeTab = name;

    for (const link of $$('.tabs a')) {
      const on = link.dataset.tab === name;
      if (on) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    for (const pane of $$('.pane')) pane.hidden = pane.dataset.pane !== name;

    if (updateUrl) setParams({ tab: name, run: null });
    document.title = `${TAB_TITLES[name]}, Resident`;

    if (name === 'benchmark') {
      buildBenchControls();
      loadBench();
    } else if (name === 'try') {
      initTry();
    } else if (name === 'verify') {
      initVerify();
    } else if (name === 'ledger') {
      loadLedger();
    }
  }

  /* -------------------------------------------------------------- pages */

  function initCover() {
    $('#page-cover').hidden = false;
    $('#page-console').hidden = true;
    checkHealth('#cover-health');
    loadCover();
  }

  function initConsole() {
    $('#page-cover').hidden = true;
    $('#page-console').hidden = false;
    checkHealth('#console-health');

    for (const link of $$('.tabs a')) {
      link.addEventListener('click', (event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey) return;
        event.preventDefault();
        selectTab(link.dataset.tab);
      });
    }

    window.addEventListener('popstate', () => selectTab(currentTab(), { updateUrl: false }));
    selectTab(currentTab(), { updateUrl: false });
  }

  /* Escape closes the receipt; Tab stays inside it while it is open. */
  document.addEventListener('keydown', (event) => {
    if (!drawer.node) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      closeDrawer();
      return;
    }
    if (event.key !== 'Tab') return;
    const items = $$('button, a[href], input, select, textarea, [tabindex="0"]', drawer.node)
      .filter((node) => !node.disabled);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && (document.activeElement === first || document.activeElement === drawer.node)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  const path = location.pathname.replace(/\/+$/, '') || '/';
  if (path === '/console') initConsole();
  else initCover();
})();
