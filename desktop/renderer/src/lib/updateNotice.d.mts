import type { DesktopUpdateState } from '../preload';

export function latestChangelogSection(markdown: string): string;
export function shouldOfferUpdate(
  update: Partial<DesktopUpdateState> | null | undefined,
  dismissed?: string,
): boolean;
export function shouldShowDownloadProgress(
  update: Partial<DesktopUpdateState> | null | undefined,
  trackingDownload?: boolean,
): boolean;
export function shouldOfferInstall(
  update: Partial<DesktopUpdateState> | null | undefined,
  dismissedInstall?: string,
): boolean;
export function resolveInstallPlatformHintKey(
  assetName: string | null | undefined,
): 'app_update_ready_body_mac' | 'app_update_ready_body_linux' | 'app_update_install_dialog_body';
export function shouldAnnounceUpdate(previous: string | null | undefined, current: string | null | undefined): boolean;
