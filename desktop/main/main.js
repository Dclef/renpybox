/**
 * RenpyBox desktop shell —— Electron 主进程。
 *
 * 设计对齐 DeepSeek Harness（@deepseek-ai/dsh-desktop）的壳工程模式：
 *   1. sidecar 探活后才开窗，避免白屏
 *   2. 多 preload 按窗口职责拆分（主窗口 / 壳窗口各一个）
 *   3. sandbox + contextIsolation + 严格 CSP，渲染端拿不到任意能力
 *   4. 轻量壳页（欢迎 / 更新）用 vanilla，不进主 UI bundle
 *
 * 与 DeepSeek 的差异（有意为之）：
 *   - 主 UI 本地加载，不做远程 loadURL（RenpyBox 必须离线可用）
 *   - sidecar 是 Python 而非 Node（Ren'Py 生态依赖）
 */
import { randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chmodSync, mkdirSync, existsSync, readFileSync } from 'node:fs';
import { readFile, stat } from 'node:fs/promises';
import { Sidecar, SIDECAR_PORT, SIDECAR_URL } from './sidecar.js';
import { createLogger } from './logger.js';
import { readLogTail } from './log-reader.js';
import { exportFilename, logRevealTarget, resolveLogFile, writeLogExport } from './log-export.js';
import { createDesktopUpdater, readUpdateMirrors } from './updater.js';
import { probeMirrors } from './mirror-probe.js';
import { createElectronFetch, readProxySettings } from './updater-net.js';
import { createWindowCloseGuard } from './window-close-guard.js';
import { APP_DATA_DIR_NAME, migrateLegacyProfile } from './profile-migration.js';

// electron 是主进程内建模块，ESM 下用 createRequire 取最稳
const require = createRequire(import.meta.url);
const { app, BrowserWindow, Menu, dialog, ipcMain, shell, clipboard, nativeTheme, net, session } = require('electron');

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DESKTOP_ROOT = path.resolve(__dirname, '..');
const RENDERER_DIST = path.join(DESKTOP_ROOT, 'dist', 'index.html');
const SHELL_DIR = path.join(DESKTOP_ROOT, 'shell');

const isDev = !app.isPackaged;
app.setName('RenpyBox');
if (process.platform === 'win32') app.setAppUserModelId('com.dclef.renpybox');
if (!isDev) {
  const profile = app.commandLine.getSwitchValue('user-data-dir');
  const appDataDir = app.getPath('appData');
  const userDataPath = profile ? path.resolve(profile) : path.join(appDataDir, APP_DATA_DIR_NAME);
  if (!profile) migrateLegacyProfile({ appDataDir, logger: message => console.log(message) });
  app.setPath('userData', userDataPath);
}
if (!app.requestSingleInstanceLock()) app.exit(0);
// dev 端口必须与 vite.config.ts 的 WEB_PORT 一致（默认 5173）。
// 脚本会显式传 VITE_DEV_SERVER_URL；直接 `npm run dev` 时靠这个默认值。
const DEV_SERVER_URL = process.env.VITE_DEV_SERVER_URL || 'http://127.0.0.1:5173';

const dataPath = isDev ? path.resolve(DESKTOP_ROOT, '..') : app.getPath('userData');
const logDirectory = path.join(dataPath, 'log');
const iconFile = process.platform === 'win32' ? 'icon.ico' : 'icon.png';
const appIcon = isDev ? path.join(DESKTOP_ROOT, '..', 'resource', iconFile) : path.join(process.resourcesPath, 'renpybox', iconFile);
// 打包版每次启动生成一次性 256-bit 令牌并写入 process.env，供 sidecar 与 preload 共享；
// 开发版优先沿用 dev.mjs 传入的令牌，避免外部网页跨域探测 127.0.0.1:9712。
const sidecarToken = String(process.env.RENPYBOX_SIDECAR_TOKEN || '').trim()
  || (isDev ? '' : randomBytes(32).toString('hex'));
if (sidecarToken) process.env.RENPYBOX_SIDECAR_TOKEN = sidecarToken;
let log;
try {
  mkdirSync(dataPath, { recursive: true });
  log = createLogger(logDirectory);
  log(`启动 RenpyBox ${app.getVersion()}`);
} catch (error) {
  dialog.showErrorBox('RenpyBox 启动失败', `无法写入运行目录：${dataPath}\n\n${error.message || error}`);
  app.exit(1);
  throw error;
}
const backendBin = process.platform === 'win32' ? 'RenpyBoxBackend.exe' : 'RenpyBoxBackend';
const sidecar = new Sidecar({
  onLog: line => line.startsWith('[backend') ? log.debug(line) : log(line),
  backendExecutable: isDev ? undefined : path.join(process.resourcesPath, 'backend', backendBin),
  appRoot: dataPath,
  expectedAppVersion: app.getVersion().split('-')[0],
  allowReuse: isDev,
  authToken: sidecarToken,
});

