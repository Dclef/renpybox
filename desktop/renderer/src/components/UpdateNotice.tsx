/**
 * 更新提示弹窗：桌面端有结果时必须主动告诉用户。
 *
 * 以前只有一个静默的后台检查，结果写进设置页的一行文字 —— 用户永远
 * 不会主动翻到那一页，于是「检查了但没提示」＝「没检查」。
 *
 * 这里处理四个阶段：
 *   1. 检查到新版本 → 弹「发现新版本」（同一版本点「稍后再说」后记进 localStorage）。
 *   2. 从弹窗点「下载更新」→ 原地切换为下载进度弹窗，支持「后台下载」或「取消下载」。
 *   3. 下载完成（无论从弹窗还是设置页发起）→ 主动弹「新版本已就绪」，提供「立即安装 / 稍后安装」
 *      （仍需用户点确认，避免打断未保存的翻译或创作工程）。
 *   4. 启动时发现运行版本和上次记录的不同 → 弹「更新完成」并展示该版本的更新日志。
 */

import { useEffect, useRef, useState } from 'react';
import { Progress } from 'antd';

import { ChangelogView } from './ChangelogView';
import { useT } from '../i18n';
import type { DesktopUpdateState } from '../preload';
import { Dialog } from '../ui';
import {
  latestChangelogSection,
  resolveInstallPlatformHintKey,
  shouldAnnounceUpdate,
  shouldOfferInstall,
  shouldOfferUpdate,
  shouldShowDownloadProgress,
} from '../lib/updateNotice.mjs';
import { formatMegabytes } from '../lib/webUpdateStatus.mjs';

const DISMISS_KEY = 'renpybox.dismissedUpdateVersion';
const LAST_RUN_KEY = 'renpybox.lastRunVersion';

function readStore(key: string): string {
  try { return window.localStorage.getItem(key) ?? ''; } catch { return ''; }
}

function writeStore(key: string, value: string) {
  try { window.localStorage.setItem(key, value); } catch { /* 隐私模式等场景忽略 */ }
}

