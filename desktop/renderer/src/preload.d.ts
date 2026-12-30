/** preload 暴露的窗口能力（见 main/preload-main.cjs）。 */

interface FileDialogFilter { name: string; extensions: string[] }
interface FileDialogOptions { defaultPath?: string; filters?: FileDialogFilter[] }

export interface DesktopUpdateState {
  status: 'dev' | 'idle' | 'checking' | 'available' | 'latest' | 'downloading' | 'downloaded' | 'error';
  currentVersion: string;
  version: string;
  error: string;
  progress: number;
  releaseNotes?: string;
  releaseUrl?: string;
  packaged: boolean;
  // 下载阶段才出现：发布资产的名称/地址/大小/校验值，以及下载完成后的安装包路径。
  assetName?: string;
  assetUrl?: string;
  assetSize?: number;
  assetDigest?: string;
  filePath?: string;
  // 下载进度：已下载字节与总字节，界面用来显示「72.3 MB / 234.8 MB」。
  downloadedBytes?: number;
  totalBytes?: number;
}

export interface MirrorProbeResult {
  prefix: string;
  latencyMs: number;
  bytesPerSec: number;
  ok: boolean;
  fastest?: boolean;
}

export interface DesktopAppInfo {
  appVersion: string;
  packaged: boolean;
  logPath: string;
  dataPath: string;
  icon: string;
  health?: { ok?: boolean; port?: number; python_version?: string };
}

interface RenpyBridge {
  sidecar: () => Promise<unknown>;
  sidecarPort: number;
  sidecarToken?: string;
  appInfo: () => Promise<DesktopAppInfo>;
  changelog: () => Promise<string>;
  /** 在应用内打开运行日志窗口。 */
  openLogs: () => Promise<void>;
  /** 重启应用；语言 / 代理 / 字体等「重启后生效」的设置需要它。 */
  relaunch: () => Promise<void>;
  updater: {
    state: () => Promise<DesktopUpdateState>;
    check: () => Promise<DesktopUpdateState>;
    download: () => Promise<DesktopUpdateState>;
    cancel: () => Promise<DesktopUpdateState>;
    install: () => Promise<unknown>;
    onState: (callback: (state: DesktopUpdateState) => void) => () => void;
  };
  /** 打开日志或更新窗口；welcome 是旧日志入口的兼容别名。 */
  openShell: (kind: 'logs' | 'welcome' | 'update') => Promise<void>;
  /** 关闭当前窗口；主窗口会先弹出退出确认 */
  close: () => void;
  /** 未保存修改已在页面内确认放弃时关闭主窗口，不再弹退出确认 */
  closeConfirmed: () => void;
  /** 将已生效的界面语言同步给主进程原生提示。 */
  setLocale?: (locale: 'ZH' | 'EN') => void;
  /** 标题栏、Alt+F4、任务栏关闭统一交给页面内的 Ant 弹窗确认。 */
  onCloseRequested: (callback: () => void) => () => void;
  /** 无边框窗口的窗口控制（标题栏右侧三个按钮） */
  minimize: () => void;
  toggleMaximize: () => void;
  /** 订阅最大化状态变化，返回取消订阅函数 */
  onMaximizeChange: (callback: (maximized: boolean) => void) => () => void;
  /** 双击 .rbox / 启动参数带 .rbox 时收到工程文件路径；返回取消订阅函数 */
  onProjectFileOpen: (callback: (file: string) => void) => () => void;
  /** 目录选择（原生 dialog）与「打开目录」；取消返回 null */
  pickFolder: (defaultPath?: string) => Promise<string | null>;
  pickFile: (options?: FileDialogOptions) => Promise<string | null>;
  /** 主进程读本机图片并转发到 POST /api/agent/upload。 */
  agentUploadByPath: (sessionId: string, path: string) => Promise<{ path: string; name: string; width: number; height: number }>;
  saveFile: (options?: FileDialogOptions) => Promise<string | null>;
  openPath: (target: string) => Promise<boolean>;
  /** 主进程并发测速；空字符串前缀表示直连 */
  probeMirrors: (prefixes: string[]) => Promise<MirrorProbeResult[]>;
  platform: string;
  versions: { electron: string; chrome: string; node: string };
}

declare global {
  interface Window {
    renpy?: RenpyBridge;
  }
}

export {};
