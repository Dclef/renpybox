export const DESKTOP_TAG_PATTERN = /^(?:RenpyBox_)?v?(\d+)\.(\d+)\.(\d+)(?:-newui\.(\d+))?$/;

/** 标签只是版本信息；是否属于桌面发布由对应版本的安装包决定。 */
export function parseDesktopVersion(value) {
  const match = DESKTOP_TAG_PATTERN.exec(String(value ?? '').trim());
  if (!match) return null;
  const version = { major: Number(match[1]), minor: Number(match[2]), patch: Number(match[3]), build: match[4] === undefined ? null : Number(match[4]) };
  return Object.values(version).every(part => part === null || Number.isSafeInteger(part)) ? version : null;
}

export function desktopVersionString(value) {
  const version = parseDesktopVersion(value);
  if (!version) return '';
  const core = `${version.major}.${version.minor}.${version.patch}`;
  return version.build === null ? core : `${core}-newui.${version.build}`;
}

export function compareDesktopVersions(left, right) {
  const a = parseDesktopVersion(left);
  const b = parseDesktopVersion(right);
  if (!a && !b) return 0;
  if (!a) return -1;
  if (!b) return 1;
  for (const key of ['major', 'minor', 'patch']) {
    if (a[key] !== b[key]) return a[key] > b[key] ? 1 : -1;
  }
  if (a.build === b.build) return 0;
  if (a.build === null) return 1;
  if (b.build === null) return -1;
  return a.build > b.build ? 1 : -1;
}

/** 按目标系统返回当前版本唯一合法的官方安装包资产名。 */
export function expectedInstallerName(version, { platform = 'win32', arch = 'x64' } = {}) {
  const clean = String(version ?? '').trim();
  if (!clean) return '';
  if (platform === 'darwin') {
    const macArch = arch === 'x64' ? 'x64' : 'arm64';
    return `RenpyBox-${clean}-mac-${macArch}.dmg`;
  }
  if (platform === 'linux') {
    return `RenpyBox-${clean}-linux-x64.AppImage`;
  }
  // Windows：0.9.x 起统一为 RenpyBox-<version>-x64.exe；更早的 -newui.N 测试版保留旧资产名兼容。
  return clean.includes('-newui.')
    ? `RenpyBox-NewUI-${clean}-x64.exe`
    : `RenpyBox-${clean}-x64.exe`;
}

/** 必须属于同一个版本且匹配当前平台；zip、Qt 兼容包及误传的旧安装包均不参与更新。 */
export function selectInstallerAsset(release, options = {}) {
  const version = desktopVersionString(release?.tag_name);
  if (!version) return null;
  const expectedName = expectedInstallerName(version, options).toLowerCase();
  if (!expectedName) return null;
  const assets = Array.isArray(release?.assets) ? release.assets : [];
  return assets.find(asset => (
    String(asset?.name ?? '').toLowerCase() === expectedName
    && Number.isSafeInteger(asset?.size) && asset.size > 0
    && /^https?:\/\//i.test(String(asset?.browser_download_url ?? ''))
  )) ?? null;
}

export function pickLatestRelease(releases, currentVersion, options = {}) {
  const stable = parseDesktopVersion(currentVersion)?.build === null;
  const candidates = (Array.isArray(releases) ? releases : [])
    .filter(release => release && release.draft !== true)
    .filter(release => parseDesktopVersion(release.tag_name) && selectInstallerAsset(release, options))
    .filter(release => !stable || (release.prerelease !== true && parseDesktopVersion(release.tag_name).build === null))
    .filter(release => compareDesktopVersions(release.tag_name, currentVersion) > 0);
  return candidates.sort((a, b) => compareDesktopVersions(b.tag_name, a.tag_name))[0] ?? null;
}