let mainWindow = null;
let mainWindowCloseGuard = null;
let logWindow = null;
let backendHealth = null;
let quitting = false;
let cleanupDone = false;
let rendererLocale = null;
// 更新请求走「网络代理」设置：主进程以前完全无视这个开关，用户开了代理
// 仍然 fetch failed。这里每次请求前重读 config.json，改完设置无需重启。
const updateFetch = createElectronFetch({
  electron: { session, net },
  proxyFor: () => readProxySettings(path.join(dataPath, 'config.json'), readFileSync),
  log,
});
const updater = createDesktopUpdater({
  packaged: !isDev, version: app.getVersion(), log,
  platform: process.platform,
  arch: process.arch,
  fetchImpl: updateFetch,
  // 下载镜像同理：每次更新前重读 config.json，用户改完设置不用重启。
  // 读出来是 null（没配/配坏）时下载层回退内置默认镜像。
  mirrorsFor: () => readUpdateMirrors(path.join(dataPath, 'config.json'), readFileSync),
  // 代理开启时下载只用原始地址，不再先试镜像。
  proxyEnabledFor: () => readProxySettings(path.join(dataPath, 'config.json'), readFileSync).enabled === true,
  // 安装版把当前 exe 所在目录交给安装器，更新时默认装回原目录（便携解压目录同理）。
  installDir: isDev ? '' : path.dirname(app.getPath('exe')),
  tempDir: path.join(dataPath, 'update'),
  // macOS 直接挂载 DMG 引导拖入应用程序；Linux 赋权可执行并在文件管理器高亮定位新 AppImage；Windows 启动 Inno Setup 安装器。
  ...(process.platform === 'win32' ? {} : {
    launchInstaller: async (filePath) => {
      if (process.platform === 'darwin') {
        const err = await shell.openPath(filePath);
        if (err) throw Object.assign(new Error(err), { kind: 'install' });
        return;
      }
      try { chmodSync(filePath, 0o755); } catch (error) { log.error('[update] chmod AppImage failed', error); }
      shell.showItemInFolder(filePath);
    },
  }),
  broadcast: state => {
    for (const win of BrowserWindow.getAllWindows()) {
      if (!win.isDestroyed()) win.webContents.send('app:update-state', state);
    }
  },
  beforeInstall: async () => { await sidecar.stop(); },
  afterInstallFailure: async () => { if (!quitting) await sidecar.restart(); },
  quit: () => app.quit(),
});
app.on('second-instance', (_event, argv) => {
  if (mainWindow && !mainWindow.isDestroyed()) { if (mainWindow.isMinimized()) mainWindow.restore(); mainWindow.focus(); }
  // 双击 .rbox 而应用已在运行：Windows 会把路径转交给现有实例。
  const file = projectFileFromArgv(argv);
  if (file) sendProjectFileOpen(file);
});

// .rbox 工程文件关联：安装包注册后，双击文件 = 带路径启动 / 转交现有实例。
function projectFileFromArgv(argv) {
  const candidates = (argv || [])
    .map(item => String(item || '').trim())
    .filter(item => item.toLowerCase().endsWith('.rbox') && existsSync(item))
    .map(item => path.resolve(item));
  return candidates.at(-1) || '';
}

function sendProjectFileOpen(file) {
  if (!file) return;
  log(`打开工程文件：${file}`);
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('project-file:open', file);
}

function openExternal(url) {
  try { const parsed = new URL(url); if (['https:', 'http:'].includes(parsed.protocol)) return shell.openExternal(parsed.href); } catch {}
  return Promise.reject(new Error('仅支持打开 HTTP/HTTPS 链接。'));
}

function webPreferences(preloadFile) {
  return {
    preload: path.join(__dirname, preloadFile),
    contextIsolation: true,
    nodeIntegration: false,
    sandbox: true,
    webSecurity: true,
    spellcheck: false,
  };
}

