/**
 * 更新镜像与提示逻辑。
 *
 * 运行（pwsh）：
 *   cd desktop; node --test tests/updater-mirror.test.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';

import { GITHUB_DOWNLOAD_MIRRORS, downloadCandidates, mirrorUrls } from '../main/updater-mirror.js';
import {
  latestChangelogSection,
  resolveInstallPlatformHintKey,
  shouldAnnounceUpdate,
  shouldOfferInstall,
  shouldOfferUpdate,
  shouldShowDownloadProgress,
} from '../renderer/src/lib/updateNotice.mjs';

const ASSET = 'https://github.com/dclef/renpybox/releases/download/v0.9.2/RenpyBox-0.9.2-x64.exe';

test('只对 GitHub Release 下载地址生成镜像，其它 url 原样跳过', () => {
  // 默认只内置两条实测可用的加速镜像，顺序按实测速度（fastgit.cc 优先）。
  assert.deepEqual(mirrorUrls(ASSET), [
    `https://fastgit.cc/${ASSET}`,
    `https://cors.isteed.cc/${ASSET}`,
  ]);
  // API 查询与普通网页不套镜像
  assert.deepEqual(mirrorUrls('https://api.github.com/repos/dclef/renpybox/releases'), []);
  assert.deepEqual(mirrorUrls('https://github.com/dclef/renpybox'), []);
  assert.deepEqual(mirrorUrls('http://github.com/a/b/releases/download/v1/x.exe'), []);
  assert.deepEqual(mirrorUrls(''), []);
  assert.deepEqual(mirrorUrls(null), []);
});

test('下载候选镜像优先、直连兜底在最后，且不重复', () => {
  const candidates = downloadCandidates(ASSET);
  // 国内直连 objects.githubusercontent.com 常常挂满超时，所以镜像排前面。
  assert.deepEqual(candidates, [
    `https://fastgit.cc/${ASSET}`,
    `https://cors.isteed.cc/${ASSET}`,
    ASSET,
  ]);
  assert.equal(candidates.at(-1), ASSET, '直连必须留在最后兜底');
  assert.equal(new Set(candidates).size, candidates.length, '候选不能重复');
  // 非 GitHub 地址没有镜像，只有它自己一个候选
  assert.deepEqual(downloadCandidates('https://example.test/x.exe'), ['https://example.test/x.exe']);
});

test('默认镜像清单只剩两条可用镜像，实测淘汰的镜像不再出现', () => {
  assert.deepEqual([...GITHUB_DOWNLOAD_MIRRORS], ['https://fastgit.cc/', 'https://cors.isteed.cc/']);
  const joined = GITHUB_DOWNLOAD_MIRRORS.join(' ').toLowerCase();
  for (const dropped of ['ghfast.top', 'ghproxy.net', 'gh-proxy.com']) {
    assert.equal(joined.includes(dropped), false, `默认清单不应再包含 ${dropped}`);
  }
});

test('更新日志只取第一个版本段落', () => {
  const markdown = '# 更新日志\n\n## v0.9.2 - 2026-10-18\n- 修 A\n- 修 B\n\n## v0.9.1 - 2026-10-17\n- 旧项\n';
  const section = latestChangelogSection(markdown);
  assert.match(section, /^## v0\.9\.2/);
  assert.match(section, /修 A/);
  assert.doesNotMatch(section, /v0\.9\.1/);
  assert.equal(latestChangelogSection('没有标题'), '没有标题');
  assert.equal(latestChangelogSection(''), '');
});

test('发现新版本的弹窗条件', () => {
  const base = { packaged: true, status: 'available', version: '0.9.2' };
  assert.equal(shouldOfferUpdate(base), true);
  assert.equal(shouldOfferUpdate({ ...base, status: 'latest' }), false);
  assert.equal(shouldOfferUpdate({ ...base, packaged: false }), false, '开发模式不弹');
  assert.equal(shouldOfferUpdate({ ...base, version: '' }), false);
  assert.equal(shouldOfferUpdate(null), false);
  // 用户点过「稍后再说」的版本不再弹，换版本照弹
  assert.equal(shouldOfferUpdate(base, '0.9.2'), false);
  assert.equal(shouldOfferUpdate(base, '0.9.1'), true);
});

test('下载进度弹窗只在从弹窗发起且下载中时显示', () => {
  const downloading = { packaged: true, status: 'downloading', version: '0.11.0' };
  assert.equal(shouldShowDownloadProgress(downloading, true), true);
  assert.equal(shouldShowDownloadProgress(downloading, false), false, '从设置页下载或已切后台时不弹');
  assert.equal(shouldShowDownloadProgress({ ...downloading, status: 'downloaded' }, true), false);
  assert.equal(shouldShowDownloadProgress({ ...downloading, packaged: false }, true), false);
  assert.equal(shouldShowDownloadProgress(null, true), false);
});

test('下载完成后的立即安装弹窗条件与平台说明文案', () => {
  const ready = { packaged: true, status: 'downloaded', version: '0.11.0' };
  assert.equal(shouldOfferInstall(ready), true);
  assert.equal(shouldOfferInstall(ready, '0.11.0'), false, '点过稍后安装的同版本不再重复弹');
  assert.equal(shouldOfferInstall(ready, '0.10.3'), true);
  assert.equal(shouldOfferInstall({ ...ready, status: 'downloading' }), false);
  assert.equal(shouldOfferInstall({ ...ready, packaged: false }), false);
  assert.equal(shouldOfferInstall({ ...ready, version: '' }), false);
  assert.equal(shouldOfferInstall(null), false);

  assert.equal(resolveInstallPlatformHintKey('RenpyBox-0.11.0-mac-arm64.dmg'), 'app_update_ready_body_mac');
  assert.equal(resolveInstallPlatformHintKey('RenpyBox-0.11.0-linux-x64.AppImage'), 'app_update_ready_body_linux');
  assert.equal(resolveInstallPlatformHintKey('RenpyBox-0.11.0-x64.exe'), 'app_update_install_dialog_body');
  assert.equal(resolveInstallPlatformHintKey(''), 'app_update_install_dialog_body');
});

test('更新完成提示：首次运行不弹，版本变化才弹', () => {
  assert.equal(shouldAnnounceUpdate('', '0.9.2'), false, '首次运行没有历史版本');
  assert.equal(shouldAnnounceUpdate('0.9.2', '0.9.2'), false);
  assert.equal(shouldAnnounceUpdate('0.9.1', '0.9.2'), true);
  assert.equal(shouldAnnounceUpdate(null, '0.9.2'), false);
  assert.equal(shouldAnnounceUpdate('0.9.1', ''), false);
});
