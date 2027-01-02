/**
 * 更新提示用的纯函数（可被 node --test 直接导入，不依赖 React）。
 */

/** 取更新日志里第一个版本段落，避免把整份 CHANGELOG 塞进弹窗。 */
export function latestChangelogSection(markdown) {
  const text = String(markdown ?? '');
  const start = text.indexOf('## ');
  if (start < 0) return text.trim();
  const rest = text.slice(start);
  const next = rest.indexOf('\n## ', 1);
  return (next < 0 ? rest : rest.slice(0, next)).trim();
}

/**
 * 判断是否要弹「发现新版本」。
 *
 * 只有：安装版 + 状态为 available + 有版本号 + 该版本没被用户忽略过。
 * dismissed 存的是用户点过「稍后再说」的版本号。
 */
export function shouldOfferUpdate(update, dismissed = '') {
  if (!update || update.packaged !== true) return false;
  if (update.status !== 'available') return false;
  const version = String(update.version ?? '').trim();
  if (!version) return false;
  return version !== String(dismissed ?? '').trim();
}

/**
 * 判断是否要在全局更新弹窗里展示下载进度。
 *
 * 只有用户从弹窗发起下载、且尚未切到后台下载时才展示，避免从设置页下载时再多弹一个窗。
 */
export function shouldShowDownloadProgress(update, trackingDownload = false) {
  if (!trackingDownload || !update || update.packaged !== true) return false;
  return update.status === 'downloading';
}

/**
 * 判断是否要弹「新版本已就绪，立即安装」。
 *
 * 只有：安装版 + 状态为 downloaded + 有版本号 + 当前会话未点过「稍后安装」。
 */
export function shouldOfferInstall(update, dismissedInstall = '') {
  if (!update || update.packaged !== true) return false;
  if (update.status !== 'downloaded') return false;
  const version = String(update.version ?? '').trim();
  if (!version) return false;
  return version !== String(dismissedInstall ?? '').trim();
}

/** 按安装包后缀选择对应平台的安装确认说明文案键。 */
export function resolveInstallPlatformHintKey(assetName) {
  const lower = String(assetName ?? '').trim().toLowerCase();
  if (lower.endsWith('.dmg')) return 'app_update_ready_body_mac';
  if (lower.endsWith('.appimage')) return 'app_update_ready_body_linux';
  return 'app_update_install_dialog_body';
}

/**
 * 是否需要弹「已更新到 x.y.z」。
 *
 * previous 是上次运行记录的版本；没有记录（首次运行）不算更新，
 * 与当前版本相同也不算。
 */
export function shouldAnnounceUpdate(previous, current) {
  const from = String(previous ?? '').trim();
  const to = String(current ?? '').trim();
  if (!to) return false;
  return from !== '' && from !== to;
}
