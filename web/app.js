// Truss Studio: the user interface. All calculations are done by the
// project's Python files (structure.py, output.py) running in Pyodide.
{
const $ = id => document.getElementById(id);
const num = (v, d = 1) => (Math.abs(v) < 1e-12 ? 0 : v).toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});

const EXAMPLES = [
  ['Example', 'truss.txt'], ['Warren bridge', 'warren.txt'], ['Baltimore', 'baltimore.txt'],
  ['Howe roof', 'howe_roof.txt'], ['Cantilever', 'cantilever.txt'],
];
// The last tab holds the visitor's own structure, saved in their browser
const CUSTOM_KEY = 'truss-studio-custom';
const CUSTOM_TEMPLATE = `# Your structure. It solves as you type
# and is saved in this browser.
#
# nodes: id: (x, y) (supports)
#   supports: xy = pin, x or y = roller,
#   () = free
# loads: node -> (Fx, Fy)
# bars:  id: (start -> end) area E
# Keep units consistent. The examples
# use cm, N and N/cm2.

nodes
1: (0.0, 0.0) (xy)
2: (300.0, 0.0) (y)
3: (150.0, 200.0) ()

loads
3 -> (0.0, -1000.0)

bars
1: (1 -> 2) 10 20000000
2: (1 -> 3) 10 20000000
3: (2 -> 3) 10 20000000
`;
const CUSTOM = EXAMPLES.length;
const readCustom = () => { try { return localStorage.getItem(CUSTOM_KEY) || CUSTOM_TEMPLATE; } catch { return CUSTOM_TEMPLATE; } };
const saveCustom = text => { try { localStorage.setItem(CUSTOM_KEY, text); } catch {} };

const PY_FILES = [['../geometry.py', 'geometry.py'], ['../structure.py', 'structure.py'], ['../output.py', 'output.py'], ['bridge.py', 'bridge.py']];

const S = {py: null, example: 0, examples: [], model: null, sel: null, mul: 1, anim: 1, view: null, drag: null};
const svg = $('svg'), src = $('src');

// ---------- Python
async function startPython() {
  const py = await loadPyodide();
  const files = await Promise.all(PY_FILES.map(([url]) => fetch(url).then(r => r.text())));
  PY_FILES.forEach(([, name], i) => py.FS.writeFile(name, files[i]));
  py.runPython('import sys, os; sys.path.insert(0, os.getcwd()); import bridge');
  const bridge = py.globals.get('bridge');
  return {
    solve: text => JSON.parse(bridge.solve(text)),
    export: text => JSON.parse(bridge.export(text)),
  };
}

// ---------- solving: text -> model with node/bar objects linked together
function run() {
  if (!S.py) return;
  const t0 = performance.now(), out = S.py.solve(src.value), ms = performance.now() - t0;
  const status = $('status');
  if (out.error) {
    status.className = 'status bad';
    status.textContent = (out.line ? `Line ${out.line}: ` : '') + out.error;
    $('dl-txt').disabled = $('dl-svg').disabled = true;
    return;
  }
  const nodes = new Map(out.nodes.map(n => [n.id, n]));
  out.bars.forEach(b => { b.a = nodes.get(b.a); b.b = nodes.get(b.b); });
  S.model = out;
  if (!out.bars.some(b => b.id === S.sel)) {
    S.sel = out.bars.reduce((p, b) => (!p || Math.abs(b.stress) > Math.abs(p.stress) ? b : p), null)?.id;
  }
  status.className = 'status';
  status.textContent = `Solved ${out.nodes.length} nodes and ${out.bars.length} bars in ${num(ms, 1)} ms`;
  $('dl-txt').disabled = $('dl-svg').disabled = false;
  draw(); tables(); kpis();
}

// ---------- drawing
function fit(W, H, nodes) {
  // Model -> screen: scale k and origin (ox, oy); screen y points down
  const xs = nodes.map(n => n.x), ys = nodes.map(n => n.y);
  const pad = W < 520 ? 48 : 90, top = W < 600 ? 0 : 30, bottom = W >= 760 ? 230 : 0;
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const k = Math.min((W - 2 * pad) / Math.max(x1 - x0, 1), (H - top - bottom - 160) / Math.max(y1 - y0, 1));
  return {k, ox: (W - (x1 - x0) * k) / 2 - x0 * k, oy: top + (H - top - bottom + (y1 - y0) * k) / 2 + y0 * k, size: Math.max(x1 - x0, y1 - y0)};
}

