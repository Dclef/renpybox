import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { parseDesktopVersion } from '../main/updater.js';

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const config = JSON.parse(readFileSync(path.join(desktop, 'package.json'), 'utf8'));
const release = path.resolve(desktop, process.argv[2] || 'release');
const platform = process.platform;
const isWin = platform === 'win32';
const isMac = platform === 'darwin';

function resolvePackagedResources() {
  if (isWin) return path.join(release, 'win-unpacked', 'resources');
  if (isMac) {
    const candidates = [
      path.join(release, 'mac-arm64', 'RenpyBox.app', 'Contents', 'Resources'),
      path.join(release, 'mac-universal', 'RenpyBox.app', 'Contents', 'Resources'),
      path.join(release, 'mac', 'RenpyBox.app', 'Contents', 'Resources'),
    ];
    return candidates.find(candidate => existsSync(candidate)) || candidates[0];
  }
  return path.join(release, 'linux-unpacked', 'resources');
}

const packaged = resolvePackagedResources();
const hash = filename => createHash('sha256').update(readFileSync(filename)).digest('hex');
assert(parseDesktopVersion(config.version), 'Expected a desktop release version');
// 更新逻辑改为 desktop/main/updater.js 直接查 GitHub Releases API：不再需要 electron-builder
// 的 publish 配置，也不再生成 app-update.yml / blockmap / latest.yml。
assert.equal(config.build.publish, undefined, 'Desktop updates must not fall back to electron-builder publish metadata');
const dependencies = { ...config.dependencies, ...config.devDependencies };
assert(!('electron-updater' in dependencies), 'electron-updater must stay removed: the updater talks to the GitHub API directly');
assert(!('builder-util-runtime' in dependencies), 'builder-util-runtime was only used by electron-updater');
// renderer 依赖由 Vite 打进 dist，主进程不需要 node_modules：
// 声明成生产依赖会让 electron-builder 把 antd/lucide 整份塞进 app.asar（约 84MB）。
assert.deepEqual(Object.keys(config.dependencies), [],
  'Desktop main/shell import no third-party runtime package; keep dependencies empty and let Vite bundle the renderer');
assert(!existsSync(path.join(packaged, 'app-update.yml')), 'Stale app-update.yml found inside the packaged resources');
// 免安装 zip 与未打包目录由 electron-builder 产出，Windows 安装包由 Inno Setup 基于 win-unpacked 单次流式打包。
assert.match(config.scripts['pack:win'], /--win dir zip/, 'pack:win must build win-unpacked dir and the portable zip');
assert.match(config.scripts['pack:win'], /build-win-installer\.mjs/, 'pack:win must compile the Inno Setup installer');
assert(existsSync(path.join(desktop, 'installer', 'renpybox.iss')), 'Missing Inno Setup script: desktop/installer/renpybox.iss');
const backendBin = isWin ? 'backend/RenpyBoxBackend.exe' : 'backend/RenpyBoxBackend';
const requiredFiles = [
  'app.asar',
  backendBin,
  'backend/_internal/resource/icon.ico',
  'backend/build-manifest.json',
  'renpybox/icon.ico',
  'renpybox/icon.png',
];
for (const file of requiredFiles) {
  assert(existsSync(path.join(packaged, file)), `Missing packaged file: ${file} (in ${packaged})`);
}
const backendFiles = readdirSync(path.join(packaged, 'backend', '_internal'));
if (isWin) {
  assert(backendFiles.some(name => /^python[0-9]+[.]dll$/.test(name)), 'Bundled Python DLL is missing');
} else if (isMac) {
  assert(
    backendFiles.some(name => /^libpython.*\.(dylib|so)$/.test(name) || name === 'Python' || name === 'Python.framework'),
    'Bundled Python runtime library is missing on macOS',
  );
} else {
  assert(backendFiles.some(name => /^libpython[0-9.]+[.]so/.test(name)), 'Bundled libpython shared library is missing on Linux');
}
assert.equal(hash(path.join(packaged, 'renpybox', 'icon.ico')), hash(path.join(desktop, '..', 'resource', 'icon.ico')));
const resources = path.join(packaged, 'backend', '_internal', 'resource');
const pending = [resources];
while (pending.length) {
  const folder = pending.pop();
  for (const entry of readdirSync(folder, { withFileTypes: true })) {
    const filename = path.join(folder, entry.name);
    if (entry.isDirectory()) pending.push(filename);
    else assert(!/^(config[.]json|secrets[.]json|credentials[.]json|[.]env(?:[.].*)?)$/i.test(entry.name),
      `Private configuration included: ${path.relative(resources, filename)}`);
  }
}
// 老的 electron-updater 产物不应再留在 Windows 发布目录里误导用户
if (isWin) {
  const releaseFiles = readdirSync(release, { withFileTypes: true })
    .filter(entry => entry.isFile()).map(entry => entry.name);
  for (const unwanted of releaseFiles.filter(name => name.endsWith('.blockmap') || name === 'app-update.yml' || name === 'latest.yml')) {
    assert.fail(`Remove stale update metadata from release/: ${unwanted}`);
  }
}
console.log(`[package] Bundled Python, icons, private-file exclusions, direct GitHub update feed and ${platform} artifacts verified.`);
