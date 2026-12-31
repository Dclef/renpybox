/**
 * Ren'Py 游戏创作工作台（Phase 1）：
 * 面向原生 Ren'Py 8 工程的三栏创作环境 —— 脚本树与实时 Label 大纲、角色与素材库、
 * 带行号与快速片段插入的剧本编辑器、官方 Lint 诊断定位以及一键试玩（含 --warp 跳转）。
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type UIEvent,
} from 'react';
import {
  Button,
  Checkbox,
  Input,
  Modal,
  Segmented,
  Select,
  Spin,
  Tag,
  Tooltip,
} from 'antd';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Eye,
  FileCode2,
  FilePlus2,
  FolderOpen,
  FolderPlus,
  GitBranch,
  Image as ImageIcon,
  MessageSquareText,
  Music,
  Package,
  Play,
  Plus,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Type as TypeIcon,
  UserPlus,
  Wand2,
  Waypoints,
} from 'lucide-react';

import * as api from '../api';
import { ApiError, blueprintAssetUrl } from '../api';
import { useT, type TextKey } from '../i18n';
import type { PageKey } from '../nav';
import {
  buildSnippet,
  computeStagePreviewState,
  findActiveLabelAtLine,
  formatFileSize,
  insertAtRange,
  lineNumberAtOffset,
  lineOffsetForLineNumber,
  normalizeLintFilePath,
  parseLabelsFromText,
  type StudioSnippetKind,
  type StudioSnippetOptions,
} from '../studioView.mjs';
import type {
  SdkLintResponse,
  StudioAiMode,
  StudioAssetItem,
  StudioCharacter,
  StudioOverview,
} from '../types';
import type { AppState } from '../useAppState';
import { StagePreviewPanel } from './studio/StagePreviewPanel';
import { StudioAiModal, StudioExportModal } from './studio/StudioModals';

type LeftTab = 'scripts' | 'characters' | 'assets';
type AssetCategory = 'images' | 'audio' | 'fonts';
type ScriptTemplate = 'chapter' | 'characters' | 'blank';

const RESOLUTION_PRESETS = [
  { label: '1920 × 1080 (Full HD)', value: '1920x1080', width: 1920, height: 1080 },
  { label: '1280 × 720 (HD)', value: '1280x720', width: 1280, height: 720 },
  { label: '1600 × 900 (HD+)', value: '1600x900', width: 1600, height: 900 },
] as const;

const PROTECTED_SCRIPTS = new Set(['script.rpy', 'options.rpy']);

const ASSET_PICKER_FILTERS: Record<AssetCategory, { name: string; extensions: string[] }[]> = {
  images: [{ name: 'Images', extensions: ['png', 'jpg', 'jpeg', 'webp', 'avif', 'gif'] }],
  audio: [{ name: 'Audio', extensions: ['ogg', 'mp3', 'wav', 'opus', 'flac'] }],
  fonts: [{ name: 'Fonts', extensions: ['ttf', 'otf', 'ttc', 'woff', 'woff2'] }],
};

function formatMessage(template: string, vars: Record<string, string | number>): string {
  return Object.entries(vars).reduce(
    (acc, [key, value]) => acc.replaceAll(`{${key}}`, String(value)),
    template,
  );
}

export function StudioPage(props: {
  state: AppState;
  onDirtyChange?: (dirty: boolean) => void;
  onNavigate?: (page: PageKey) => void;
}) {
  const { state, onDirtyChange, onNavigate } = props;
  const t = useT();
  const tf = useCallback(
    (key: TextKey, vars: Record<string, string | number>) => formatMessage(t(key), vars),
    [t],
  );

  // 总览数据
  const [overview, setOverview] = useState<StudioOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [leftTab, setLeftTab] = useState<LeftTab>('scripts');
  const [assetCategory, setAssetCategory] = useState<AssetCategory>('images');

  // 编辑器状态
  const [selectedPath, setSelectedPath] = useState('');
  const [scriptContent, setScriptContent] = useState('');
  const [savedContent, setSavedContent] = useState('');
  const [scriptMtime, setScriptMtime] = useState<number | null>(null);
  const [scriptLoading, setScriptLoading] = useState(false);
  const [savingScript, setSavingScript] = useState(false);
  const [conflictDetail, setConflictDetail] = useState('');
  const [cursorLine, setCursorLine] = useState(1);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const gutterRef = useRef<HTMLDivElement | null>(null);
  const pendingJumpLineRef = useRef<number | null>(null);
  const selectedPathRef = useRef(selectedPath);
  selectedPathRef.current = selectedPath;
  const scriptContentRef = useRef(scriptContent);
  scriptContentRef.current = scriptContent;
  const { pushToast, reloadProject, reloadSettings, setProjectPath, subscribe } = state;

  // Lint & 试玩状态
  const [launching, setLaunching] = useState(false);
  const [lintRunning, setLintRunning] = useState(false);
  const [lintResult, setLintResult] = useState<SdkLintResponse | null>(null);
  const [lintExpanded, setLintExpanded] = useState(true);
  const [showRawLint, setShowRawLint] = useState(false);

  // 新建工程弹窗
  const [scaffoldOpen, setScaffoldOpen] = useState(false);
  const [scaffoldDir, setScaffoldDir] = useState('');
  const [scaffoldTitle, setScaffoldTitle] = useState('');
  const [scaffoldRes, setScaffoldRes] = useState('1920x1080');
  const [scaffoldLang, setScaffoldLang] = useState('chinese');
  const [scaffoldAccent, setScaffoldAccent] = useState('#6ea8fe');
  const [scaffoldBusy, setScaffoldBusy] = useState(false);

  // SDK 配置弹窗
  const [sdkModalOpen, setSdkModalOpen] = useState(false);
  const [sdkInput, setSdkInput] = useState('');
  const [sdkBusy, setSdkBusy] = useState(false);

  // 新建脚本弹窗
  const [newScriptOpen, setNewScriptOpen] = useState(false);
  const [newScriptPath, setNewScriptPath] = useState('');
  const [newScriptTemplate, setNewScriptTemplate] = useState<ScriptTemplate>('chapter');
  const [newScriptLabel, setNewScriptLabel] = useState('');
  const [newScriptBusy, setNewScriptBusy] = useState(false);

  // 新增角色弹窗
  const [charModalOpen, setCharModalOpen] = useState(false);
  const [charVar, setCharVar] = useState('');
  const [charName, setCharName] = useState('');
  const [charColor, setCharColor] = useState('#6ea8fe');
  const [charImage, setCharImage] = useState('');
  const [charBusy, setCharBusy] = useState(false);

  // 导入素材弹窗
  const [assetModalOpen, setAssetModalOpen] = useState(false);
  const [assetSource, setAssetSource] = useState('');
  const [assetTargetName, setAssetTargetName] = useState('');
  const [assetOverwrite, setAssetOverwrite] = useState(false);
  const [assetBusy, setAssetBusy] = useState(false);

  // 确认弹窗（切文件丢弃改动 / 删除脚本）
  const [pendingSwitch, setPendingSwitch] = useState<{ path: string; line?: number } | null>(null);
  const [pendingDeletePath, setPendingDeletePath] = useState<string | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  // Phase 2：实时舞台预览、AI 编剧与多语言/打包弹窗
  const [showStage, setShowStage] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1180 : true,
  );
  const [aiModalOpen, setAiModalOpen] = useState(false);
  const [aiInitialMode, setAiInitialMode] = useState<StudioAiMode>('continue');
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [selectionRange, setSelectionRange] = useState<{ start: number; end: number }>({
    start: 0,
    end: 0,
  });

  const isDirty = Boolean(selectedPath) && scriptContent !== savedContent;
  useEffect(() => {
    onDirtyChange?.(isDirty);
    return () => {
      onDirtyChange?.(false);
    };
  }, [isDirty, onDirtyChange]);

  const liveLabels = useMemo(() => parseLabelsFromText(scriptContent), [scriptContent]);
  const activeLabel = useMemo(
    () => findActiveLabelAtLine(liveLabels, cursorLine),
    [liveLabels, cursorLine],
  );
  const totalLines = useMemo(() => Math.max(1, scriptContent.split('\n').length), [scriptContent]);
  const lineNumbers = useMemo(
    () => Array.from({ length: totalLines }, (_, idx) => idx + 1),
    [totalLines],
  );
  const selectedSnippet = useMemo(() => {
    const { start, end } = selectionRange;
    if (end <= start) return '';
    return scriptContent.slice(start, end);
  }, [scriptContent, selectionRange]);
  const stagePreview = useMemo(
    () => computeStagePreviewState(scriptContent, cursorLine, overview?.characters ?? [], overview?.assets ?? null),
    [scriptContent, cursorLine, overview?.characters, overview?.assets],
  );
  const defaultSpriteTag = useMemo(() => {
    const charImg = overview?.characters?.find((c) => c.image)?.image;
    if (charImg) return charImg;
    const nonBgImg = overview?.assets?.images?.find(
      (img) => img.tag && !img.tag.startsWith('bg'),
    );
    return nonBgImg?.tag || overview?.characters?.[0]?.var || 'character';
  }, [overview?.assets?.images, overview?.characters]);

  const jumpToLine = useCallback((line: number, contentOverride?: string) => {
    const el = textareaRef.current;
    const source = contentOverride ?? scriptContentRef.current;
    const { start, end } = lineOffsetForLineNumber(source, line);
    setCursorLine(Math.max(1, line));
    if (!el) return;
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(start, end);
      const computedLineHeight = parseFloat(window.getComputedStyle(el).lineHeight) || 21.45;
      const targetTop = Math.max(0, (line - 4) * computedLineHeight);
      el.scrollTop = targetTop;
      if (gutterRef.current) gutterRef.current.scrollTop = targetTop;
    });
  }, []);

  const loadScript = useCallback(async (relPath: string, jumpLine?: number) => {
    setScriptLoading(true);
    setConflictDetail('');
    if (jumpLine) pendingJumpLineRef.current = jumpLine;
    try {
      const detail = await api.readStudioScript(relPath);
      setSelectedPath(detail.path);
      setScriptContent(detail.content);
      setSavedContent(detail.content);
      setScriptMtime(detail.mtime);
      const targetLine = pendingJumpLineRef.current ?? 1;
      pendingJumpLineRef.current = null;
      jumpToLine(targetLine, detail.content);
    } catch (err) {
      pendingJumpLineRef.current = null;
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setScriptLoading(false);
    }
  }, [jumpToLine, pushToast]);

  const loadOverview = useCallback(async (options?: { selectScript?: string; silent?: boolean }) => {
    if (!options?.silent) setLoading(true);
    try {
      const data = await api.getStudioOverview();
      setOverview(data);
      setSdkInput(data.sdk_path || data.sdk.sdk_root || '');
      if (!data.bound) {
        setSelectedPath('');
        setScriptContent('');
        setSavedContent('');
        setScriptMtime(null);
        setConflictDetail('');
        return;
      }
      const scripts = data.scripts;
      const preferred = options?.selectScript ?? selectedPathRef.current;
      const stillExists = preferred && scripts.some((item) => item.path === preferred);
      if (options?.selectScript && stillExists) {
        await loadScript(options.selectScript);
      } else if (!stillExists && scripts.length > 0) {
        await loadScript(scripts[0].path);
      } else if (scripts.length === 0) {
        setSelectedPath('');
        setScriptContent('');
        setSavedContent('');
        setScriptMtime(null);
      }
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      if (!options?.silent) setLoading(false);
    }
  }, [loadScript, pushToast]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview, state.project?.renpy_project_path]);

  useEffect(() => {
    return subscribe((event) => {
      if (event.event === 'PROJECT_CHANGED') {
        void loadOverview({ silent: true });
      }
    });
  }, [loadOverview, subscribe]);

  const requestOpenScript = useCallback((relPath: string, line?: number) => {
    if (relPath === selectedPath) {
      if (line) jumpToLine(line);
      return;
    }
    if (isDirty) {
      setPendingSwitch({ path: relPath, line });
      return;
    }
    void loadScript(relPath, line);
  }, [isDirty, jumpToLine, loadScript, selectedPath]);

  const handleSaveScript = useCallback(async (forceOverwrite = false): Promise<boolean> => {
    if (!selectedPath) return true;
    setSavingScript(true);
    setConflictDetail('');
    try {
      const saved = await api.saveStudioScript({
        path: selectedPath,
        content: scriptContent,
        expected_mtime: forceOverwrite ? null : scriptMtime,
      });
      setSavedContent(scriptContent);
      setScriptMtime(saved.mtime);
      pushToast('success', tf('studio_saved', { path: saved.path }));
      // 同步刷新左侧脚本大纲与角色列表（静默）
      const nextOverview = await api.getStudioOverview();
      setOverview(nextOverview);
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflictDetail(err.message || t('studio_conflict_hint'));
      } else {
        pushToast('error', String(err instanceof Error ? err.message : err));
      }
      return false;
    } finally {
      setSavingScript(false);
    }
  }, [pushToast, scriptContent, scriptMtime, selectedPath, t, tf]);

  const insertSnippetIntoEditor = useCallback((snippet: string) => {
    if (!selectedPath || !snippet) return;
    const el = textareaRef.current;
    const start = el ? el.selectionStart : scriptContent.length;
    const end = el ? el.selectionEnd : scriptContent.length;
    const next = insertAtRange(scriptContent, start, end, snippet);
    setScriptContent(next.content);
    setCursorLine(lineNumberAtOffset(next.content, next.selectionStart));
    requestAnimationFrame(() => {
      if (!textareaRef.current) return;
      textareaRef.current.focus();
      textareaRef.current.setSelectionRange(next.selectionStart, next.selectionEnd);
    });
  }, [scriptContent, selectedPath]);

  const handleInsertKind = useCallback((kind: StudioSnippetKind, opts?: StudioSnippetOptions) => {
    const speaker = kind === 'dialogue'
      ? (opts?.speaker ?? overview?.characters?.[0]?.var ?? '')
      : opts?.speaker;
    const snippet = buildSnippet(kind, { ...opts, speaker });
    insertSnippetIntoEditor(snippet);
  }, [insertSnippetIntoEditor, overview?.characters]);

  const handleEditorKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      if (!savingScript) void handleSaveScript(false);
      return;
    }
    if (event.key === 'Tab') {
      event.preventDefault();
      const el = event.currentTarget;
      const start = el.selectionStart;
      const end = el.selectionEnd;
      const next = `${scriptContent.slice(0, start)}    ${scriptContent.slice(end)}`;
      setScriptContent(next);
      requestAnimationFrame(() => {
        el.setSelectionRange(start + 4, start + 4);
      });
    }
  };

  const handleEditorScroll = (event: UIEvent<HTMLTextAreaElement>) => {
    if (gutterRef.current) {
      gutterRef.current.scrollTop = event.currentTarget.scrollTop;
    }
  };

  const syncCursorLine = () => {
    const el = textareaRef.current;
    if (!el) return;
    setCursorLine(lineNumberAtOffset(el.value, el.selectionStart));
    setSelectionRange({ start: el.selectionStart, end: el.selectionEnd });
  };

  const openAiModal = (mode: StudioAiMode) => {
    const el = textareaRef.current;
    if (el) {
      setSelectionRange({ start: el.selectionStart, end: el.selectionEnd });
      setCursorLine(lineNumberAtOffset(el.value, el.selectionStart));
    }
    setAiInitialMode(mode);
    setAiModalOpen(true);
  };

  const handleApplyReplaceSelection = (code: string) => {
    if (!code) return;
    const { start, end } = selectionRange;
    if (end > start) {
      const next = `${scriptContent.slice(0, start)}${code}${scriptContent.slice(end)}`;
      setScriptContent(next);
      const caret = start + code.length;
      setCursorLine(lineNumberAtOffset(next, caret));
      setSelectionRange({ start: caret, end: caret });
      requestAnimationFrame(() => {
        textareaRef.current?.focus();
        textareaRef.current?.setSelectionRange(caret, caret);
      });
    } else {
      insertSnippetIntoEditor(code);
    }
  };

  const handleApplyReplaceAll = (code: string) => {
    if (!code) return;
    const normalized = code.endsWith('\n') ? code : `${code}\n`;
    setScriptContent(normalized);
    setCursorLine(1);
    setSelectionRange({ start: 0, end: 0 });
  };

  // ---------- 启动试玩 / 跳转试玩 / Lint ----------
  const ensureSavedBeforeRun = useCallback(async (): Promise<boolean> => {
    if (!isDirty) return true;
    return handleSaveScript(false);
  }, [handleSaveScript, isDirty]);

  const handleLaunch = async (warpTarget?: string) => {
    if (!(await ensureSavedBeforeRun())) return;
    setLaunching(true);
    try {
      const res = await api.launchSdkProject({
        prefer_sdk: true,
        warp: warpTarget || '',
      });
      pushToast('success', tf('studio_play_launched', { pid: res.pid }));
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
      if (err instanceof ApiError && err.status === 409) {
        setSdkModalOpen(true);
      }
    } finally {
      setLaunching(false);
    }
  };

  const handleRunLint = async () => {
    if (!(await ensureSavedBeforeRun())) return;
    setLintRunning(true);
    try {
      const res = await api.runSdkLint({ prefer_sdk: false });
      setLintResult(res);
      setLintExpanded(true);
      setShowRawLint(false);
      if (res.ok && res.issue_count === 0) {
        pushToast('success', t('studio_lint_pass'));
      } else if (res.error) {
        pushToast('error', res.error);
      } else {
        pushToast('warning', tf('studio_lint_issues_count', { count: res.issue_count }));
      }
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setLintRunning(false);
    }
  };

  // ---------- 打开已有工程 / 新建工程 ----------
  const handleOpenExistingProject = async () => {
    if (window.renpy?.pickFolder) {
      const folder = await window.renpy.pickFolder();
      if (!folder) return;
      await setProjectPath(folder);
      await loadOverview();
    } else {
      onNavigate?.('project');
    }
  };

  const handleCreateScaffold = async () => {
    const dir = scaffoldDir.trim();
    const title = scaffoldTitle.trim();
    if (!dir || !title) return;
    const preset = RESOLUTION_PRESETS.find((item) => item.value === scaffoldRes) ?? RESOLUTION_PRESETS[0];
    setScaffoldBusy(true);
    try {
      await api.createStudioProject({
        target_dir: dir,
        title,
        language: scaffoldLang.trim() || 'chinese',
        width: preset.width,
        height: preset.height,
        accent_color: /^#[0-9a-fA-F]{6}$/.test(scaffoldAccent) ? scaffoldAccent : '#6ea8fe',
        bind_project: true,
      });
      setScaffoldOpen(false);
      setScaffoldDir('');
      setScaffoldTitle('');
      pushToast('success', tf('studio_scaffold_created', { title }));
      await reloadProject();
      await loadOverview({ selectScript: 'script.rpy' });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setScaffoldBusy(false);
    }
  };

  // ---------- SDK 检测与保存 ----------
  const handleAutoDetectSdk = async () => {
    setSdkBusy(true);
    try {
      const res = await api.detectSdk({ save_to_config: true });
      if (res.found && res.sdk.valid) {
        setSdkInput(res.sdk.sdk_root);
        pushToast('success', tf('studio_sdk_found', { version: res.sdk.version || 'Ren\'Py' }));
        await reloadSettings();
        await loadOverview({ silent: true });
      } else {
        pushToast('warning', t('studio_sdk_not_found'));
      }
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setSdkBusy(false);
    }
  };

  const handleVerifySaveSdk = async () => {
    setSdkBusy(true);
    try {
      const res = await api.detectSdk({ sdk_path: sdkInput.trim(), save_to_config: true });
      if (res.ok && res.sdk.valid) {
        setSdkModalOpen(false);
        pushToast('success', t('studio_sdk_saved'));
        await reloadSettings();
        await loadOverview({ silent: true });
      } else {
        const msg = res.sdk.errors.join('；') || t('studio_sdk_not_found');
        pushToast('error', msg);
      }
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setSdkBusy(false);
    }
  };

  // ---------- 脚本增删 ----------
  const handleCreateScript = async () => {
    const path = newScriptPath.trim();
    if (!path) return;
    setNewScriptBusy(true);
    try {
      const created = await api.createStudioScript({
        path,
        template: newScriptTemplate,
        label_name: newScriptLabel.trim(),
      });
      setNewScriptOpen(false);
      setNewScriptPath('');
      setNewScriptLabel('');
      pushToast('success', tf('studio_script_created', { path: created.path }));
      await loadOverview({ selectScript: created.path, silent: true });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setNewScriptBusy(false);
    }
  };

  const handleConfirmDeleteScript = async () => {
    if (!pendingDeletePath) return;
    const target = pendingDeletePath;
    setDeleteBusy(true);
    try {
      await api.deleteStudioScript(target);
      setPendingDeletePath(null);
      pushToast('success', tf('studio_script_deleted', { path: target }));
      if (selectedPath === target) {
        setSelectedPath('');
        setScriptContent('');
        setSavedContent('');
      }
      await loadOverview({ silent: true });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setDeleteBusy(false);
    }
  };

  // ---------- 角色维护 ----------
  const handleSaveCharacter = async () => {
    if (!charVar.trim() || !charName.trim()) return;
    setCharBusy(true);
    try {
      const res = await api.upsertStudioCharacter({
        var_name: charVar.trim(),
        display_name: charName.trim(),
        color: /^#[0-9a-fA-F]{6}$/.test(charColor) ? charColor : '#6ea8fe',
        image_tag: charImage.trim(),
      });
      setCharModalOpen(false);
      setCharVar('');
      setCharName('');
      setCharImage('');
      pushToast(
        'success',
        tf('studio_character_saved', { name: res.character.name, var: res.character.var }),
      );
      await loadOverview({ silent: true });
      if (selectedPath === res.file && !isDirty) {
        await loadScript(res.file);
      }
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setCharBusy(false);
    }
  };

  // ---------- 素材导入 ----------
  const handleImportAsset = async () => {
    if (!assetSource.trim()) return;
    setAssetBusy(true);
    try {
      const res = await api.importStudioAsset({
        source_path: assetSource.trim(),
        category: assetCategory,
        target_name: assetTargetName.trim(),
        overwrite: assetOverwrite,
      });
      setAssetModalOpen(false);
      setAssetSource('');
      setAssetTargetName('');
      setAssetOverwrite(false);
      pushToast('success', tf('studio_asset_imported', { path: res.path }));
      await loadOverview({ silent: true });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setAssetBusy(false);
    }
  };

  const handleClickAsset = (item: StudioAssetItem, category: AssetCategory) => {
    if (category === 'images') {
      const tag = item.tag || item.name.replace(/\.[^.]+$/, '');
      if (tag.startsWith('bg')) {
        handleInsertKind('scene', { tag });
      } else {
        handleInsertKind('show', { tag });
      }
    } else if (category === 'audio') {
      handleInsertKind('music', { path: item.path });
    } else {
      handleInsertKind('font', { path: item.path });
    }
  };

  const handleClickCharacter = (item: StudioCharacter) => {
    handleInsertKind('dialogue', { speaker: item.var });
  };

  const runtimeReady = Boolean(overview?.sdk.valid || overview?.runtime?.runnable);
  const sdkPillText = overview?.sdk.valid
    ? tf('studio_sdk_ready', { version: overview.sdk.version || 'Ren\'Py' })
    : overview?.runtime?.source === 'game'
      ? t('studio_sdk_game_runtime')
      : t('studio_sdk_unset');

  const warpTarget = selectedPath
    ? `${selectedPath}:${activeLabel ? activeLabel.line : cursorLine}`
    : '';
  const assetItems = overview?.assets?.[assetCategory] ?? [];

  return (
    <div className="rb-studio-page">
      {/* 顶栏 */}
      <header className="rb-studio-header">
        <div className="rb-studio-header-left">
          <h1 className="rb-studio-title">{t('app_studio_page')}</h1>
          {overview?.bound && overview.project ? (
            <Tag>{overview.project.name}</Tag>
          ) : null}
          <button
            type="button"
            className="rb-studio-sdk-pill"
            onClick={() => setSdkModalOpen(true)}
            title={overview?.sdk.sdk_root || t('studio_sdk_modal_title')}
          >
            <span className="rb-studio-sdk-dot" data-ready={runtimeReady ? 'true' : 'false'} />
            <span>{sdkPillText}</span>
          </button>
        </div>

        <div className="rb-studio-actions">
          <Button
            icon={<FolderPlus size={14} />}
            onClick={() => setScaffoldOpen(true)}
          >
            {t('studio_new_project')}
          </Button>

          {overview?.bound ? (
            <>
              <Button
                type="primary"
                icon={<Play size={14} />}
                loading={launching}
                onClick={() => void handleLaunch()}
              >
                {t('studio_play')}
              </Button>
              {selectedPath ? (
                <Tooltip title={tf('studio_play_warp_tip', { target: warpTarget })}>
                  <Button
                    icon={<Sparkles size={14} />}
                    loading={launching}
                    onClick={() => void handleLaunch(warpTarget)}
                  >
                    {t('studio_play_warp')}
                  </Button>
                </Tooltip>
              ) : null}
              <Button
                icon={<ShieldCheck size={14} />}
                loading={lintRunning}
                onClick={() => void handleRunLint()}
              >
                {lintRunning ? t('studio_lint_running') : t('studio_lint')}
              </Button>
              {selectedPath ? (
                <Button
                  icon={<Wand2 size={14} />}
                  onClick={() => openAiModal(selectedSnippet.trim() ? 'polish' : 'continue')}
                >
                  {t('studio_ai_button')}
                </Button>
              ) : null}
              <Button
                icon={<Package size={14} />}
                onClick={() => setExportModalOpen(true)}
              >
                {t('studio_export_button')}
              </Button>
              <Button
                icon={<Eye size={14} />}
                type={showStage ? 'default' : 'dashed'}
                onClick={() => setShowStage((prev) => !prev)}
              >
                {t('studio_stage_toggle')}
              </Button>
              <Button
                icon={<Waypoints size={14} />}
                onClick={() => onNavigate?.('story-blueprint')}
              >
                {t('studio_blueprint_jump')}
              </Button>
              {window.renpy?.openPath && overview.project?.game_dir ? (
                <Tooltip title={t('studio_open_folder')}>
                  <Button
                    icon={<FolderOpen size={14} />}
                    onClick={() => void window.renpy?.openPath(overview.project!.game_dir)}
                  />
                </Tooltip>
              ) : null}
              <Tooltip title={t('studio_refresh')}>
                <Button
                  icon={<RefreshCw size={14} />}
                  onClick={() => void loadOverview()}
                />
              </Tooltip>
            </>
          ) : null}
        </div>
      </header>

      {/* 主区：加载态 / 未绑定引导 / 三栏工作区 */}
      {loading && !overview ? (
        <div className="rb-studio-empty-wrap">
          <Spin />
        </div>
      ) : !overview?.bound ? (
        <div className="rb-studio-empty-wrap">
          <section className="rb-studio-empty-card">
            <div className="rb-studio-empty-icon">
              <Clapperboard size={24} />
            </div>
            <h2>{t('studio_empty_title')}</h2>
            <p>{t('studio_empty_desc')}</p>
            <div className="rb-studio-empty-actions">
              <Button
                type="primary"
                size="middle"
                icon={<FolderPlus size={15} />}
                onClick={() => setScaffoldOpen(true)}
              >
                {t('studio_new_project')}
              </Button>
              <Button
                size="middle"
                icon={<FolderOpen size={15} />}
                onClick={() => void handleOpenExistingProject()}
              >
                {t('studio_open_project')}
              </Button>
            </div>
          </section>
        </div>
      ) : (
        <div className="rb-studio-workspace" data-stage={showStage ? 'true' : 'false'}>
          {/* 左栏：脚本 + 大纲 / 角色 / 素材 */}
          <aside className="rb-studio-sidebar">
            <div className="rb-studio-sidebar-head">
              <Segmented
                block
                size="small"
                value={leftTab}
                onChange={(val) => setLeftTab(val as LeftTab)}
                options={[
                  { label: t('studio_tab_scripts'), value: 'scripts' },
                  { label: t('studio_tab_characters'), value: 'characters' },
                  { label: t('studio_tab_assets'), value: 'assets' },
                ]}
              />

              {leftTab === 'scripts' ? (
                <div className="rb-studio-sidebar-toolbar">
                  <span className="rb-studio-sidebar-count">
                    {overview.scripts.length} .rpy
                  </span>
                  <Button
                    size="small"
                    icon={<FilePlus2 size={13} />}
                    onClick={() => setNewScriptOpen(true)}
                  >
                    {t('studio_new_script')}
                  </Button>
                </div>
              ) : leftTab === 'characters' ? (
                <div className="rb-studio-sidebar-toolbar">
                  <span className="rb-studio-sidebar-count">
                    {overview.characters.length}
                  </span>
                  <Button
                    size="small"
                    icon={<UserPlus size={13} />}
                    onClick={() => setCharModalOpen(true)}
                  >
                    {t('studio_add_character')}
                  </Button>
                </div>
              ) : (
                <>
                  <Segmented
                    block
                    size="small"
                    value={assetCategory}
                    onChange={(val) => setAssetCategory(val as AssetCategory)}
                    options={[
                      {
                        label: `${t('studio_assets_images')} (${overview.assets.images.length})`,
                        value: 'images',
                      },
                      {
                        label: `${t('studio_assets_audio')} (${overview.assets.audio.length})`,
                        value: 'audio',
                      },
                      {
                        label: `${t('studio_assets_fonts')} (${overview.assets.fonts.length})`,
                        value: 'fonts',
                      },
                    ]}
                  />
                  <div className="rb-studio-sidebar-toolbar">
                    <span className="rb-studio-sidebar-count">game/{assetCategory}</span>
                    <Button
                      size="small"
                      icon={<Plus size={13} />}
                      onClick={() => setAssetModalOpen(true)}
                    >
                      {t('studio_import_asset')}
                    </Button>
                  </div>
                </>
              )}
            </div>

            <div className="rb-studio-sidebar-body">
              {leftTab === 'scripts' ? (
                overview.scripts.length === 0 ? (
                  <div className="rb-studio-sidebar-empty">{t('studio_no_script_selected')}</div>
                ) : (
                  overview.scripts.map((script) => {
                    const isCurrent = script.path === selectedPath;
                    const labels = isCurrent ? liveLabels : script.labels;
                    const protectedFile = PROTECTED_SCRIPTS.has(script.path.toLowerCase());
                    return (
                      <div key={script.path} className="rb-studio-script-group">
                        <div
                          className="rb-studio-script-row"
                          data-active={isCurrent ? 'true' : 'false'}
                        >
                          <button
                            type="button"
                            className="rb-studio-script-btn"
                            onClick={() => requestOpenScript(script.path)}
                            title={script.path}
                          >
                            <FileCode2 size={14} style={{ flexShrink: 0 }} />
                            <span className="rb-studio-script-name">{script.path}</span>
                            <span className="rb-studio-script-meta">
                              {isCurrent ? totalLines : script.line_count}
                            </span>
                          </button>
                          {!protectedFile ? (
                            <button
                              type="button"
                              className="rb-studio-icon-btn"
                              aria-label={`${t('studio_delete')} ${script.path}`}
                              onClick={() => setPendingDeletePath(script.path)}
                            >
                              <Trash2 size={13} />
                            </button>
                          ) : null}
                        </div>

                        {labels.length > 0 ? (
                          <div className="rb-studio-label-list">
                            {labels.map((lbl) => {
                              const isActiveLbl = isCurrent && activeLabel?.id === lbl.id && activeLabel?.line === lbl.line;
                              return (
                                <button
                                  key={`${script.path}:${lbl.id}:${lbl.line}`}
                                  type="button"
                                  className="rb-studio-label-btn"
                                  data-active={isActiveLbl ? 'true' : 'false'}
                                  onClick={() => requestOpenScript(script.path, lbl.line)}
                                >
                                  <span className="rb-studio-label-id">{lbl.id}</span>
                                  <span className="rb-studio-label-line">L{lbl.line}</span>
                                </button>
                              );
                            })}
                          </div>
                        ) : null}
                      </div>
                    );
                  })
                )
              ) : leftTab === 'characters' ? (
                overview.characters.length === 0 ? (
                  <div className="rb-studio-sidebar-empty">{t('studio_character_empty')}</div>
                ) : (
                  overview.characters.map((ch) => (
                    <Tooltip key={`${ch.file}:${ch.var}`} title={t('studio_character_insert_tip')} placement="right">
                      <button
                        type="button"
                        className="rb-studio-char-btn"
                        onClick={() => handleClickCharacter(ch)}
                      >
                        <span
                          className="rb-studio-char-swatch"
                          style={{ background: ch.color || 'var(--rb-accent)' }}
                        />
                        <div className="rb-studio-char-info">
                          <span className="rb-studio-char-name">{ch.name}</span>
                          <span className="rb-studio-char-meta">
                            {ch.var}{ch.image ? ` · ${ch.image}` : ''}
                          </span>
                        </div>
                      </button>
                    </Tooltip>
                  ))
                )
              ) : assetItems.length === 0 ? (
                <div className="rb-studio-sidebar-empty">{t('studio_assets_empty')}</div>
              ) : assetCategory === 'images' ? (
                <div className="rb-studio-asset-grid">
                  {assetItems.map((item) => (
                    <Tooltip key={item.path} title={t('studio_asset_insert_tip')} placement="top">
                      <button
                        type="button"
                        className="rb-studio-asset-card"
                        onClick={() => handleClickAsset(item, 'images')}
                      >
                        <img
                          className="rb-studio-asset-thumb"
                          src={blueprintAssetUrl(item.path)}
                          alt={item.name}
                          loading="lazy"
                        />
                        <div className="rb-studio-asset-caption">
                          <span className="rb-studio-asset-name" title={item.name}>{item.name}</span>
                          <span className="rb-studio-asset-sub">
                            {item.tag || formatFileSize(item.size)}
                          </span>
                        </div>
                      </button>
                    </Tooltip>
                  ))}
                </div>
              ) : (
                assetItems.map((item) => (
                  <Tooltip key={item.path} title={t('studio_asset_insert_tip')} placement="right">
                    <button
                      type="button"
                      className="rb-studio-asset-row"
                      onClick={() => handleClickAsset(item, assetCategory)}
                    >
                      {assetCategory === 'audio' ? (
                        <Music size={14} style={{ flexShrink: 0 }} />
                      ) : (
                        <TypeIcon size={14} style={{ flexShrink: 0 }} />
                      )}
                      <span className="rb-studio-script-name" title={item.path}>{item.name}</span>
                      <span className="rb-studio-script-meta">{formatFileSize(item.size)}</span>
                    </button>
                  </Tooltip>
                ))
              )}
            </div>
          </aside>

          {/* 右主栏：脚本编辑器 + Lint 诊断面板 */}
          <section className="rb-studio-main">
            <div className="rb-studio-editor-shell">
              <div className="rb-studio-editor-bar">
                <div className="rb-studio-editor-file">
                  <span className="rb-studio-file-path">
                    {selectedPath ? `game/${selectedPath}` : '—'}
                  </span>
                  {isDirty ? (
                    <Tooltip title={t('studio_unsaved')}>
                      <span className="rb-studio-dirty-dot" />
                    </Tooltip>
                  ) : null}
                  {activeLabel ? (
                    <Tag color="blue" style={{ marginInlineEnd: 0 }}>
                      label {activeLabel.id}
                    </Tag>
                  ) : null}
                </div>

                <div className="rb-studio-editor-controls">
                  {selectedPath ? (
                    <>
                      <Button
                        size="small"
                        onClick={() => void loadScript(selectedPath, cursorLine)}
                        disabled={scriptLoading}
                      >
                        {t('studio_reload')}
                      </Button>
                      <Button
                        type="primary"
                        size="small"
                        icon={<Save size={13} />}
                        loading={savingScript}
                        disabled={!isDirty}
                        onClick={() => void handleSaveScript(false)}
                      >
                        {t('studio_save')} (Ctrl+S)
                      </Button>
                    </>
                  ) : null}
                </div>
              </div>

              {selectedPath ? (
                <div className="rb-studio-snippet-bar">
                  <button
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => handleInsertKind('dialogue')}
                  >
                    <MessageSquareText size={12} />
                    <span>{t('studio_snippet_dialogue')}</span>
                  </button>
                  <button
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => handleInsertKind('menu')}
                  >
                    <GitBranch size={12} />
                    <span>{t('studio_snippet_menu')}</span>
                  </button>
                  <button
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => handleInsertKind('scene')}
                  >
                    <ImageIcon size={12} />
                    <span>{t('studio_snippet_scene')}</span>
                  </button>
                  <button
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => handleInsertKind('show')}
                  >
                    <Sparkles size={12} />
                    <span>{t('studio_snippet_show')}</span>
                  </button>
                  <button
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => handleInsertKind('label')}
                  >
                    <FileCode2 size={12} />
                    <span>{t('studio_snippet_label')}</span>
                  </button>
                  <button
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => handleInsertKind('music')}
                  >
                    <Music size={12} />
                    <span>{t('studio_snippet_music')}</span>
                  </button>
                  <span className="rb-studio-snippet-spacer" />
                  <span className="rb-studio-cursor-meta">
                    {tf('studio_line_col', { line: cursorLine, total: totalLines })}
                  </span>
                </div>
              ) : null}

              {conflictDetail ? (
                <div className="rb-studio-conflict-bar">
                  <span>{conflictDetail}</span>
                  <div className="rb-studio-editor-controls">
                    <Button size="small" onClick={() => void loadScript(selectedPath, cursorLine)}>
                      {t('studio_reload')}
                    </Button>
                    <Button size="small" danger onClick={() => void handleSaveScript(true)}>
                      {t('studio_force_save')}
                    </Button>
                  </div>
                </div>
              ) : null}

              {scriptLoading ? (
                <div className="rb-studio-editor-placeholder">
                  <Spin />
                </div>
              ) : !selectedPath ? (
                <div className="rb-studio-editor-placeholder">
                  {t('studio_no_script_selected')}
                </div>
              ) : (
                <div className="rb-studio-code-wrap">
                  <div ref={gutterRef} className="rb-studio-gutter" aria-hidden="true">
                    {lineNumbers.map((num) => (
                      <div
                        key={num}
                        className="rb-studio-gutter-line"
                        data-current={num === cursorLine ? 'true' : 'false'}
                      >
                        {num}
                      </div>
                    ))}
                  </div>
                  <textarea
                    ref={textareaRef}
                    className="rb-studio-textarea"
                    value={scriptContent}
                    spellCheck={false}
                    autoCapitalize="off"
                    autoCorrect="off"
                    aria-label={selectedPath}
                    onChange={(event) => {
                      setScriptContent(event.target.value);
                      setCursorLine(lineNumberAtOffset(event.target.value, event.target.selectionStart));
                    }}
                    onKeyDown={handleEditorKeyDown}
                    onClick={syncCursorLine}
                    onKeyUp={syncCursorLine}
                    onSelect={syncCursorLine}
                    onScroll={handleEditorScroll}
                  />
                </div>
              )}
            </div>

            {/* 底部 Lint 诊断抽屉 */}
            {lintResult ? (
              <div className="rb-studio-diagnostics">
                <div className="rb-studio-diag-head">
                  <div className="rb-studio-diag-title">
                    {lintResult.ok && lintResult.issue_count === 0 ? (
                      <CheckCircle2 size={15} style={{ color: 'var(--rb-success)' }} />
                    ) : (
                      <ShieldCheck size={15} style={{ color: 'var(--rb-warning)' }} />
                    )}
                    <span>{t('studio_lint_panel_title')}</span>
                    <Tag color={lintResult.ok && lintResult.issue_count === 0 ? 'success' : 'warning'}>
                      {lintResult.ok && lintResult.issue_count === 0
                        ? 'OK'
                        : tf('studio_lint_issues_count', { count: lintResult.issue_count })}
                    </Tag>
                    {lintResult.runtime_source ? (
                      <Tag>{lintResult.runtime_source}</Tag>
                    ) : null}
                  </div>
                  <div className="rb-studio-editor-controls">
                    {lintResult.issues.length > 0 && selectedPath ? (
                      <Button
                        size="small"
                        type="primary"
                        ghost
                        icon={<Wand2 size={12} />}
                        onClick={() => openAiModal('fix_lint')}
                      >
                        {t('studio_ai_fix_lint_btn')}
                      </Button>
                    ) : null}
                    {lintResult.output ? (
                      <Button
                        size="small"
                        type="text"
                        onClick={() => setShowRawLint((prev) => !prev)}
                      >
                        {t('studio_lint_raw_output')}
                      </Button>
                    ) : null}
                    <Button
                      size="small"
                      type="text"
                      icon={lintExpanded ? <ChevronDown size={14} /> : <ChevronUp size={14} />}
                      onClick={() => setLintExpanded((prev) => !prev)}
                    />
                  </div>
                </div>

                {lintExpanded ? (
                  <div className="rb-studio-diag-body">
                    {showRawLint ? (
                      <pre className="rb-studio-diag-raw">{lintResult.output || lintResult.error}</pre>
                    ) : lintResult.error ? (
                      <div className="rb-studio-diag-row">
                        <span className="rb-studio-diag-msg">{lintResult.error}</span>
                      </div>
                    ) : lintResult.issues.length === 0 ? (
                      <div className="rb-studio-diag-row">
                        <span className="rb-studio-diag-msg">{t('studio_lint_no_issues')}</span>
                      </div>
                    ) : (
                      lintResult.issues.map((issue, idx) => {
                        const relPath = normalizeLintFilePath(issue.file);
                        const clickable = Boolean(relPath);
                        return (
                          <button
                            key={`${idx}:${issue.raw}`}
                            type="button"
                            className="rb-studio-diag-row"
                            data-clickable={clickable ? 'true' : 'false'}
                            disabled={!clickable}
                            onClick={() => {
                              if (relPath) {
                                requestOpenScript(relPath, issue.line || 1);
                              }
                            }}
                          >
                            {issue.file ? (
                              <span className="rb-studio-diag-loc">
                                {relPath || issue.file}
                                {issue.line ? `:${issue.line}` : ''}
                              </span>
                            ) : null}
                            <span className="rb-studio-diag-msg">
                              {issue.message || issue.raw}
                            </span>
                          </button>
                        );
                      })
                    )}
                  </div>
                ) : null}
              </div>
            ) : null}
          </section>

          {/* 右栏：实时舞台预览 */}
          {showStage ? (
            <StagePreviewPanel
              stage={stagePreview}
              defaultSpriteTag={defaultSpriteTag}
              onInsertSnippet={insertSnippetIntoEditor}
            />
          ) : null}
        </div>
      )}

      {/* 弹窗 1：新建 Ren'Py 8 工程 */}
      <Modal
        open={scaffoldOpen}
        title={t('studio_scaffold_title')}
        okText={t('studio_scaffold_create')}
        cancelText={t('studio_cancel')}
        confirmLoading={scaffoldBusy}
        okButtonProps={{ disabled: !scaffoldDir.trim() || !scaffoldTitle.trim() }}
        onCancel={() => setScaffoldOpen(false)}
        onOk={() => void handleCreateScaffold()}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-field">
            <label htmlFor="studio-scaffold-dir">{t('studio_scaffold_dir')}</label>
            <div className="rb-studio-field-row">
              <Input
                id="studio-scaffold-dir"
                value={scaffoldDir}
                placeholder={t('studio_scaffold_dir_placeholder')}
                onChange={(e) => setScaffoldDir(e.target.value)}
              />
              {window.renpy?.pickFolder ? (
                <Button
                  onClick={async () => {
                    const picked = await window.renpy?.pickFolder(scaffoldDir || undefined);
                    if (picked) setScaffoldDir(picked);
                  }}
                >
                  {t('studio_sdk_browse')}
                </Button>
              ) : null}
            </div>
          </div>

          <div className="rb-studio-field">
            <label htmlFor="studio-scaffold-title">{t('studio_scaffold_name')}</label>
            <Input
              id="studio-scaffold-title"
              value={scaffoldTitle}
              placeholder={t('studio_scaffold_name_placeholder')}
              onChange={(e) => setScaffoldTitle(e.target.value)}
            />
          </div>

          <div className="rb-studio-field-grid">
            <div className="rb-studio-field">
              <label>{t('studio_scaffold_resolution')}</label>
              <Select
                value={scaffoldRes}
                onChange={setScaffoldRes}
                options={RESOLUTION_PRESETS.map((item) => ({
                  label: item.label,
                  value: item.value,
                }))}
              />
            </div>

            <div className="rb-studio-field">
              <label htmlFor="studio-scaffold-lang">{t('studio_scaffold_language')}</label>
              <Input
                id="studio-scaffold-lang"
                value={scaffoldLang}
                onChange={(e) => setScaffoldLang(e.target.value)}
              />
            </div>
          </div>

          <div className="rb-studio-field">
            <label htmlFor="studio-scaffold-accent">{t('studio_scaffold_accent')}</label>
            <div className="rb-studio-field-row">
              <input
                type="color"
                className="rb-studio-color-input"
                value={/^#[0-9a-fA-F]{6}$/.test(scaffoldAccent) ? scaffoldAccent : '#6ea8fe'}
                onChange={(e) => setScaffoldAccent(e.target.value)}
              />
              <Input
                id="studio-scaffold-accent"
                value={scaffoldAccent}
                onChange={(e) => setScaffoldAccent(e.target.value)}
              />
            </div>
          </div>
        </div>
      </Modal>

      {/* 弹窗 2：Ren'Py SDK 配置与检测 */}
      <Modal
        open={sdkModalOpen}
        title={t('studio_sdk_modal_title')}
        okText={t('studio_sdk_save')}
        cancelText={t('studio_cancel')}
        confirmLoading={sdkBusy}
        onCancel={() => setSdkModalOpen(false)}
        onOk={() => void handleVerifySaveSdk()}
      >
        <div className="rb-studio-form">
          <p style={{ margin: 0, fontSize: 13, color: 'var(--rb-text-secondary)' }}>
            {t('studio_sdk_modal_desc')}
          </p>
          <div className="rb-studio-field">
            <label htmlFor="studio-sdk-path">{t('studio_sdk_path_label')}</label>
            <div className="rb-studio-field-row">
              <Input
                id="studio-sdk-path"
                value={sdkInput}
                placeholder={t('studio_sdk_path_placeholder')}
                onChange={(e) => setSdkInput(e.target.value)}
              />
              {window.renpy?.pickFolder ? (
                <Button
                  onClick={async () => {
                    const picked = await window.renpy?.pickFolder(sdkInput || undefined);
                    if (picked) setSdkInput(picked);
                  }}
                >
                  {t('studio_sdk_browse')}
                </Button>
              ) : null}
            </div>
          </div>

          <div>
            <Button
              icon={<Search size={14} />}
              loading={sdkBusy}
              onClick={() => void handleAutoDetectSdk()}
            >
              {t('studio_sdk_auto_detect')}
            </Button>
          </div>

          {overview?.sdk ? (
            <div className="rb-studio-sdk-meta">
              <div>
                <strong>SDK:</strong>{' '}
                {overview.sdk.valid
                  ? `${overview.sdk.version || 'Ren\'Py'} (${overview.sdk.sdk_root})`
                  : t('studio_sdk_unset')}
              </div>
              {overview.sdk.python_exe ? (
                <div>
                  <strong>Python:</strong> {overview.sdk.python_exe}
                </div>
              ) : null}
              {overview.sdk.errors.length > 0 && !overview.sdk.valid ? (
                <div style={{ color: 'var(--rb-warning)' }}>
                  {overview.sdk.errors.join('；')}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </Modal>

      {/* 弹窗 3：新建脚本 */}
      <Modal
        open={newScriptOpen}
        title={t('studio_new_script_title')}
        okText={t('studio_create')}
        cancelText={t('studio_cancel')}
        confirmLoading={newScriptBusy}
        okButtonProps={{ disabled: !newScriptPath.trim() }}
        onCancel={() => setNewScriptOpen(false)}
        onOk={() => void handleCreateScript()}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-field">
            <label htmlFor="studio-new-script-path">{t('studio_script_path_label')}</label>
            <Input
              id="studio-new-script-path"
              value={newScriptPath}
              placeholder={t('studio_script_path_placeholder')}
              onChange={(e) => setNewScriptPath(e.target.value)}
            />
          </div>
          <div className="rb-studio-field">
            <label>{t('studio_script_template_label')}</label>
            <Select
              value={newScriptTemplate}
              onChange={(val) => setNewScriptTemplate(val as ScriptTemplate)}
              options={[
                { label: t('studio_template_chapter'), value: 'chapter' },
                { label: t('studio_template_characters'), value: 'characters' },
                { label: t('studio_template_blank'), value: 'blank' },
              ]}
            />
          </div>
          {newScriptTemplate === 'chapter' ? (
            <div className="rb-studio-field">
              <label htmlFor="studio-new-script-label">{t('studio_script_label_label')}</label>
              <Input
                id="studio-new-script-label"
                value={newScriptLabel}
                placeholder={t('studio_script_label_placeholder')}
                onChange={(e) => setNewScriptLabel(e.target.value)}
              />
            </div>
          ) : null}
        </div>
      </Modal>

      {/* 弹窗 4：新增角色 */}
      <Modal
        open={charModalOpen}
        title={t('studio_add_character')}
        okText={t('studio_character_save')}
        cancelText={t('studio_cancel')}
        confirmLoading={charBusy}
        okButtonProps={{ disabled: !charVar.trim() || !charName.trim() }}
        onCancel={() => setCharModalOpen(false)}
        onOk={() => void handleSaveCharacter()}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-field-grid">
            <div className="rb-studio-field">
              <label htmlFor="studio-char-var">{t('studio_character_var')}</label>
              <Input
                id="studio-char-var"
                value={charVar}
                placeholder="e.g. alice"
                onChange={(e) => setCharVar(e.target.value)}
              />
            </div>
            <div className="rb-studio-field">
              <label htmlFor="studio-char-name">{t('studio_character_name')}</label>
              <Input
                id="studio-char-name"
                value={charName}
                placeholder="e.g. 爱丽丝"
                onChange={(e) => setCharName(e.target.value)}
              />
            </div>
          </div>

          <div className="rb-studio-field-grid">
            <div className="rb-studio-field">
              <label htmlFor="studio-char-color">{t('studio_character_color')}</label>
              <div className="rb-studio-field-row">
                <input
                  type="color"
                  className="rb-studio-color-input"
                  value={/^#[0-9a-fA-F]{6}$/.test(charColor) ? charColor : '#6ea8fe'}
                  onChange={(e) => setCharColor(e.target.value)}
                />
                <Input
                  id="studio-char-color"
                  value={charColor}
                  onChange={(e) => setCharColor(e.target.value)}
                />
              </div>
            </div>
            <div className="rb-studio-field">
              <label htmlFor="studio-char-image">{t('studio_character_image')}</label>
              <Input
                id="studio-char-image"
                value={charImage}
                placeholder="e.g. alice"
                onChange={(e) => setCharImage(e.target.value)}
              />
            </div>
          </div>
        </div>
      </Modal>

      {/* 弹窗 5：导入素材 */}
      <Modal
        open={assetModalOpen}
        title={tf('studio_import_asset_title', { category: assetCategory })}
        okText={t('studio_import_asset')}
        cancelText={t('studio_cancel')}
        confirmLoading={assetBusy}
        okButtonProps={{ disabled: !assetSource.trim() }}
        onCancel={() => setAssetModalOpen(false)}
        onOk={() => void handleImportAsset()}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-field">
            <label htmlFor="studio-asset-src">{t('studio_import_asset_source')}</label>
            <div className="rb-studio-field-row">
              <Input
                id="studio-asset-src"
                value={assetSource}
                onChange={(e) => setAssetSource(e.target.value)}
              />
              {window.renpy?.pickFile ? (
                <Button
                  onClick={async () => {
                    const picked = await window.renpy?.pickFile({
                      filters: ASSET_PICKER_FILTERS[assetCategory],
                    });
                    if (picked) setAssetSource(picked);
                  }}
                >
                  {t('studio_sdk_browse')}
                </Button>
              ) : null}
            </div>
          </div>

          <div className="rb-studio-field">
            <label htmlFor="studio-asset-name">{t('studio_import_asset_name')}</label>
            <Input
              id="studio-asset-name"
              value={assetTargetName}
              placeholder={assetCategory === 'images' ? 'e.g. bg_room.png' : ''}
              onChange={(e) => setAssetTargetName(e.target.value)}
            />
          </div>

          <Checkbox
            checked={assetOverwrite}
            onChange={(e) => setAssetOverwrite(e.target.checked)}
          >
            {t('studio_import_asset_overwrite')}
          </Checkbox>
        </div>
      </Modal>

      {/* 确认弹窗：切换脚本前存在未保存改动 */}
      <Modal
        open={Boolean(pendingSwitch)}
        title={t('studio_unsaved')}
        okText={t('studio_reload')}
        okButtonProps={{ danger: true }}
        cancelText={t('studio_cancel')}
        onCancel={() => setPendingSwitch(null)}
        onOk={() => {
          const target = pendingSwitch;
          setPendingSwitch(null);
          if (target) void loadScript(target.path, target.line);
        }}
      >
        <p style={{ margin: 0 }}>{t('studio_unsaved_switch_confirm')}</p>
      </Modal>

      {/* 确认弹窗：删除脚本 */}
      <Modal
        open={Boolean(pendingDeletePath)}
        title={t('studio_delete')}
        okText={t('studio_delete')}
        okButtonProps={{ danger: true }}
        cancelText={t('studio_cancel')}
        confirmLoading={deleteBusy}
        onCancel={() => setPendingDeletePath(null)}
        onOk={() => void handleConfirmDeleteScript()}
      >
        <p style={{ margin: 0 }}>
          {pendingDeletePath
            ? tf('studio_delete_script_confirm', { path: pendingDeletePath })
            : ''}
        </p>
      </Modal>

      {/* Phase 2：AI 剧本与分支助手 */}
      <StudioAiModal
        open={aiModalOpen}
        initialMode={aiInitialMode}
        scriptPath={selectedPath}
        scriptContent={scriptContent}
        cursorLine={cursorLine}
        selection={selectedSnippet}
        lintIssues={lintResult?.issues ?? []}
        pushToast={pushToast}
        onClose={() => setAiModalOpen(false)}
        onNavigate={onNavigate}
        onApplyInsert={insertSnippetIntoEditor}
        onApplyReplaceSelection={handleApplyReplaceSelection}
        onApplyReplaceAll={handleApplyReplaceAll}
      />

      {/* Phase 2：多语言本地化（tl/）与分发打包 */}
      <StudioExportModal
        open={exportModalOpen}
        state={state}
        sdkValid={Boolean(overview?.sdk.valid)}
        onClose={() => setExportModalOpen(false)}
        onNavigate={onNavigate}
        onOpenSdkModal={() => setSdkModalOpen(true)}
      />
    </div>
  );
}
