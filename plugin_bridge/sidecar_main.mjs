import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync, spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT_DIR = path.resolve(__dirname, '..');
const HTML_PATH = path.join(__dirname, 'index.html');
const LOGO_PATH = path.join(ROOT_DIR, 'assets', 'logo.png');
const PET_MAIN = path.join(ROOT_DIR, 'pet_app', 'main.py');

const DATA_DIR = process.env.STARLIGHT_PET_DATA_DIR || path.join(os.homedir(), '.starlight-pet');
const CONFIG_PATH = path.join(DATA_DIR, 'config.json');
const LEDGER_PATH = path.join(DATA_DIR, 'ledger.json');
const LIVE_HOOK_PATH = path.join(DATA_DIR, 'live_hook_state.json');
const PET_STATE_PATH = path.join(DATA_DIR, 'pet_state.json');
const TODOS_PATH = path.join(DATA_DIR, 'todos.json');
const PID_PATH = path.join(DATA_DIR, 'pet.pid');

const HOST = '127.0.0.1';
const PORT = Number(process.env.PORT || process.env.STARLIGHT_PET_PORT || 17860);

const RUN_REG_KEY = 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run';
const RUN_REG_NAME = 'StarlightPet';
const LAUNCH_VBS = path.join(ROOT_DIR, 'launch_silent.vbs');

function isAutostartEnabled() {
  if (process.platform !== 'win32') return false;
  try {
    execFileSync('reg', ['query', RUN_REG_KEY, '/v', RUN_REG_NAME], { stdio: 'ignore', windowsHide: true });
    return true;
  } catch { return false; }
}

function setAutostartEnabled(enabled) {
  if (process.platform !== 'win32') return false;
  try {
    if (enabled) {
      execFileSync('reg', ['add', RUN_REG_KEY, '/v', RUN_REG_NAME, '/t', 'REG_SZ', '/d', `wscript.exe "${LAUNCH_VBS}"`, '/f'], { stdio: 'ignore', windowsHide: true });
    } else {
      execFileSync('reg', ['delete', RUN_REG_KEY, '/v', RUN_REG_NAME, '/f'], { stdio: 'ignore', windowsHide: true });
    }
    return isAutostartEnabled();
  } catch { return false; }
}

const DEFAULT_CFG = {
  pet_name: '星月猫娘',
  anchor_mode: 'composer_top_right',
  offset_right: 75,
  offset_bottom: 114,
  scale: 0.95,
  follow_antigravity_only: true,
  always_on_top_global: false,
  sound_enabled: true,
  sound_volume: 0.28,
  auto_bubble: false,
  dnd_mode: false,
  manual_stopped: false,
  daily_token_budget: 30000000,
  context_limit: 524288,
  bubble_page: 0,
  star_aura: true,
  bubble_side: 'auto',
  break_reminder: true,
  quote_topic: 'all',
  bubble_alpha: 0.94,
  notify_on_complete: true,
  auto_launch_with_antigravity: true,
  auto_exit_with_antigravity: true,
  prefer_seated: true,
  idle_stand_after_sec: 300,
  pinned_pose: '',
};

const LEVEL_TABLE = [
  [1, 0, '初遇星光'],
  [2, 30, '夜航学伴'],
  [3, 100, '星月知己'],
  [4, 250, '首席护肝官'],
  [5, 500, '永恒双子星'],
];

const VALID_FOODS = new Set(['macaron', 'coffee', 'dango', 'star_candy']);

function computeLevel(exp) {
  const val = Math.max(0, Number(exp || 0));
  let cur = LEVEL_TABLE[0];
  let nextMin = null;
  for (let i = 0; i < LEVEL_TABLE.length; i++) {
    if (val >= LEVEL_TABLE[i][1]) {
      cur = LEVEL_TABLE[i];
      nextMin = i + 1 < LEVEL_TABLE.length ? LEVEL_TABLE[i + 1][1] : null;
    }
  }
  if (nextMin === null) {
    return { level: cur[0], title: cur[2], progress: 1 };
  }
  const span = Math.max(1, nextMin - cur[1]);
  return { level: cur[0], title: cur[2], progress: Math.min(1, (val - cur[1]) / span) };
}

function readJson(p, fallback) {
  try {
    if (fs.existsSync(p)) return JSON.parse(fs.readFileSync(p, 'utf8'));
  } catch {}
  return fallback;
}