function draw() {
  const m = S.model; if (!m) return;
  const W = svg.clientWidth, H = svg.clientHeight;
  if (!S.drag) S.view = fit(W, H, m.nodes);
  const {k, ox, oy, size} = S.view;
  // Displacements are tiny, so exaggerate them to about 6% of the structure's size
  const umax = Math.max(...m.nodes.map(n => Math.hypot(n.ux, n.uy)), 1e-12);
  const auto = size * 0.06 / umax, f = auto * S.mul * S.anim;
  $('defv').textContent = '×' + num(auto * S.mul, 0);
  const P = (n, d = f) => [ox + (n.x + d * n.ux) * k, oy - (n.y + d * n.uy) * k];
  const smax = Math.max(...m.bars.map(b => Math.abs(b.stress)), 1e-12);
  const amax = Math.max(...m.bars.map(b => b.A), 1e-12);
  $('lmin').textContent = num(-smax, 0); $('lmax').textContent = num(smax, 0);
  const line = (a, c, attrs) => `<line x1="${a[0]}" y1="${a[1]}" x2="${c[0]}" y2="${c[1]}" ${attrs}/>`;
  let g = '';

  const step = [10, 20, 50, 100, 200, 500, 1000, 2000].find(s => s * k >= 36) || 5000;
  for (let x = Math.ceil(-ox / k / step) * step; ox + x * k < W; x += step) g += line([ox + x * k, 0], [ox + x * k, H], 'stroke="var(--grid)"');
  for (let y = Math.floor(oy / k / step) * step; oy - y * k < H; y -= step) g += line([0, oy - y * k], [W, oy - y * k], 'stroke="var(--grid)"');

  if ($('orig').checked) for (const b of m.bars) g += line(P(b.a, 0), P(b.b, 0), 'stroke="var(--mute)" stroke-width="1" stroke-dasharray="4 4"');
  const sel = m.bars.find(b => b.id === S.sel);
  if (sel) g += line(P(sel.a), P(sel.b), 'stroke="var(--sel)" stroke-width="16" stroke-linecap="round"');
  for (const b of m.bars) {
    const w = 1.6 + 4.4 * Math.sqrt(b.A / amax), o = 0.3 + 0.7 * Math.abs(b.stress) / smax;
    g += line(P(b.a), P(b.b), `stroke="var(${b.stress >= 0 ? '--ten' : '--com'})" stroke-opacity="${o}" stroke-width="${w}" stroke-linecap="round"`);
    g += line(P(b.a), P(b.b), `class="hit" data-bar="${b.id}" stroke="transparent" stroke-width="16"`);
  }
  for (const n of m.nodes) if (n.cx || n.cy) g += support(n, P(n));
  // Busy structures get shorter, unlabelled load arrows and no node numbers
  const loaded = m.nodes.filter(n => n.fx || n.fy), busy = loaded.length > 12;
  for (const n of loaded) g += arrow(P(n), n.fx, n.fy, busy ? '' : num(Math.hypot(n.fx, n.fy), 0) + ' N', busy ? 32 : 56);

  const labels = $('ids').checked, ids = labels && m.nodes.length <= 25;
  for (const n of m.nodes) {
    const [x, y] = P(n);
    g += `<circle class="node" data-node="${n.id}" cx="${x}" cy="${y}" r="${S.drag?.id === n.id ? 7 : 5}" fill="var(--bg)" stroke="var(--ink)" stroke-width="2"/>`;
    if (ids) g += `<text x="${x + 8}" y="${y - 8}" pointer-events="none">${n.id}</text>`;
    if (!labels) continue;
    if (n.cx || n.cy) {
      const r = [n.cx && 'Rx ' + num(n.rx, 0), n.cy && 'Ry ' + num(n.ry, 0)].filter(Boolean).join('  ');
      g += `<text x="${Math.min(Math.max(x, 64), W - 64)}" y="${y + 52}" text-anchor="middle" fill="var(--mute)" pointer-events="none">${r}</text>`;
    }
  }
  if (sel) {
    const [a, c] = [P(sel.a), P(sel.b)];
    g += `<text x="${(a[0] + c[0]) / 2}" y="${(a[1] + c[1]) / 2 - 12}" text-anchor="middle" font-weight="600">σ ${num(sel.stress, 1)}</text>`;
  }
  svg.innerHTML = g;
  inspect(sel);
}

function support(n, [x, y]) {
  // Pinned (x and y fixed): triangle on hatched ground. Roller (one direction): triangle on wheels.
  const rot = n.cx && !n.cy ? 90 : 0, roller = !(n.cx && n.cy), base = roller ? 30 : 18;
  let s = `<g transform="translate(${x} ${y}) rotate(${rot})" stroke="var(--ink)" stroke-width="1.5" fill="none"><path d="M0 0 L-11 18 L11 18 Z" fill="var(--bg)"/>`;
  if (roller) s += '<circle cx="-6" cy="23.5" r="4.5"/><circle cx="6" cy="23.5" r="4.5"/>';
  s += `<line x1="-18" y1="${base}" x2="18" y2="${base}"/>`;
  for (let i = -16; i <= 16; i += 6) s += `<line x1="${i}" y1="${base}" x2="${i - 6}" y2="${base + 7}" stroke-width="1"/>`;
  return s + '</g>';
}