function applyWindowBranding(win) {
  if (process.platform !== 'win32') return;
  // Explorer's taskbar menu uses relaunch metadata, not BrowserWindow.title/icon.
  // Development runs through electron.exe, so include the project path when reopening.
  win.setAppDetails({
    appId: 'com.dclef.renpybox',
    appIconPath: appIcon,
    appIconIndex: 0,
    relaunchDisplayName: 'RenpyBox',
    relaunchCommand: isDev ? `"${process.execPath}" "${DESKTOP_ROOT}"` : `"${process.execPath}"`,
  });
}

async function createMainWindow() {
  const started = Date.now();
  const info = await sidecar.start();
  backendHealth = info;
  log(`后端就绪，耗时 ${Date.now() - started}ms`);

  // 尺寸对齐 AppFluentWindow：默认 1280x800、APP_MIN_WIDTH/HEIGHT = 900/640。
  // frame: false —— 原壳是 qfluentwidgets 的无边框 FluentWindow，标题栏由窗口自己画，
  // 保留系统边框会出现两条标题栏。
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 900,
    minHeight: 640,
    frame: false,
    show: false,
    backgroundColor: '#202020',
    title: 'RenpyBox',
    icon: appIcon,
    webPreferences: webPreferences('preload-main.cjs'),
  });
  const win = mainWindow;
  applyWindowBranding(win);
  mainWindowCloseGuard = createWindowCloseGuard({
    window: win,
    showMessageBox: (owner, options) => dialog.showMessageBox(owner, options),
    requestQuit: () => app.quit(),
    isQuitting: () => quitting || cleanupDone,
    getLocale: () => rendererLocale || app.getLocale(),
    log: error => log.error('窗口关闭保护', error),
  });
  win.on('closed', () => {
    if (mainWindow === win) {
      mainWindow = null;
      mainWindowCloseGuard = null;
    }
    // The guard authorizes user closes. Quit even if a log/update window remains,
    // so before-quit always stops the sidecar after the main window is closed.
    if (!quitting) app.quit();
  });

  // 最大化状态回推给渲染端，标题栏右侧的「最大化 / 还原」图标才能对上。
  const forwardMaximizeState = () => {
    win.webContents.send('window:maximized', win.isMaximized());
  };
  win.on('maximize', forwardMaximizeState);
  win.on('unmaximize', forwardMaximizeState);

  win.once('ready-to-show', () => win.show());
  win.webContents.setWindowOpenHandler(({ url }) => {
    void openExternal(url).catch(error => log.error(error));
    return { action: 'deny' };
  });

  if (isDev) {
    await win.loadURL(DEV_SERVER_URL);
  } else {
    await win.loadFile(RENDERER_DIST);
  }
}

