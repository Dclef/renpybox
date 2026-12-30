/**
 * 主窗口 preload。sandbox: true 环境下必须用 CommonJS。
 * 只暴露必要能力，不把 ipcRenderer 本身漏出去。
 */
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('renpy', {
  sidecar: () => ipcRenderer.invoke('sidecar:info'),
  sidecarPort: Number(process.env.RENPYBOX_SIDECAR_PORT || 9712),
  sidecarToken: String(process.env.RENPYBOX_SIDECAR_TOKEN || ''),
  appInfo: () => ipcRenderer.invoke('app:info'),
  changelog: () => ipcRenderer.invoke('app:changelog'),
  openLogs: () => ipcRenderer.invoke('app:open-logs'),
  /** 重启应用（语言 / 代理 / 字体等重启后生效的设置需要用）。 */
  relaunch: () => ipcRenderer.invoke('app:relaunch'),
  updater: {
    state: () => ipcRenderer.invoke('app:update-state'),
    check: () => ipcRenderer.invoke('app:check-update'),
    download: () => ipcRenderer.invoke('app:download-update'),
    cancel: () => ipcRenderer.invoke('app:cancel-update'),
    install: () => ipcRenderer.invoke('app:install-update'),
    onState: (callback) => {
      const handler = (_event, state) => callback(state);
      ipcRenderer.on('app:update-state', handler);
      return () => ipcRenderer.removeListener('app:update-state', handler);
    },
  },
  /** 打开日志 / 更新窗口。 */
  openShell: (kind) => ipcRenderer.invoke('shell:open', kind),
  close: () => ipcRenderer.send('shell:close'),
  /** 未保存修改已在页面内确认放弃时关闭主窗口，不再弹退出确认 */
  closeConfirmed: () => ipcRenderer.send('window:close-confirmed'),
  setLocale: (locale) => ipcRenderer.send('window:set-locale', locale),
  onCloseRequested: (callback) => {
    const handler = () => callback();
    ipcRenderer.on('window:close-requested', handler);
    return () => ipcRenderer.removeListener('window:close-requested', handler);
  },
  /** 无边框窗口的窗口控制（渲染端画在 38px 标题栏右侧） */
  minimize: () => ipcRenderer.send('window:minimize'),
  toggleMaximize: () => ipcRenderer.send('window:toggle-maximize'),
  /** 订阅最大化状态变化，返回取消订阅函数 */
  onMaximizeChange: (callback) => {
    const handler = (_event, maximized) => callback(maximized);
    ipcRenderer.on('window:maximized', handler);
    return () => ipcRenderer.removeListener('window:maximized', handler);
  },
  /*
   * 目录选择与「打开目录」：渲染端没有 fs / dialog，必须走主进程。
   * 原壳用 QFileDialog.getExistingDirectory + webbrowser.open，这里是等价物。
   */
  pickFolder: (defaultPath) => ipcRenderer.invoke('dialog:pick-folder', defaultPath),
  pickFile: (options) => ipcRenderer.invoke('dialog:pick-file', options),
  agentUploadByPath: (sessionId, filePath) => ipcRenderer.invoke('agent:upload-path', { session_id: sessionId, path: filePath }),
  saveFile: (options) => ipcRenderer.invoke('dialog:save-file', options),
  openPath: (target) => ipcRenderer.invoke('shell:open-path', target),
  /** 并发测速更新镜像（主进程代理感知 fetch） */
  probeMirrors: (prefixes) => ipcRenderer.invoke('app:probe-mirrors', prefixes),
  /** 双击 .rbox（或启动参数带 .rbox）时主进程推过来的工程文件路径，返回取消订阅函数 */
  onProjectFileOpen: (callback) => {
    const handler = (_event, file) => callback(file);
    ipcRenderer.on('project-file:open', handler);
    return () => ipcRenderer.removeListener('project-file:open', handler);
  },
  platform: process.platform,
  versions: {
    electron: process.versions.electron,
    chrome: process.versions.chrome,
    node: process.versions.node,
  },
});