export function UpdateNotice() {
  const t = useT();
  const [update, setUpdate] = useState<DesktopUpdateState | null>(null);
  const [dismissed, setDismissed] = useState(() => readStore(DISMISS_KEY));
  const [dismissedInstall, setDismissedInstall] = useState('');
  const [trackingDownload, setTrackingDownload] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [downloadError, setDownloadError] = useState('');
  const [justUpdated, setJustUpdated] = useState<{ version: string; notes: string } | null>(null);
  const [showUpdated, setShowUpdated] = useState(false);
  const startedFromNoticeRef = useRef(false);

  // 订阅主进程推送的更新状态；同时补一次初始快照（推送可能早于挂载）。
  useEffect(() => {
    const bridge = window.renpy;
    if (!bridge) return;
    let active = true;
    let received = false;
    const applyState = (next: DesktopUpdateState) => {
      if (!active) return;
      setUpdate(next);
      if (next.status === 'downloading') {
        // 新一轮下载开始时清空本会话的「稍后安装」记录，确保完成后会再次提示。
        setDismissedInstall('');
        return;
      }
      setCancelling(false);
      setTrackingDownload(false);
      if (next.status === 'error' && startedFromNoticeRef.current) {
        startedFromNoticeRef.current = false;
        setDownloadError(next.error || t('app_update_status_failed'));
      } else if (next.status === 'downloaded' || next.status === 'available' || next.status === 'latest') {
        startedFromNoticeRef.current = false;
      }
    };
    const unsubscribe = bridge.updater.onState((next) => {
      received = true;
      applyState(next);
    });
    void bridge.updater.state()
      .then((next) => { if (!received) applyState(next); })
      .catch(() => { /* 设置页会报同一条错误，这里静默 */ });
    return () => { active = false; unsubscribe(); };
  }, [t]);

  // 更新完成检测：运行版本变了就弹一次变更说明。
  useEffect(() => {
    const bridge = window.renpy;
    if (!bridge) return;
    let active = true;
    void bridge.appInfo().then(async (info) => {
      if (!active) return;
      const current = String(info?.appVersion ?? '').trim();
      if (!current) return;
      const previous = readStore(LAST_RUN_KEY);
      writeStore(LAST_RUN_KEY, current);
      // 首次运行没有记录，不算「刚更新」。
      if (!shouldAnnounceUpdate(previous, current)) return;
      let notes = '';
      try {
        notes = latestChangelogSection(await bridge.changelog());
      } catch { /* 日志读不到就只报版本号 */ }
      if (!active) return;
      setJustUpdated({ version: current, notes });
      setShowUpdated(true);
    }).catch(() => { /* 读不到版本信息时不打扰用户 */ });
    return () => { active = false; };
  }, []);

  // 各纯函数已经排除了 packaged/status/空版本，这里做一次显式收窄给 TS 看。
  const offered = shouldOfferUpdate(update, dismissed) && update ? update : null;
  const downloadingModal = shouldShowDownloadProgress(update, trackingDownload) && update ? update : null;
  const readyToInstall = shouldOfferInstall(update, dismissedInstall) && update ? update : null;

  const progress = Math.max(0, Math.min(100, Math.round(update?.progress || 0)));
  const downloadedBytes = Math.max(0, Number(update?.downloadedBytes) || 0);
  const totalBytes = Math.max(0, Number(update?.totalBytes) || Number(update?.assetSize) || 0);
  const bytesText = totalBytes > 0 ? `${formatMegabytes(downloadedBytes)} / ${formatMegabytes(totalBytes)}` : '';

  const download = async () => {
    const updater = window.renpy?.updater;
    if (!updater || downloading) return;
    startedFromNoticeRef.current = true;
    setDismissedInstall('');
    setDownloadError('');
    setTrackingDownload(true);
    setDownloading(true);
    try {
      const next = await updater.download();
      setUpdate(next);
      if (next.status === 'error' && startedFromNoticeRef.current) {
        startedFromNoticeRef.current = false;
        setTrackingDownload(false);
        setDownloadError(next.error || t('app_update_status_failed'));
      }
    } catch (error) {
      startedFromNoticeRef.current = false;
      setTrackingDownload(false);
      setDownloadError(error instanceof Error ? error.message : String(error));
    } finally {
      setDownloading(false);
    }
  };

  const cancelDownload = async () => {
    const updater = window.renpy?.updater;
    if (!updater || cancelling) return;
    startedFromNoticeRef.current = false;
    setCancelling(true);
    setTrackingDownload(false);
    try {
      setUpdate(await updater.cancel());
    } catch {
      setCancelling(false);
    }
  };

  const install = async () => {
    const updater = window.renpy?.updater;
    if (!updater || installing) return;
    startedFromNoticeRef.current = true;
    setInstalling(true);
    try {
      const next = await updater.install() as Partial<DesktopUpdateState> | undefined;
      if (next?.status === 'error' && startedFromNoticeRef.current) {
        startedFromNoticeRef.current = false;
        setDownloadError(next.error || t('app_update_status_failed'));
      }
    } catch (error) {
      startedFromNoticeRef.current = false;
      setDownloadError(error instanceof Error ? error.message : String(error));
    } finally {
      setInstalling(false);
    }
  };

  return (
    <>
      {offered ? (
        <Dialog
          title={`${t('app_update_notice_title')} ${offered.version}`}
          confirmText={t('app_update_download')}
          confirmDisabled={downloading}
          cancelText={t('app_update_notice_later')}
          onCancel={() => {
            const version = offered.version;
            writeStore(DISMISS_KEY, version);
            setDismissed(version);
          }}
          onConfirm={() => { void download(); }}
        >
          {offered.releaseNotes?.trim()
            ? <ChangelogView markdown={latestChangelogSection(offered.releaseNotes)} />
            : t('app_update_notice_body')}
        </Dialog>
      ) : null}
      {downloadingModal ? (
        <Dialog
          title={`${t('app_update_downloading_title')} ${downloadingModal.version}`.trim()}
          cancelText={t('app_update_background_download')}
          extraText={cancelling ? t('app_update_cancelling') : t('app_update_cancel_download')}
          extraDisabled={cancelling}
          onCancel={() => setTrackingDownload(false)}
          onExtra={() => { void cancelDownload(); }}
        >
          <div
            className="rb-update-notice-progress"
            aria-label={t('app_update_download_progress').replace('{progress}', String(progress))}
          >
            <Progress percent={progress} size="small" showInfo={false} />
            <span className="rb-update-notice-percent">{progress}%</span>
            {bytesText ? <span className="rb-update-bytes">{bytesText}</span> : null}
          </div>
          <p className="rb-update-notice-hint">{t('app_update_downloading_hint')}</p>
        </Dialog>
      ) : null}
      {readyToInstall ? (
        <Dialog
          title={`${t('app_update_ready_title')} ${readyToInstall.version}`.trim()}
          confirmText={t('app_update_install_now')}
          confirmDisabled={installing}
          cancelText={t('app_update_install_later')}
          onCancel={() => setDismissedInstall(readyToInstall.version)}
          onConfirm={() => { void install(); }}
        >
          {t(resolveInstallPlatformHintKey(readyToInstall.assetName))}
        </Dialog>
      ) : null}
      {downloadError ? (
        <Dialog
          title={t('app_update_download_failed_title')}
          cancelText={t('app_close')}
          onCancel={() => setDownloadError('')}
        >
          {downloadError}
        </Dialog>
      ) : null}
      {justUpdated && showUpdated ? (
        <Dialog
          title={`${t('app_updated_title')} ${justUpdated.version}`}
          confirmText={t('app_updated_confirm')}
          onCancel={() => setShowUpdated(false)}
          onConfirm={() => setShowUpdated(false)}
        >
          {justUpdated.notes
            ? <ChangelogView markdown={justUpdated.notes} />
            : t('app_updated_body')}
        </Dialog>
      ) : null}
    </>
  );
}