/** 轻量壳窗口：vanilla 页面 + 独立 preload，按 DeepSeek 的做法不背 UI 框架 */
function openShellWindow(kind) {
  const isLogs = kind === 'logs' || kind === 'welcome';
  if (isLogs && logWindow && !logWindow.isDestroyed()) {
    if (logWindow.isMinimized()) logWindow.restore();
    logWindow.show();
    logWindow.focus();
    return logWindow;
  }
  const win = new BrowserWindow({
    width: isLogs ? 900 : 520,
    height: isLogs ? 600 : 400,
    ...(isLogs ? { minWidth: 560, minHeight: 360, parent: mainWindow || undefined, title: '运行日志 — RenpyBox' } : {}),
    resizable: isLogs,
    show: false,
    frame: kind !== 'update',
    backgroundColor: isLogs ? (nativeTheme.shouldUseDarkColors ? '#181818' : '#ffffff') : '#17263d',
    icon: appIcon,
    webPreferences: webPreferences('preload-shell.cjs'),
  });
  applyWindowBranding(win);
  if (isLogs) { logWindow = win; win.on('closed', () => { logWindow = null; }); }
  win.once('ready-to-show', () => win.show());
  win.webContents.setWindowOpenHandler(({ url }) => { void openExternal(url).catch(error => log.error(error)); return { action: 'deny' }; });
  void win.loadFile(path.join(SHELL_DIR, kind === 'update' ? 'update-dialog.html' : 'welcome.html')).catch(error => log.error(error));
  return win;
}
ipcMain.handle('sidecar:info', () => ({
  port: SIDECAR_PORT,
  http: SIDECAR_URL,
  appVersion: app.getVersion(),
  electron: process.versions.electron,
  chrome: process.versions.chrome,
}));
const AGENT_IMAGE_EXTENSIONS = new Set(['png', 'jpg', 'jpeg', 'webp', 'bmp', 'gif']);
ipcMain.handle('agent:upload-path', async (_event, payload = {}) => {
  const sessionId = String(payload?.session_id || '');
  const filePath = String(payload?.path || '');
  if (!/^[A-Za-z0-9_-]{1,64}$/.test(sessionId)) throw new Error('会话编号不合法');
  if (!filePath) throw new Error('缺少文件路径');
  let info;
  try {
    info = await stat(filePath);
  } catch {
    throw new Error('文件不存在');
  }
  if (!info.isFile()) throw new Error('路径不是文件');
  const extension = path.extname(filePath).slice(1).toLowerCase();
  if (!AGENT_IMAGE_EXTENSIONS.has(extension)) throw new Error('不支持的图片格式');
  if (info.size <= 0 || info.size > 20 * 1024 * 1024) throw new Error('图片为空或超过 20MB。');
  const bytes = await readFile(filePath);
  const form = new FormData();
  form.append('session_id', sessionId);
  form.append('file', new Blob([new Uint8Array(bytes)]), path.basename(filePath));
  const response = await fetch(`${SIDECAR_URL}/api/agent/upload`, {
    method: 'POST',
    body: form,
    ...(sidecarToken ? { headers: { 'X-RenpyBox-Token': sidecarToken } } : {}),
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`;
    throw new Error(detail);
  }
  return {
    path: String(body.path || ''),
    name: String(body.name || path.basename(filePath)),
    width: Number(body.width) || 0,
    height: Number(body.height) || 0,
  };
});
ipcMain.handle('app:info', async () => {
  try { backendHealth = await sidecar.probe(); } catch { backendHealth = { ok: false, port: SIDECAR_PORT }; }
  return { appVersion: app.getVersion(), packaged: !isDev, logPath: log.path, dataPath, icon: pathToFileURL(appIcon).href, health: { ...backendHealth, port: SIDECAR_PORT } };
});
ipcMain.handle('app:changelog', () => readFile(isDev ? path.join(DESKTOP_ROOT, '..', 'CHANGELOG.md') : path.join(process.resourcesPath, 'renpybox', 'CHANGELOG.md'), 'utf8'));
ipcMain.handle('app:open-logs', () => { openShellWindow('logs'); });
// 重启应用：语言、代理、字体这些「重启后生效」的设置需要一个直接的重启入口，
// 以前只有「重启并安装」才带重启，改完语言就卡在「提示了但没按钮」。
ipcMain.handle('app:relaunch', () => {
  quitting = true;
  app.relaunch();
  app.exit(0);
});
ipcMain.handle('app:read-logs', (_event, source = 'app') => readLogTail(resolveLogFile(logDirectory, source)));
ipcMain.handle('app:copy-logs', (_event, text) => {
  if (typeof text !== 'string' || text.length > 512 * 1024) throw new Error('日志内容无效');
  clipboard.writeText(text);
});
// 导出日志：优先导出整份日志文件，文件还没生成时退化为导出界面当前显示的内容。
ipcMain.handle('app:export-logs', async (event, payload = {}) => {
  const source = payload?.source === 'desktop' ? 'desktop' : 'app';
  const owner = BrowserWindow.fromWebContents(event.sender) || undefined;
  const { canceled, filePath } = await dialog.showSaveDialog(owner, {
    title: '导出运行日志',
    defaultPath: path.join(app.getPath('documents'), exportFilename(source)),
    filters: [{ name: '日志文件', extensions: ['log', 'txt'] }, { name: '全部文件', extensions: ['*'] }],
  });
  if (canceled || !filePath) return { canceled: true };
  const result = await writeLogExport({ source, logDirectory, destination: filePath, snapshot: payload?.snapshot });
  return { canceled: false, ...result, path: filePath };
});
// 打开日志：文件存在就定位文件，否则打开日志目录，避免「文件不存在」的死路。
ipcMain.handle('app:reveal-logs', async (_event, source = 'app') => {
  const target = await logRevealTarget(logDirectory, source === 'desktop' ? 'desktop' : 'app');
  if (target.kind === 'file') shell.showItemInFolder(target.path);
  else await shell.openPath(target.path);
  return target;
});
ipcMain.handle('app:open-external', (_event, url) => openExternal(url));
ipcMain.handle('app:update-state', () => updater.state());
ipcMain.handle('app:check-update', () => updater.check());
ipcMain.handle('app:download-update', () => updater.download());
ipcMain.handle('app:cancel-update', () => updater.cancel());
ipcMain.handle('app:install-update', () => updater.install());
// 镜像测速走已有代理感知 fetch，渲染层 CSP 不能直连外网
ipcMain.handle('app:probe-mirrors', (_event, prefixes) => probeMirrors(prefixes, { fetchImpl: updateFetch }));

ipcMain.handle('shell:open', (_event, kind) => {
  if (kind === 'logs' || kind === 'welcome' || kind === 'update') openShellWindow(kind);
});

ipcMain.on('shell:close', (event) => {
  BrowserWindow.fromWebContents(event.sender)?.close();
});

// Cache the UI locale while it is healthy, so native recovery stays in that language.
ipcMain.on('window:set-locale', (event, locale) => {
  if (!mainWindow || mainWindow.isDestroyed() || event.sender !== mainWindow.webContents) return;
  if (locale === 'ZH' || locale === 'EN') rendererLocale = locale;
});

// 渲染端已通过退出或放弃修改 Dialog 确认关闭，避免二次弹框。
ipcMain.on('window:close-confirmed', (event) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (!win || win !== mainWindow) return;
  mainWindowCloseGuard?.confirm();
});

// 无边框窗口的控制按钮由渲染端画在 38px 标题栏右侧，这里只做转发。
ipcMain.on('window:minimize', (event) => {
  BrowserWindow.fromWebContents(event.sender)?.minimize();
});

ipcMain.on('window:toggle-maximize', (event) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (!win) return;
  if (win.isMaximized()) win.unmaximize();
  else win.maximize();
});

// 目录选择 / 打开目录。原壳用 QFileDialog.getExistingDirectory + webbrowser.open，
// 渲染端没有 fs 与 dialog，这两件事只能由主进程提供。
ipcMain.handle('dialog:pick-folder', async (event, defaultPath) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const result = await dialog.showOpenDialog(win, {
    properties: ['openDirectory'],
    defaultPath: typeof defaultPath === 'string' && defaultPath ? defaultPath : undefined,
  });
  if (result.canceled || result.filePaths.length === 0) return null;
  return result.filePaths[0];
});

function sanitizeDialogOptions(options) {
  const source = options && typeof options === 'object' ? options : {};
  const defaultPath = typeof source.defaultPath === 'string' && source.defaultPath ? source.defaultPath : undefined;
  const filters = Array.isArray(source.filters)
    ? source.filters
        .filter((item) => item && typeof item.name === 'string' && Array.isArray(item.extensions))
        .map((item) => ({
          name: item.name,
          extensions: item.extensions.filter((ext) => typeof ext === 'string' && /^[a-z0-9]{1,10}$/i.test(ext)),
        }))
        .filter((item) => item.extensions.length > 0)
    : [];
  return { defaultPath, filters: filters.length ? filters : undefined };
}

ipcMain.handle('dialog:pick-file', async (event, options) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const result = await dialog.showOpenDialog(win, {
    properties: ['openFile'],
    ...sanitizeDialogOptions(options),
  });
  if (result.canceled || result.filePaths.length === 0) return null;
  return result.filePaths[0];
});

ipcMain.handle('dialog:save-file', async (event, options) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const result = await dialog.showSaveDialog(win, sanitizeDialogOptions(options));
  if (result.canceled || !result.filePath) return null;
  return result.filePath;
});

ipcMain.handle('shell:open-path', async (_event, target) => {
  if (typeof target !== 'string' || !target) return false;
  return (await shell.openPath(target)) === '';
});

app.whenReady().then(async () => {
  Menu.setApplicationMenu(null);
  try {
    await createMainWindow();
    // 双击 .rbox 启动：路径就在启动参数里，窗口就绪后交给项目设置页确认导入。
    sendProjectFileOpen(projectFileFromArgv(process.argv));
    if (!isDev) setTimeout(() => void updater.check(), 2500).unref();
  } catch (err) {
    log.error('启动失败', err);
    dialog.showErrorBox('RenpyBox 启动失败', `${err.message || err}\n\n日志：${log.path}`);
    await sidecar.stop();
    app.exit(1);
  }

  app.on('activate', () => {
    if (!quitting && BrowserWindow.getAllWindows().length === 0) createMainWindow().catch(error => { log.error(error); dialog.showErrorBox('RenpyBox', error.message); });
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

app.on('before-quit', (event) => {
  if (cleanupDone) return;
  event.preventDefault();
  if (quitting) return;
  quitting = true;
  mainWindowCloseGuard?.beginQuit();
  void sidecar.stop().catch(error => log.error(error)).finally(() => {
    cleanupDone = true;
    mainWindowCloseGuard?.finishQuit();
    app.quit();
  });
});