function writeJsonAtomic(p, obj) {
  fs.mkdirSync(path.dirname(p), { recursive: true });
  const tmp = `${p}.${process.pid}.${Date.now()}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(obj, null, 2) + '\n', 'utf8');
  fs.renameSync(tmp, p);
}

function isPidAlive(pid) {
  if (!Number.isInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (err) {
    return err && err.code === 'EPERM';
  }
}

function getPetRunning() {
  try {
    if (fs.existsSync(PID_PATH)) {
      const pid = parseInt(fs.readFileSync(PID_PATH, 'utf8').trim(), 10);
      return { running: isPidAlive(pid), pid };
    }
  } catch {}
  return { running: false, pid: 0 };
}

function resolvePythonw() {
  const candidates = [
    path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Python', 'Python313', 'pythonw.exe'),
    path.join(os.homedir(), 'anaconda3', 'pythonw.exe'),
    path.join(os.homedir(), 'miniconda3', 'pythonw.exe'),
    'pythonw.exe',
  ];
  for (const c of candidates) {
    if (c === 'pythonw.exe') return c;
    try { if (fs.statSync(c).isFile()) return c; } catch {}
  }
  return 'pythonw.exe';
}

function parseTodoText(raw) {
  const s = String(raw || '').trim();
  const m = s.match(/^\s*(\d+(?:\.\d+)?)\s*(s|sec|秒钟|秒|m|min|分钟|分|h|hr|小时|时)\s+(.+?)\s*$/i);
  if (m) {
    const val = parseFloat(m[1]);
    const u = m[2].toLowerCase();
    const sec = (u === 's' || u === 'sec' || u.startsWith('秒')) ? val
      : (u === 'h' || u === 'hr' || u.includes('时')) ? val * 3600 : val * 60;
    return { text: m[3].trim(), due_ts: Date.now() / 1000 + Math.max(5, Math.min(sec, 86400)) };
  }
  return { text: s, due_ts: null };
}

function buildStatus() {
  const cfg = { ...DEFAULT_CFG, ...readJson(CONFIG_PATH, {}) };
  const ledger = readJson(LEDGER_PATH, { days: {} });
  const hook = readJson(LIVE_HOOK_PATH, {});
  const rawPet = readJson(PET_STATE_PATH, { exp: 0, pats: 0, feeds: 0, turns_accompanied: 0, todos_completed: 0 });
  const todos = readJson(TODOS_PATH, []);
  const proc = getPetRunning();

  const days = ledger.days || {};
  const now = new Date();
  const fmtDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const todayKey = fmtDate(now);
  const today = days[todayKey] || { in: 0, cache: 0, out: 0, turns: 0, cost_usd: 0, saved_usd: 0 };
  const history = [];
  for (let i = 6; i >= 0; i--) {
    const d = new Date(now.getTime() - i * 86400000);
    const k = fmtDate(d);
    const b = days[k] || {};
    history.push({
      date: k,
      label: k.slice(5),
      total: (b.in || 0) + (b.cache || 0) + (b.out || 0),
      turns: b.turns || 0,
      cost_usd: Number(b.cost_usd || 0),
    });
  }
  return {
    cfg,
    proc,
    hook,
    autostart: isAutostartEnabled(),
    petState: { ...rawPet, ...computeLevel(rawPet.exp || 0) },
    todos: Array.isArray(todos) ? todos : [],
    today: {
      date: todayKey,
      in: today.in || 0,
      cache: today.cache || 0,
      out: today.out || 0,
      total: (today.in || 0) + (today.cache || 0) + (today.out || 0),
      turns: today.turns || 0,
      cost_usd: Number(today.cost_usd || 0),
      saved_usd: Number(today.saved_usd || 0),
    },
    history,
  };
}

function readBody(req) {
  return new Promise((resolve) => {
    let data = '';
    req.on('data', (c) => { data += c; });
    req.on('end', () => {
      try { resolve(JSON.parse(data || '{}')); } catch { resolve({}); }
    });
    req.on('error', () => resolve({}));
  });
}

function launchPet() {
  const cfg = { ...DEFAULT_CFG, ...readJson(CONFIG_PATH, {}) };
  cfg.manual_stopped = false;
  writeJsonAtomic(CONFIG_PATH, cfg);
  const cur = getPetRunning();
  if (cur.running) return { ok: true, alreadyRunning: true, pid: cur.pid };
  const pyw = resolvePythonw();
  const child = spawn(pyw, [PET_MAIN], {
    detached: true,
    stdio: 'ignore',
    windowsHide: true,
    cwd: path.dirname(path.dirname(PET_MAIN)),
  });
  child.unref();
  return { ok: true, started: true, pid: child.pid || 0 };
}

function sendJson(res, code, obj) {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(obj));
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url || '/', `http://${HOST}:${PORT}`);

  if (req.method === 'GET' && (url.pathname === '/' || url.pathname === '/index.html')) {
    try {
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' });
      res.end(fs.readFileSync(HTML_PATH, 'utf8'));
    } catch { res.writeHead(500); res.end('index.html missing'); }
    return;
  }

  if (req.method === 'GET' && url.pathname === '/logo.png') {
    try {
      res.writeHead(200, { 'Content-Type': 'image/png', 'Cache-Control': 'max-age=3600' });
      res.end(fs.readFileSync(LOGO_PATH));
    } catch { res.writeHead(404); res.end(); }
    return;
  }

  if (req.method === 'GET' && url.pathname === '/api/status') {
    sendJson(res, 200, buildStatus());
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/config') {
    const patch = await readBody(req);
    const cur = { ...DEFAULT_CFG, ...readJson(CONFIG_PATH, {}) };
    const allowed = [
      'anchor_mode', 'offset_right', 'offset_bottom', 'scale',
      'follow_antigravity_only', 'always_on_top_global', 'sound_enabled',
      'sound_volume', 'auto_bubble', 'dnd_mode', 'daily_token_budget',
      'bubble_page', 'star_aura', 'bubble_side', 'break_reminder', 'quote_topic',
      'bubble_alpha', 'notify_on_complete', 'auto_launch_with_antigravity', 'auto_exit_with_antigravity',
      'prefer_seated', 'idle_stand_after_sec', 'pinned_pose',
    ];
    for (const k of allowed) {
      if (k in patch) cur[k] = patch[k];
    }
    writeJsonAtomic(CONFIG_PATH, cur);
    sendJson(res, 200, { ok: true, cfg: cur });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/feed') {
    const body = await readBody(req);
    const foodId = VALID_FOODS.has(body.food_id) ? body.food_id : 'macaron';
    const cur = readJson(PET_STATE_PATH, { exp: 0, pats: 0, feeds: 0, turns_accompanied: 0, todos_completed: 0 });
    cur.pending_feed = foodId;
    writeJsonAtomic(PET_STATE_PATH, cur);
    sendJson(res, 200, { ok: true, food_id: foodId });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/todos') {
    const body = await readBody(req);
    let todos = readJson(TODOS_PATH, []);
    if (!Array.isArray(todos)) todos = [];
    if (body.action === 'add' && body.text) {
      const parsed = parseTodoText(body.text);
      if (parsed.text) {
        todos.unshift({
          id: crypto.randomBytes(5).toString('hex'),
          text: parsed.text.slice(0, 120),
          done: false,
          created_ts: Date.now() / 1000,
          due_ts: parsed.due_ts,
          alerted: false,
        });
      }
    } else if (body.action === 'toggle' && body.id) {
      todos = todos.map((it) => it.id === body.id ? { ...it, done: !it.done } : it);
    } else if (body.action === 'delete' && body.id) {
      todos = todos.filter((it) => it.id !== body.id);
    } else if (body.action === 'clear_done') {
      todos = todos.filter((it) => !it.done);
    }
    writeJsonAtomic(TODOS_PATH, todos);
    sendJson(res, 200, { ok: true, todos });
    return;
  }

  if (req.method === 'GET' && url.pathname === '/api/autostart') {
    sendJson(res, 200, { enabled: isAutostartEnabled() });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/autostart') {
    const body = await readBody(req);
    const enabled = setAutostartEnabled(Boolean(body.enabled));
    sendJson(res, 200, { ok: true, enabled });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/launch') {
    sendJson(res, 200, launchPet());
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/reset-pos') {
    const cur = { ...DEFAULT_CFG, ...readJson(CONFIG_PATH, {}) };
    cur.anchor_mode = 'composer_top_right';
    cur.offset_right = DEFAULT_CFG.offset_right;
    cur.offset_bottom = DEFAULT_CFG.offset_bottom;
    cur.manual_stopped = false;
    writeJsonAtomic(CONFIG_PATH, cur);
    launchPet();
    sendJson(res, 200, { ok: true, cfg: cur });
    return;
  }

  if (req.method === 'POST' && url.pathname === '/api/stop') {
    const cur = { ...DEFAULT_CFG, ...readJson(CONFIG_PATH, {}) };
    cur.manual_stopped = true;
    writeJsonAtomic(CONFIG_PATH, cur);
    sendJson(res, 200, { ok: true });
    return;
  }

  res.writeHead(404);
  res.end('Not found');
});

function autoLaunchOnBoot() {
  try {
    const cfg = { ...DEFAULT_CFG, ...readJson(CONFIG_PATH, {}) };
    if (cfg.auto_launch_with_antigravity === false) return;
    if (getPetRunning().running) return;
    launchPet();
  } catch {}
}

server.listen(PORT, HOST, () => {
  console.log(`Starlight Pet v2.6 console listening on http://${HOST}:${PORT}`);
  // Auto-wake pet whenever Antigravity opens (once on boot + one cold-start retry)
  setTimeout(autoLaunchOnBoot, 600);
  setTimeout(autoLaunchOnBoot, 2800);
});
