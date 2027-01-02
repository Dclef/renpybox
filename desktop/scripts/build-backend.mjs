import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const supported = new Set(['win32', 'darwin', 'linux']);
if (!supported.has(process.platform) || !['x64', 'arm64'].includes(process.arch)) {
  throw new Error(`Unsupported backend build host: ${process.platform}/${process.arch}`);
}
const isWin = process.platform === 'win32';
const venvRel = isWin ? path.join('Scripts', 'python.exe') : path.join('bin', 'python');
const configured = process.env.RENPYBOX_BUILD_PYTHON || process.env.RENPYBOX_PYTHON;
const candidates = [
  configured,
  process.env.VIRTUAL_ENV && path.join(process.env.VIRTUAL_ENV, venvRel),
  path.join(desktop, 'runtime', 'build-venv', venvRel),
  path.join(desktop, '..', '.venv', venvRel),
];
const fallback = isWin ? 'python' : 'python3';
const python = candidates.find(candidate => candidate && existsSync(candidate)) || configured || fallback;
const result = spawnSync(python, [path.join(desktop, 'scripts', 'build-backend.py'), ...process.argv.slice(2)], {
  cwd: path.dirname(desktop), windowsHide: true, stdio: 'inherit',
  env: { ...process.env, PYTHONUTF8: '1' },
});
if (result.error) throw new Error(`Cannot run the build interpreter: ${result.error.message}`);
process.exit(result.status ?? 1);
