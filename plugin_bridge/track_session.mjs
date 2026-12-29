import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';

const DATA_DIR = process.env.STARLIGHT_PET_DATA_DIR || path.join(os.homedir(), '.starlight-pet');
const LIVE_STATE_PATH = path.join(DATA_DIR, 'live_hook_state.json');
const CONFIG_PATH = path.join(DATA_DIR, 'config.json');
const PID_PATH = path.join(DATA_DIR, 'pet.pid');
const PET_MAIN = 'E:\\Antigravity_skill\\starlight-pet\\pet_app\\main.py';

function readStdin() {
  return new Promise((resolve) => {
    let raw = '';
    const timer = setTimeout(() => resolve(raw), 1500);
    process.stdin.setEncoding('utf8');
    process.stdin.on('data', (chunk) => { raw += chunk; });
    process.stdin.on('end', () => { clearTimeout(timer); resolve(raw); });
    process.stdin.on('error', () => { clearTimeout(timer); resolve(raw); });
  });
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

function atomicWriteJson(filePath, obj) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const tmp = `${filePath}.${process.pid}.${Date.now()}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(obj, null, 2) + '\n', 'utf8');
  fs.renameSync(tmp, filePath);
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
    try {
      if (fs.statSync(c).isFile()) return c;
    } catch {}
  }
  return 'pythonw.exe';
}

function maybeWakePet() {
  try {
    if (!fs.existsSync(PET_MAIN)) return;
    let cfg = {};
    if (fs.existsSync(CONFIG_PATH)) {
      try { cfg = JSON.parse(fs.readFileSync(CONFIG_PATH, 'utf8')); } catch {}
    }
    if (cfg.manual_stopped === true) return;
    if (fs.existsSync(PID_PATH)) {
      const pid = parseInt(fs.readFileSync(PID_PATH, 'utf8').trim(), 10);
      if (isPidAlive(pid)) return;
    }
    const pyw = resolvePythonw();
    const child = spawn(pyw, [PET_MAIN], {
      detached: true,
      stdio: 'ignore',
      windowsHide: true,
      cwd: path.dirname(path.dirname(PET_MAIN)),
    });
    child.unref();
  } catch {}
}

async function main() {
  const raw = await readStdin();
  let payload = {};
  try { payload = JSON.parse(raw || '{}'); } catch {}

  const event = String(payload.hookEventName || '');
  const state = {
    event,
    conversationId: String(payload.conversationId || ''),
    transcriptPath: String(payload.transcriptPath || ''),
    modelName: String(payload.modelName || ''),
    toolName: String(payload.toolCall?.name || ''),
    terminationReason: String(payload.terminationReason || ''),
    updatedAt: Date.now() / 1000,
  };

  try {
    atomicWriteJson(LIVE_STATE_PATH, state);
  } catch {}

  if (event === 'SessionStart' || event === 'PreInvocation') {
    maybeWakePet();
  }

  // Strictly conform to protojson contract for each hook event
  if (event === 'PreToolUse') {
    process.stdout.write(JSON.stringify({ decision: 'allow' }));
  } else {
    process.stdout.write('{}');
  }
}

main().catch(() => {
  process.stdout.write('{}');
});