function arrow([x, y], fx, fy, label, len) {
  const L = Math.hypot(fx, fy), ux = fx / L, uy = -fy / L, gap = 7;
  const tx = x - ux * (len + gap), ty = y - uy * (len + gap), hx = x - ux * gap, hy = y - uy * gap;
  const px = -uy * 5, py = ux * 5, bx = hx - ux * 11, by = hy - uy * 11;
  return `<line x1="${tx}" y1="${ty}" x2="${bx}" y2="${by}" stroke="var(--ink)" stroke-width="2"/>` +
    `<path d="M${hx} ${hy} L${bx + px} ${by + py} L${bx - px} ${by - py} Z" fill="var(--ink)"/>` +
    `<text x="${tx - ux * 6}" y="${ty - uy * 6 + (uy < 0 ? -2 : 12)}" text-anchor="middle">${label}</text>`;
}

function inspect(b) {
  const el = $('inspect');
  el.hidden = !b;
  if (!b) return;
  const rows = [
    ['State', b.stress >= 0 ? 'Tension' : 'Compression'], ['Length', num(b.length, 1) + ' cm'],
    ['Elongation', num(b.elongation, 4) + ' cm'], ['Strain', b.strain.toExponential(3)],
    ['Stress', num(b.stress, 2) + ' N/cm²'], ['Axial force', num(b.force, 0) + ' N'],
    ['Area, E', `${num(b.A, 1)} cm², ${b.E.toExponential(1)}`],
  ];
  el.innerHTML = `<b>Bar ${b.id}, node ${b.a.id} to ${b.b.id}</b><dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
}

// ---------- tables and key figures
function tables() {
  const m = S.model, smax = Math.max(...m.bars.map(b => Math.abs(b.stress)), 1e-12);
  $('tbars').innerHTML = m.bars.map(b => {
    const w = Math.abs(b.stress) / smax * 50, pos = b.stress >= 0 ? 'left:50%' : 'right:50%';
    const bar = `<span class="sbar"><i style="${pos};width:${w}%;background:var(${b.stress >= 0 ? '--ten' : '--com'})"></i></span>`;
    return `<tr data-bar="${b.id}" class="${b.id === S.sel ? 'on' : ''}"><td>${b.id}</td><td>${b.a.id}–${b.b.id}</td>` +
      `<td class="hide-s">${num(b.length, 1)}</td><td class="hide-s">${num(b.elongation, 4)}</td><td>${num(b.stress, 1)}${bar}</td><td>${num(b.force, 0)}</td></tr>`;
  }).join('');
  $('tnodes').innerHTML = m.nodes.map(n => `<tr><td>${n.id}</td><td>${num(n.ux, 4)}</td><td>${num(n.uy, 4)}</td>` +
    `<td>${n.cx ? num(n.rx, 1) : '–'}</td><td>${n.cy ? num(n.ry, 1) : '–'}</td></tr>`).join('');
}

function kpis() {
  const m = S.model;
  const t = m.bars.reduce((p, b) => b.stress > p.stress ? b : p, {stress: 0});
  const c = m.bars.reduce((p, b) => b.stress < p.stress ? b : p, {stress: 0});
  const d = m.nodes.reduce((p, n) => Math.hypot(n.ux, n.uy) > Math.hypot(p.ux, p.uy) ? n : p);
  // Loads plus reactions should add up to zero
  const gap = Math.hypot(m.nodes.reduce((s, n) => s + n.fx + n.rx, 0), m.nodes.reduce((s, n) => s + n.fy + n.ry, 0));
  const items = [
    ['Peak tension', num(t.stress, 0), 'N/cm²', t.id ? `bar ${t.id}` : 'none'],
    ['Peak compression', num(c.stress, 0), 'N/cm²', c.id ? `bar ${c.id}` : 'none'],
    ['Largest displacement', num(Math.hypot(d.ux, d.uy), 3), 'cm', `node ${d.id}`],
    ['Equilibrium gap', gap < 1e-6 ? '0' : num(gap, 2), 'N', 'reactions use deformed geometry'],
  ];
  $('kpis').innerHTML = items.map(([l, v, u, w]) => `<div class="kpi"><span>${l}</span><strong>${v}<small>${u}</small></strong><span>${w}</span></div>`).join('');
}

// ---------- dragging a node rewrites its line in the input file
function nodeLine(lines, id) {
  let section = null;
  for (let i = 0; i < lines.length; i++) {
    const h = /^(nodes|loads|bars)/.exec(lines[i]);
    if (h) section = h[1];
    else if (section === 'nodes' && new RegExp(`^${id}\\s*:`).test(lines[i])) return i;
  }
  return -1;
}

function moveNode(n, clientX, clientY) {
  const r = svg.getBoundingClientRect(), {k, ox, oy} = S.view;
  const x = Math.round((clientX - r.left - ox) / k / 10) * 10, y = Math.round((oy - (clientY - r.top)) / k / 10) * 10;
  const lines = src.value.split('\n'), i = nodeLine(lines, n.id);
  if (i < 0) return;
  lines[i] = `${n.id}: (${x.toFixed(1)}, ${y.toFixed(1)}) (${n.cx ? 'x' : ''}${n.cy ? 'y' : ''})`;
  src.value = lines.join('\n');
  if (S.example === CUSTOM) saveCustom(src.value);
  run();
}

let pending = null;
svg.addEventListener('pointerdown', e => {
  const t = e.target;
  if (t.dataset.bar) return select(+t.dataset.bar);
  if (!t.dataset.node || !S.model) return;
  S.drag = S.model.nodes.find(n => n.id === +t.dataset.node);
  svg.setPointerCapture(e.pointerId);
});
// Re-solve at most once per frame while dragging
const flushMove = () => { if (pending) { moveNode(pending.n, pending.x, pending.y); pending = null; } };
svg.addEventListener('pointermove', e => {
  if (!S.drag) return;
  if (!pending) requestAnimationFrame(flushMove);
  pending = {n: S.drag, x: e.clientX, y: e.clientY};
});
const endDrag = () => { flushMove(); if (S.drag) { S.drag = null; draw(); } };
svg.addEventListener('pointerup', endDrag);
svg.addEventListener('pointercancel', endDrag);

// ---------- other controls
function select(id) { S.sel = id; draw(); tables(); }
$('tbars').addEventListener('click', e => { const r = e.target.closest('tr'); if (r) select(+r.dataset.bar); });
$('def').addEventListener('input', e => { S.mul = +e.target.value; draw(); });
$('orig').addEventListener('change', draw);
$('ids').addEventListener('change', draw);
let timer;
src.addEventListener('input', () => {
  if (S.example === CUSTOM) saveCustom(src.value);
  clearTimeout(timer); timer = setTimeout(run, 150);
});
// On the custom tab, clearing needs a second click so work isn't lost by accident
let armed = null;
$('reset').addEventListener('click', () => {
  if (S.example === CUSTOM && !armed) {
    $('reset').textContent = 'Click again to clear';
    armed = setTimeout(() => { armed = null; $('reset').textContent = 'Start over'; }, 3000);
    return;
  }
  clearTimeout(armed); armed = null;
  if (S.example === CUSTOM) saveCustom(CUSTOM_TEMPLATE);
  load(S.example);
});

function download(name, content, type) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([content], {type}));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
$('dl-txt').addEventListener('click', () => download('result.txt', S.py.export(src.value).txt, 'text/plain'));
$('dl-svg').addEventListener('click', () => download('result.svg', S.py.export(src.value).svg, 'image/svg+xml'));

function load(i) {
  S.example = i; S.sel = null;
  src.value = i === CUSTOM ? readCustom() : S.examples[i];
  $('reset').textContent = i === CUSTOM ? 'Start over' : 'Reset example';
  $('presets').querySelectorAll('button').forEach((b, j) => b.setAttribute('aria-pressed', j === i));
  run();
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  // Ease the deformation in from zero so the structure visibly "takes" the load
  const t0 = performance.now();
  const tick = t => { const p = Math.min(1, (t - t0) / 700); S.anim = 1 - (1 - p) ** 3; draw(); if (p < 1) requestAnimationFrame(tick); };
  S.anim = 0; requestAnimationFrame(tick);
}

$('presets').innerHTML = [...EXAMPLES, ['Your structure']].map(([name]) => `<button type="button" aria-pressed="false">${name}</button>`).join('');
$('presets').querySelectorAll('button').forEach((b, i) => b.addEventListener('click', () => load(i)));
const resizeObserver = new ResizeObserver(() => draw());
resizeObserver.observe(svg);

(async () => {
  try {
    const [py, texts] = await Promise.all([
      startPython(),
      Promise.all(EXAMPLES.map(([, file]) => fetch('../examples/' + file).then(r => r.text()))),
    ]);
    S.py = py; S.examples = texts;
    $('loading').hidden = true;
    load(0);
  } catch (e) {
    $('loading').innerHTML = `<p>Couldn't start Python: ${e.message}.<br><small>Serve the project over HTTP, e.g. <code>python3 -m http.server</code>, and open /web/.</small></p>`;
  }
})();
}
