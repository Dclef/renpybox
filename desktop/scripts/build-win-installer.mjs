import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, statSync, unlinkSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP_DIR = path.resolve(SCRIPT_DIR, '..');

/** 把语义化版本号（如 0.11.0 或 0.11.0-beta.1）标准化为 Windows 4 段数字版本（0.11.0.0）。 */
export function toNumericWindowsVersion(version) {
  const core = String(version || '').trim().split('-')[0];
  const parts = core.split('.').map(part => {
    const num = Number.parseInt(part, 10);
    return Number.isFinite(num) && num >= 0 ? num : 0;
  });
  while (parts.length < 4) parts.push(0);
  return parts.slice(0, 4).join('.');
}

function standardInnoDirs(env = process.env) {
  return [
    'C:\\Program Files (x86)\\Inno Setup 6',
    'C:\\Program Files\\Inno Setup 6',
    env.LOCALAPPDATA ? path.win32.join(env.LOCALAPPDATA, 'Programs', 'Inno Setup 6') : '',
  ].filter(Boolean);
}

/** 定位本机或 CI 上的 Inno Setup 6 编译器 ISCC.exe（优先真实安装目录，避开 Chocolatey shim）。 */
export function findIsccExecutable({
  env = process.env,
  exists = existsSync,
  which = () => {
    try {
      return execFileSync('where.exe', ['ISCC.exe'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
        .split(/\r?\n/)
        .map(line => line.trim())
        .find(Boolean) || '';
    } catch {
      return '';
    }
  },
} = {}) {
  const candidates = [
    env.ISCC_PATH,
    ...standardInnoDirs(env).map(dir => path.win32.join(dir, 'ISCC.exe')),
    which(),
  ].filter(Boolean);

  for (const candidate of candidates) {
    if (exists(candidate)) return candidate;
  }
  return '';
}

/** 解析简体中文语言文件：优先 Inno Setup 自带目录，缺失时回退仓库内置的 ChineseSimplified.isl。 */
export function resolveChineseIslFile(
  isccPath,
  {
    env = process.env,
    exists = existsSync,
    bundledIslPath = path.join(DESKTOP_DIR, 'installer', 'ChineseSimplified.isl'),
  } = {},
) {
  const dirs = [
    isccPath ? path.win32.dirname(isccPath) : '',
    ...standardInnoDirs(env),
  ].filter(Boolean);

  for (const dir of dirs) {
    const candidate = path.win32.join(dir, 'Languages', 'ChineseSimplified.isl');
    if (exists(candidate)) return 'compiler:Languages\\ChineseSimplified.isl';
  }
  if (bundledIslPath && exists(bundledIslPath)) {
    return bundledIslPath;
  }
  return '';
}

/** 构造传给 ISCC.exe 的参数列表（不含 shell，安全兼容含空格路径）。 */
export function buildIsccArgs({
  version,
  sourceDir,
  outputDir,
  iconFile,
  issFile,
  chineseIslFile = '',
}) {
  const args = [
    `/DAppVersion=${version}`,
    `/DAppNumericVersion=${toNumericWindowsVersion(version)}`,
    `/DSourceDir=${sourceDir}`,
    `/DOutputDir=${outputDir}`,
    `/DOutputBaseFilename=RenpyBox-${version}-x64`,
    `/DIconFile=${iconFile}`,
  ];
  if (chineseIslFile) {
    args.push(`/DChineseIslFile=${chineseIslFile}`);
  }
  args.push(issFile);
  return args;
}

function main() {
  if (process.platform !== 'win32') {
    throw new Error(`Windows Inno Setup installer can only be built on Windows (current: ${process.platform})`);
  }

  const pkg = JSON.parse(readFileSync(path.join(DESKTOP_DIR, 'package.json'), 'utf8'));
  const version = pkg.version;
  const releaseDir = path.resolve(DESKTOP_DIR, process.argv[2] || 'release');
  const sourceDir = path.join(releaseDir, 'win-unpacked');
  const issFile = path.join(DESKTOP_DIR, 'installer', 'renpybox.iss');
  const iconFile = path.resolve(DESKTOP_DIR, '..', 'resource', 'icon.ico');
  const expectedExe = path.join(releaseDir, `RenpyBox-${version}-x64.exe`);

  if (!existsSync(path.join(sourceDir, 'RenpyBox.exe'))) {
    throw new Error(`Missing unpacked Windows app at ${sourceDir}. Run electron-builder --win dir zip --x64 first.`);
  }
  if (!existsSync(issFile)) {
    throw new Error(`Missing Inno Setup script: ${issFile}`);
  }

  const isccPath = findIsccExecutable();
  if (!isccPath) {
    throw new Error(
      'Inno Setup 6 (ISCC.exe) not found. Install Inno Setup 6 or set ISCC_PATH to ISCC.exe.',
    );
  }

  if (existsSync(expectedExe)) {
    unlinkSync(expectedExe);
  }

  const chineseIslFile = resolveChineseIslFile(isccPath);
  const args = buildIsccArgs({
    version,
    sourceDir,
    outputDir: releaseDir,
    iconFile,
    issFile,
    chineseIslFile,
  });

  console.log(`[installer] Building ${path.basename(expectedExe)} with Inno Setup: ${isccPath}`);
  if (chineseIslFile) {
    console.log(`[installer] Using Simplified Chinese language file: ${chineseIslFile}`);
  } else if (process.env.CI) {
    throw new Error('ChineseSimplified.isl not found in Inno Setup Languages/; refusing to ship an English-only CI installer.');
  } else {
    console.warn('[installer] ChineseSimplified.isl not found in Inno Setup Languages/; building English-only installer.');
  }

  execFileSync(isccPath, args, { stdio: 'inherit' });

  if (!existsSync(expectedExe)) {
    throw new Error(`Inno Setup finished without creating ${expectedExe}`);
  }
  const sizeMb = (statSync(expectedExe).size / (1024 * 1024)).toFixed(1);
  console.log(`[installer] Created ${expectedExe} (${sizeMb} MB)`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
