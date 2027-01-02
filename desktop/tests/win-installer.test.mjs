import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { installerArgs } from '../main/updater.js';
import {
  buildIsccArgs,
  findIsccExecutable,
  resolveChineseIslFile,
  toNumericWindowsVersion,
} from '../scripts/build-win-installer.mjs';

const DESKTOP_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const ISS_PATH = path.join(DESKTOP_DIR, 'installer', 'renpybox.iss');

test('toNumericWindowsVersion normalizes semver and prerelease versions to 4 parts', () => {
  assert.equal(toNumericWindowsVersion('0.11.0'), '0.11.0.0');
  assert.equal(toNumericWindowsVersion('0.11.0-beta.2'), '0.11.0.0');
  assert.equal(toNumericWindowsVersion('1.2'), '1.2.0.0');
  assert.equal(toNumericWindowsVersion('2.3.4.5'), '2.3.4.5');
});

test('findIsccExecutable prefers real install dirs over Chocolatey shim on PATH', () => {
  const stdPath = 'C:\\Program Files (x86)\\Inno Setup 6\\ISCC.exe';
  const chocoShim = 'C:\\ProgramData\\Chocolatey\\bin\\ISCC.exe';
  assert.equal(
    findIsccExecutable({
      env: { ISCC_PATH: 'D:\\Tools\\ISCC.exe' },
      exists: candidate => candidate === 'D:\\Tools\\ISCC.exe' || candidate === stdPath,
      which: () => chocoShim,
    }),
    'D:\\Tools\\ISCC.exe',
  );
  assert.equal(
    findIsccExecutable({
      env: {},
      exists: candidate => candidate === stdPath || candidate === chocoShim,
      which: () => chocoShim,
    }),
    stdPath,
  );
  assert.equal(
    findIsccExecutable({
      env: {},
      exists: candidate => candidate === chocoShim,
      which: () => chocoShim,
    }),
    chocoShim,
  );
  assert.equal(
    findIsccExecutable({
      env: {},
      exists: () => false,
      which: () => '',
    }),
    '',
  );
});

test('resolveChineseIslFile checks ISCC dirs first and falls back to bundled ChineseSimplified.isl', () => {
  const chocoShim = 'C:\\ProgramData\\Chocolatey\\bin\\ISCC.exe';
  const expectedIsl = 'C:\\Program Files (x86)\\Inno Setup 6\\Languages\\ChineseSimplified.isl';
  const bundledIsl = 'D:\\repo\\desktop\\installer\\ChineseSimplified.isl';
  assert.equal(
    resolveChineseIslFile(chocoShim, { env: {}, bundledIslPath: bundledIsl, exists: p => p === expectedIsl }),
    'compiler:Languages\\ChineseSimplified.isl',
  );
  assert.equal(
    resolveChineseIslFile(chocoShim, { env: {}, bundledIslPath: bundledIsl, exists: p => p === bundledIsl }),
    bundledIsl,
  );
  assert.equal(
    resolveChineseIslFile(chocoShim, { env: {}, bundledIslPath: bundledIsl, exists: () => false }),
    '',
  );
});

test('buildIsccArgs passes version, numeric version, paths, optional zh-CN isl and script path', () => {
  const argsWithZh = buildIsccArgs({
    version: '0.11.0',
    sourceDir: 'D:\\repo\\desktop\\release\\win-unpacked',
    outputDir: 'D:\\repo\\desktop\\release',
    iconFile: 'D:\\repo\\resource\\icon.ico',
    issFile: 'D:\\repo\\desktop\\installer\\renpybox.iss',
    chineseIslFile: 'compiler:Languages\\ChineseSimplified.isl',
  });
  assert.deepEqual(argsWithZh, [
    '/DAppVersion=0.11.0',
    '/DAppNumericVersion=0.11.0.0',
    '/DSourceDir=D:\\repo\\desktop\\release\\win-unpacked',
    '/DOutputDir=D:\\repo\\desktop\\release',
    '/DOutputBaseFilename=RenpyBox-0.11.0-x64',
    '/DIconFile=D:\\repo\\resource\\icon.ico',
    '/DChineseIslFile=compiler:Languages\\ChineseSimplified.isl',
    'D:\\repo\\desktop\\installer\\renpybox.iss',
  ]);

  const argsNoZh = buildIsccArgs({
    version: '0.11.0',
    sourceDir: 'D:\\win-unpacked',
    outputDir: 'D:\\release',
    iconFile: 'D:\\icon.ico',
    issFile: 'D:\\renpybox.iss',
  });
  assert.equal(argsNoZh.some(arg => arg.startsWith('/DChineseIslFile=')), false);
});

test('installerArgs formats Inno Setup /DIR= parameter cleanly', () => {
  assert.deepEqual(installerArgs(''), []);
  assert.deepEqual(installerArgs('   '), []);
  assert.deepEqual(installerArgs('D:\\Games\\RenpyBox'), ['/DIR=D:\\Games\\RenpyBox']);
  assert.deepEqual(installerArgs('C:\\Program Files\\RenpyBox'), ['/DIR=C:\\Program Files\\RenpyBox']);
});

test('renpybox.iss and bundled ChineseSimplified.isl have UTF-8 BOM and required directives', () => {
  const raw = readFileSync(ISS_PATH);
  assert.equal(raw[0], 0xef, 'renpybox.iss must start with UTF-8 BOM for Inno Setup Chinese strings');
  assert.equal(raw[1], 0xbb);
  assert.equal(raw[2], 0xbf);

  const text = raw.toString('utf8');
  assert.match(text, /^Compression=lzma2\/normal\r?$/m);
  assert.match(text, /^SolidCompression=yes\r?$/m);
  assert.match(text, /^ArchitecturesAllowed=x64compatible\r?$/m);
  assert.match(text, /^ArchitecturesInstallIn64BitMode=x64compatible\r?$/m);
  assert.match(text, /^PrivilegesRequired=lowest\r?$/m);
  assert.match(text, /^PrivilegesRequiredOverridesAllowed=dialog\r?$/m);
  assert.match(text, /^ChangesAssociations=yes\r?$/m);
  assert.match(text, /Software\\Classes\\\.rbox/);
  assert.match(text, /d64845d3-090e-58a1-a7f4-37427b7b00d2/);
  assert.match(text, /Pos\('\/D=', UpperTail\)/);
  assert.match(text, /Uninstall RenpyBox\.exe/);

  const zhRaw = readFileSync(path.join(DESKTOP_DIR, 'installer', 'ChineseSimplified.isl'));
  assert.equal(zhRaw[0], 0xef, 'ChineseSimplified.isl must start with UTF-8 BOM');
  assert.equal(zhRaw[1], 0xbb);
  assert.equal(zhRaw[2], 0xbf);
  const zhText = zhRaw.toString('utf8');
  assert.match(zhText, /^StatusExtractFiles=正在提取文件\.\.\.\r?$/m);
  assert.match(zhText, /^LanguageID=\$0804\r?$/m);
});
