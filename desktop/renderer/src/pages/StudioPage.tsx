/**
 * Ren'Py 游戏创作工作台（独立模式 · 蓝图优先 · 可视化积木编剧）：
 *
 * 与「汉化模式」彻底隔离 —— 所有读写、素材预览、剧情蓝图、试玩与 Lint 均只操作
 * `config.studio_project_path`，不会覆盖正在翻译的游戏工程。
 *
 * 默认提供两层零代码可视化工作流：
 * 1. 「剧情蓝图」：全局节点卡片与分支连线画布（支持拖拽排版、新建节点自动连线、双击进入编辑）
 * 2. 「积木编剧」：角色对白、背景、立绘站位、配乐、玩家选项卡片流 + 右侧 16:9 互动舞台翻页预览
 * 右上角保留「代码」视图供进阶用户微调底层原生 Ren'Py 8 `.rpy` 脚本。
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
  Blocks,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clapperboard,
  Code2,
  Eye,
  FileCode2,
  FilePlus2,
  FolderOpen,
  FolderPlus,
  GitBranch,
  Image as ImageIcon,
  LogOut,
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
import { ApiError, studioAssetUrl } from '../api';
import { useT, type TextKey } from '../i18n';
import type { PageKey } from '../nav';
import {
  computeStageFromBlocks,
  connectNodeBlocks,
  createDefaultBlock,
  disconnectEdgeFromBlocks,
  parseScriptToSceneGraph,
  serializeSceneGraphToScript,
  type StudioBlock,
  type StudioSceneGraph,
} from './studio/studioBlocks.mjs';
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
} from './studio/studioView.mjs';
import type {
  SdkLintResponse,
  StudioAiMode,
  StudioAssetItem,
  StudioBlueprintEdge,
  StudioBlueprintNode,
  StudioBlueprintResponse,
  StudioCharacter,
  StudioOverview,
} from '../types';
import type { AppState } from '../useAppState';
import { StagePreviewPanel } from './studio/StagePreviewPanel';
import { StudioBlockEditor } from './studio/StudioBlockEditor';
import { StudioBlueprintCanvas } from './studio/StudioBlueprintCanvas';
import { StudioAiModal, StudioExportModal } from './studio/StudioModals';

type ViewMode = 'blueprint' | 'blocks' | 'code';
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
  onProjectNameChange?: (name: string) => void;
}) {
  const { state, onDirtyChange, onNavigate, onProjectNameChange } = props;
  const t = useT();
  const tf = useCallback(
    (key: TextKey, vars: Record<string, string | number>) => formatMessage(t(key), vars),
    [t],
  );
  const { pushToast, reloadSettings } = state;

  // 独立工程总览与蓝图状态
  const [overview, setOverview] = useState<StudioOverview | null>(null);
  const [blueprint, setBlueprint] = useState<StudioBlueprintResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<ViewMode>('blueprint');
  const [leftTab, setLeftTab] = useState<LeftTab>('scripts');
  const [assetCategory, setAssetCategory] = useState<AssetCategory>('images');

  // 编辑器 & 双向同步积木状态
  const [selectedPath, setSelectedPath] = useState('');
  const [selectedSceneId, setSelectedSceneId] = useState('');
  const [activeBlockIndex, setActiveBlockIndex] = useState(0);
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
  const pendingSceneIdRef = useRef<string | null>(null);
  const selectedPathRef = useRef(selectedPath);
  selectedPathRef.current = selectedPath;
  const scriptContentRef = useRef(scriptContent);
  scriptContentRef.current = scriptContent;

  // 试玩 & Lint
  const [launching, setLaunching] = useState(false);
  const [lintRunning, setLintRunning] = useState(false);
  const [lintResult, setLintResult] = useState<SdkLintResponse | null>(null);
  const [lintExpanded, setLintExpanded] = useState(true);
  const [showRawLint, setShowRawLint] = useState(false);

  // 右侧舞台预览、AI 与多语言/打包弹窗
  const [showStage, setShowStage] = useState(() =>
    typeof window !== 'undefined' ? window.innerWidth >= 1120 : true,
  );
  const [aiModalOpen, setAiModalOpen] = useState(false);
  const [aiInitialMode, setAiInitialMode] = useState<StudioAiMode>('continue');
  const [exportModalOpen, setExportModalOpen] = useState(false);
  const [selectionRange, setSelectionRange] = useState<{ start: number; end: number }>({
    start: 0,
    end: 0,
  });

  // 弹窗：新建工程 / 手动打开工程 / SDK / 新建脚本 / 新增角色 / 导入素材 / 确认弹窗
  const [scaffoldOpen, setScaffoldOpen] = useState(false);
  const [scaffoldDir, setScaffoldDir] = useState('');
  const [scaffoldTitle, setScaffoldTitle] = useState('');
  const [scaffoldRes, setScaffoldRes] = useState('1920x1080');
  const [scaffoldLang, setScaffoldLang] = useState('chinese');
  const [scaffoldAccent, setScaffoldAccent] = useState('#6ea8fe');
  const [scaffoldBusy, setScaffoldBusy] = useState(false);

  const [openProjectModal, setOpenProjectModal] = useState(false);
  const [openProjectInput, setOpenProjectInput] = useState('');
  const [openProjectBusy, setOpenProjectBusy] = useState(false);

  const [sdkModalOpen, setSdkModalOpen] = useState(false);
  const [sdkInput, setSdkInput] = useState('');
  const [sdkBusy, setSdkBusy] = useState(false);

  const [newScriptOpen, setNewScriptOpen] = useState(false);
  const [newScriptPath, setNewScriptPath] = useState('');
  const [newScriptTemplate, setNewScriptTemplate] = useState<ScriptTemplate>('chapter');
  const [newScriptLabel, setNewScriptLabel] = useState('');
  const [newScriptBusy, setNewScriptBusy] = useState(false);

  const [charModalOpen, setCharModalOpen] = useState(false);
  const [charVar, setCharVar] = useState('');
  const [charName, setCharName] = useState('');
  const [charColor, setCharColor] = useState('#6ea8fe');
  const [charImage, setCharImage] = useState('');
  const [charBusy, setCharBusy] = useState(false);

  const [assetModalOpen, setAssetModalOpen] = useState(false);
  const [assetSource, setAssetSource] = useState('');
  const [assetTargetName, setAssetTargetName] = useState('');
  const [assetOverwrite, setAssetOverwrite] = useState(false);
  const [assetBusy, setAssetBusy] = useState(false);

  const [pendingSwitch, setPendingSwitch] = useState<{
    path: string;
    line?: number;
    sceneId?: string;
    targetView?: ViewMode;
  } | null>(null);
  const [pendingProjectAction, setPendingProjectAction] = useState<
    | { kind: 'close' }
    | { kind: 'open'; folder: string }
    | { kind: 'pick' }
    | null
  >(null);
  const [pendingDeletePath, setPendingDeletePath] = useState<string | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  const isDirty = Boolean(selectedPath) && scriptContent !== savedContent;
  useEffect(() => {
    onDirtyChange?.(isDirty);
    return () => {
      onDirtyChange?.(false);
    };
  }, [isDirty, onDirtyChange]);

  useEffect(() => {
    const name = overview?.bound && overview.project ? overview.project.name : '';
    onProjectNameChange?.(name);
    return () => {
      onProjectNameChange?.('');
    };
  }, [onProjectNameChange, overview?.bound, overview?.project]);

  // 解析当前脚本为场景图（供「积木编剧」双向同步）
  const sceneGraph: StudioSceneGraph = useMemo(
    () => parseScriptToSceneGraph(scriptContent),
    [scriptContent],
  );
  const activeScene = useMemo(() => {
    if (sceneGraph.scenes.length === 0) return null;
    return sceneGraph.scenes.find((s) => s.id === selectedSceneId) ?? sceneGraph.scenes[0];
  }, [sceneGraph.scenes, selectedSceneId]);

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

  const allNodeIds = useMemo(() => {
    const set = new Set<string>();
    for (const n of blueprint?.nodes ?? []) set.add(n.id);
    for (const s of sceneGraph.scenes) set.add(s.id);
    return Array.from(set);
  }, [blueprint?.nodes, sceneGraph.scenes]);

  // 右侧 16:9 舞台预览：积木模式下跟随点击/翻页的积木卡片，代码模式下跟随光标行
  const stagePreview = useMemo(() => {
    if (viewMode === 'blocks' && activeScene) {
      const clampedIdx = activeScene.blocks.length === 0
        ? -1
        : Math.max(0, Math.min(activeScene.blocks.length - 1, activeBlockIndex));
      return computeStageFromBlocks(
        activeScene.blocks,
        clampedIdx,
        overview?.characters ?? [],
        overview?.assets ?? null,
        activeScene.id,
      );
    }
    return computeStagePreviewState(
      scriptContent,
      cursorLine,
      overview?.characters ?? [],
      overview?.assets ?? null,
    );
  }, [activeBlockIndex, activeScene, cursorLine, overview?.assets, overview?.characters, scriptContent, viewMode]);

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

  const refreshBlueprint = useCallback(async () => {
    try {
      const bp = await api.getStudioBlueprint();
      setBlueprint(bp);
      setSelectedSceneId((prev) => {
        if (prev && bp.nodes.some((n) => n.id === prev)) return prev;
        return bp.nodes[0]?.id ?? '';
      });
    } catch {
      // 未绑定时忽略
    }
  }, []);

  const loadScript = useCallback(async (relPath: string, options?: { line?: number; sceneId?: string }) => {
    setScriptLoading(true);
    setConflictDetail('');
    if (options?.line) pendingJumpLineRef.current = options.line;
    if (options?.sceneId) pendingSceneIdRef.current = options.sceneId;
    try {
      const detail = await api.readStudioScript(relPath);
      setSelectedPath(detail.path);
      setScriptContent(detail.content);
      setSavedContent(detail.content);
      setScriptMtime(detail.mtime);
      const parsed = parseScriptToSceneGraph(detail.content);
      const wantedScene = pendingSceneIdRef.current;
      pendingSceneIdRef.current = null;
      if (wantedScene && parsed.scenes.some((s) => s.id === wantedScene)) {
        setSelectedSceneId(wantedScene);
        setActiveBlockIndex(0);
      } else if (parsed.scenes.length > 0) {
        setSelectedSceneId(parsed.scenes[0].id);
        setActiveBlockIndex(0);
      }
      const targetLine = pendingJumpLineRef.current ?? 1;
      pendingJumpLineRef.current = null;
      jumpToLine(targetLine, detail.content);
    } catch (err) {
      pendingJumpLineRef.current = null;
      pendingSceneIdRef.current = null;
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setScriptLoading(false);
    }
  }, [jumpToLine, pushToast]);

  const applyOverview = useCallback(async (data: StudioOverview, options?: { selectScript?: string; selectScene?: string }) => {
    setOverview(data);
    setSdkInput(data.sdk_path || data.sdk.sdk_root || '');
    if (!data.bound) {
      setBlueprint(null);
      setSelectedPath('');
      setSelectedSceneId('');
      setScriptContent('');
      setSavedContent('');
      setScriptMtime(null);
      setConflictDetail('');
      return;
    }
    const scripts = data.scripts;
    const preferred = options?.selectScript ?? selectedPathRef.current;
    const stillExists = preferred && scripts.some((item) => item.path === preferred);
    const bpPromise = api.getStudioBlueprint().catch(() => null);

    if (options?.selectScript && stillExists) {
      await loadScript(options.selectScript, { sceneId: options.selectScene });
    } else if (!stillExists && scripts.length > 0) {
      await loadScript(scripts[0].path, { sceneId: options?.selectScene });
    } else if (scripts.length === 0) {
      setSelectedPath('');
      setSelectedSceneId('');
      setScriptContent('');
      setSavedContent('');
      setScriptMtime(null);
    }

    const bp = await bpPromise;
    if (bp) {
      setBlueprint(bp);
      if (options?.selectScene) {
        setSelectedSceneId(options.selectScene);
      } else {
        setSelectedSceneId((prev) => (prev && bp.nodes.some((n) => n.id === prev) ? prev : bp.nodes[0]?.id ?? ''));
      }
    }
  }, [loadScript]);

  const loadOverview = useCallback(async (options?: { selectScript?: string; selectScene?: string; silent?: boolean }) => {
    if (!options?.silent) setLoading(true);
    try {
      const data = await api.getStudioOverview();
      await applyOverview(data, options);
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      if (!options?.silent) setLoading(false);
    }
  }, [applyOverview, pushToast]);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  const requestOpenScript = useCallback((
    relPath: string,
    options?: { line?: number; sceneId?: string; targetView?: ViewMode },
  ) => {
    if (relPath === selectedPath) {
      if (options?.sceneId) {
        setSelectedSceneId(options.sceneId);
        setActiveBlockIndex(0);
      }
      if (options?.line) jumpToLine(options.line);
      if (options?.targetView) setViewMode(options.targetView);
      return;
    }
    if (isDirty) {
      setPendingSwitch({ path: relPath, ...options });
      return;
    }
    void loadScript(relPath, options).then(() => {
      if (options?.targetView) setViewMode(options.targetView);
    });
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
      const [nextOverview, nextBp] = await Promise.all([
        api.getStudioOverview(),
        api.getStudioBlueprint().catch(() => null),
      ]);
      setOverview(nextOverview);
      if (nextBp) setBlueprint(nextBp);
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

  // Ctrl+S 全局保存（可视化积木与代码模式通用）
  useEffect(() => {
    const onGlobalSave = (event: globalThis.KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        if (!selectedPath || !isDirty || savingScript) return;
        event.preventDefault();
        void handleSaveScript(false);
      }
    };
    window.addEventListener('keydown', onGlobalSave);
    return () => window.removeEventListener('keydown', onGlobalSave);
  }, [handleSaveScript, isDirty, savingScript, selectedPath]);

  // ---------- 积木编辑器 ↔ 脚本双向同步 ----------
  const handleChangeSceneBlocks = useCallback((nextBlocks: StudioBlock[], nextActiveIndex?: number) => {
    if (!activeScene) return;
    const updatedGraph: StudioSceneGraph = {
      ...sceneGraph,
      scenes: sceneGraph.scenes.map((scene) =>
        scene.id === activeScene.id ? { ...scene, blocks: nextBlocks } : scene,
      ),
    };
    setScriptContent(serializeSceneGraphToScript(updatedGraph));
    if (typeof nextActiveIndex === 'number') {
      setActiveBlockIndex(Math.max(0, Math.min(nextBlocks.length - 1, nextActiveIndex)));
    }
  }, [activeScene, sceneGraph]);

  const appendBlockToActiveScene = useCallback((block: StudioBlock) => {
    if (!activeScene) return;
    const insertAt = activeScene.blocks.length === 0
      ? 0
      : Math.min(activeScene.blocks.length, Math.max(0, activeBlockIndex + 1));
    const nextBlocks = [...activeScene.blocks];
    nextBlocks.splice(insertAt, 0, block);
    handleChangeSceneBlocks(nextBlocks, insertAt);
  }, [activeBlockIndex, activeScene, handleChangeSceneBlocks]);

  // ---------- 蓝图画布交互：新建节点并可选自动连线 ----------
  const handleCreateBlueprintNode = async (opts: {
    nodeId: string;
    filePath: string;
    connectFrom: string;
    connectKind: 'jump' | 'choice';
    choiceText: string;
  }) => {
    const cleanTargetFile = opts.filePath || selectedPath || 'script.rpy';
    // 先校验全工程是否已存在同名 label（Ren'Py 全局 label 不可重名），避免写坏来源脚本
    const dupNode = blueprint?.nodes.find((n) => n.id === opts.nodeId);
    if (dupNode) {
      pushToast('warning', `节点 ${opts.nodeId} 已存在于 game/${dupNode.file}`);
      return;
    }

    // 先保存当前未保存修改，防止跨文件连线丢失
    if (isDirty) {
      const ok = await handleSaveScript(false);
      if (!ok) return;
    }

    try {
      // 目标文件兜底查重（防止外部新增但蓝图尚未刷新）
      const preDstDetail = await api.readStudioScript(cleanTargetFile);
      const preDstGraph = parseScriptToSceneGraph(preDstDetail.content);
      if (preDstGraph.scenes.some((s) => s.id === opts.nodeId)) {
        pushToast('warning', `节点 ${opts.nodeId} 已存在于 game/${cleanTargetFile}`);
        return;
      }

      // 1. 如需连线，先更新来源节点所在文件（插在末尾 return 之前，确保分支可达）
      if (opts.connectFrom) {
        const srcNode = blueprint?.nodes.find((n) => n.id === opts.connectFrom);
        const srcFile = srcNode?.file || cleanTargetFile;
        const srcDetail = srcFile === selectedPath
          ? { content: scriptContent, mtime: scriptMtime }
          : await api.readStudioScript(srcFile);
        const srcGraph = parseScriptToSceneGraph(srcDetail.content);
        const targetScene = srcGraph.scenes.find((s) => s.id === opts.connectFrom);
        if (targetScene) {
          const nextBlocks = connectNodeBlocks(
            targetScene.blocks,
            opts.nodeId,
            opts.connectKind,
            opts.choiceText,
          );
          const updatedSrc = serializeSceneGraphToScript({
            ...srcGraph,
            scenes: srcGraph.scenes.map((s) =>
              s.id === opts.connectFrom ? { ...s, blocks: nextBlocks } : s,
            ),
          });
          await api.saveStudioScript({ path: srcFile, content: updatedSrc, expected_mtime: null });
        }
      }

      // 2. 在目标文件追加新节点 label（若与来源文件相同，重新读取最新内容）
      const dstDetail = await api.readStudioScript(cleanTargetFile);
      const dstGraph = parseScriptToSceneGraph(dstDetail.content);
      const newScene = {
        id: opts.nodeId,
        params: '',
        line: 1,
        blocks: [
          createDefaultBlock('dialogue', {
            speaker: overview?.characters?.[0]?.var || '',
            text: `这里是「${opts.nodeId}」的新剧情。`,
          }),
          createDefaultBlock('return'),
        ],
        trailingLines: [],
      };
      const updatedDst = serializeSceneGraphToScript({
        ...dstGraph,
        scenes: [...dstGraph.scenes, newScene],
      });
      await api.saveStudioScript({ path: cleanTargetFile, content: updatedDst, expected_mtime: null });

      pushToast('success', tf('studio_bp_node_created', { id: opts.nodeId }));
      await loadOverview({ selectScript: cleanTargetFile, selectScene: opts.nodeId, silent: true });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    }
  };

  // ---------- 蓝图画布连线 / 断线（直接无损写回对应 .rpy 脚本） ----------
  const handleConnectBlueprintNodes = async (opts: {
    from: string;
    to: string;
    kind: 'jump' | 'choice';
    choiceText: string;
  }) => {
    if (!opts.from || !opts.to || opts.from === opts.to) return;
    if (isDirty) {
      const ok = await handleSaveScript(false);
      if (!ok) return;
    }
    const srcNode = blueprint?.nodes.find((n) => n.id === opts.from);
    const srcFile = srcNode?.file || selectedPath || 'script.rpy';
    try {
      const detail = await api.readStudioScript(srcFile);
      const srcGraph = parseScriptToSceneGraph(detail.content);
      const targetScene = srcGraph.scenes.find((s) => s.id === opts.from);
      if (!targetScene) {
        pushToast('warning', `未在 game/${srcFile} 中找到节点 ${opts.from}`);
        return;
      }
      const nextBlocks = connectNodeBlocks(targetScene.blocks, opts.to, opts.kind, opts.choiceText);
      const updated = serializeSceneGraphToScript({
        ...srcGraph,
        scenes: srcGraph.scenes.map((s) => (s.id === opts.from ? { ...s, blocks: nextBlocks } : s)),
      });
      const saved = await api.saveStudioScript({ path: srcFile, content: updated, expected_mtime: null });
      if (srcFile === selectedPath) {
        setScriptContent(updated);
        setSavedContent(updated);
        setScriptMtime(saved.mtime);
      }
      pushToast('success', tf('studio_bp_wire_connected', { from: opts.from, to: opts.to }));
      await loadOverview({ silent: true });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    }
  };

  const handleDisconnectBlueprintEdge = async (edge: StudioBlueprintEdge) => {
    if (isDirty) {
      const ok = await handleSaveScript(false);
      if (!ok) return;
    }
    const srcNode = blueprint?.nodes.find((n) => n.id === edge.from);
    const srcFile = srcNode?.file || selectedPath || 'script.rpy';
    try {
      const detail = await api.readStudioScript(srcFile);
      const srcGraph = parseScriptToSceneGraph(detail.content);
      const targetScene = srcGraph.scenes.find((s) => s.id === edge.from);
      if (!targetScene) return;
      const { blocks: nextBlocks, removed } = disconnectEdgeFromBlocks(targetScene.blocks, edge);
      if (!removed) {
        pushToast('warning', t('studio_bp_wire_disconnect_miss'));
        return;
      }
      const updated = serializeSceneGraphToScript({
        ...srcGraph,
        scenes: srcGraph.scenes.map((s) => (s.id === edge.from ? { ...s, blocks: nextBlocks } : s)),
      });
      const saved = await api.saveStudioScript({ path: srcFile, content: updated, expected_mtime: null });
      if (srcFile === selectedPath) {
        setScriptContent(updated);
        setSavedContent(updated);
        setScriptMtime(saved.mtime);
      }
      pushToast('success', tf('studio_bp_wire_disconnected', { from: edge.from, to: edge.to }));
      await loadOverview({ silent: true });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    }
  };

  // ---------- 代码编辑器插入 / 快捷键 ----------
  const insertSnippetIntoEditor = useCallback((snippet: string) => {
    if (!selectedPath || !snippet) return;
    if (viewMode === 'blocks' && activeScene) {
      const parsed = parseScriptToSceneGraph(`label ${activeScene.id}:\n${snippet.split('\n').map((l) => `    ${l}`).join('\n')}\n`);
      const parsedBlocks = parsed.scenes[0]?.blocks ?? [];
      if (parsedBlocks.length > 0) {
        const insertAt = activeScene.blocks.length === 0 ? 0 : Math.min(activeScene.blocks.length, activeBlockIndex + 1);
        const nextBlocks = [...activeScene.blocks];
        nextBlocks.splice(insertAt, 0, ...parsedBlocks);
        handleChangeSceneBlocks(nextBlocks, insertAt + parsedBlocks.length - 1);
      }
      return;
    }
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
  }, [activeBlockIndex, activeScene, handleChangeSceneBlocks, scriptContent, selectedPath, viewMode]);

  const handleInsertKind = useCallback((kind: StudioSnippetKind, opts?: StudioSnippetOptions) => {
    const speaker = kind === 'dialogue'
      ? (opts?.speaker ?? overview?.characters?.[0]?.var ?? '')
      : opts?.speaker;
    const snippet = buildSnippet(kind, { ...opts, speaker });
    insertSnippetIntoEditor(snippet);
  }, [insertSnippetIntoEditor, overview?.characters]);

  const handleQuickStagePosition = (position: 'left' | 'center' | 'right', spriteTag: string) => {
    if (viewMode === 'blocks' && activeScene) {
      const current = activeScene.blocks[activeBlockIndex];
      if (current && current.type === 'show') {
        const next = activeScene.blocks.map((b, i) =>
          i === activeBlockIndex ? { ...b, position } : b,
        );
        handleChangeSceneBlocks(next, activeBlockIndex);
        return;
      }
      appendBlockToActiveScene(createDefaultBlock('show', { tag: spriteTag, position }));
      return;
    }
    insertSnippetIntoEditor(`show ${spriteTag} at ${position}`);
  };

  const handleEditorKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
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
    if (el && viewMode === 'code') {
      setSelectionRange({ start: el.selectionStart, end: el.selectionEnd });
      setCursorLine(lineNumberAtOffset(el.value, el.selectionStart));
    }
    setAiInitialMode(mode);
    setAiModalOpen(true);
  };

  const handleApplyReplaceSelection = (code: string) => {
    if (!code) return;
    const { start, end } = selectionRange;
    if (end > start && viewMode === 'code') {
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

  // ---------- 试玩 / Lint（严格针对创作工程自身） ----------
  const ensureSavedBeforeRun = useCallback(async (): Promise<boolean> => {
    if (!isDirty) return true;
    return handleSaveScript(false);
  }, [handleSaveScript, isDirty]);

  const handleLaunch = async (warpTarget?: string) => {
    if (!(await ensureSavedBeforeRun())) return;
    setLaunching(true);
    try {
      const res = await api.playStudioProject({ prefer_sdk: true, warp: warpTarget || '' });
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
      const res = await api.lintStudioProject({ prefer_sdk: true });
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

  // ---------- 独立工程开关 / 新建（零污染汉化项目） ----------
  const executeOpenProjectPath = async (folder: string) => {
    const clean = folder.trim();
    if (!clean) return;
    setOpenProjectBusy(true);
    try {
      const next = await api.openStudioProject(clean);
      setOpenProjectModal(false);
      setOpenProjectInput('');
      setLintResult(null);
      setViewMode('blueprint');
      await applyOverview(next);
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setOpenProjectBusy(false);
    }
  };

  const handleOpenProjectPath = async (folder: string) => {
    if (isDirty) {
      setPendingProjectAction({ kind: 'open', folder });
      return;
    }
    await executeOpenProjectPath(folder);
  };

  const executePickExistingProject = async () => {
    if (window.renpy?.pickFolder) {
      const folder = await window.renpy.pickFolder();
      if (!folder) return;
      await executeOpenProjectPath(folder);
    } else {
      setOpenProjectModal(true);
    }
  };

  const handlePickExistingProject = async () => {
    if (isDirty) {
      setPendingProjectAction({ kind: 'pick' });
      return;
    }
    await executePickExistingProject();
  };

  const executeCloseProject = async () => {
    try {
      const next = await api.closeStudioProject();
      setLintResult(null);
      await applyOverview(next);
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    }
  };

  const handleCloseProject = async () => {
    if (isDirty) {
      setPendingProjectAction({ kind: 'close' });
      return;
    }
    await executeCloseProject();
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
      setLintResult(null);
      setViewMode('blueprint');
      pushToast('success', tf('studio_scaffold_created', { title }));
      await loadOverview({ selectScript: 'script.rpy', selectScene: 'start' });
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setScaffoldBusy(false);
    }
  };

  // ---------- SDK ----------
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

  // ---------- 脚本 / 角色 / 素材 ----------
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
    if (viewMode === 'blocks' && activeScene) {
      if (category === 'images') {
        const tag = item.tag || item.name.replace(/\.[^.]+$/, '');
        appendBlockToActiveScene(
          tag.startsWith('bg')
            ? createDefaultBlock('scene', { tag })
            : createDefaultBlock('show', { tag, position: 'center' }),
        );
      } else if (category === 'audio') {
        appendBlockToActiveScene(createDefaultBlock('music', { path: item.path }));
      }
      return;
    }
    if (category === 'images') {
      const tag = item.tag || item.name.replace(/\.[^.]+$/, '');
      if (tag.startsWith('bg')) handleInsertKind('scene', { tag });
      else handleInsertKind('show', { tag });
    } else if (category === 'audio') {
      handleInsertKind('music', { path: item.path });
    } else {
      handleInsertKind('font', { path: item.path });
    }
  };

  const handleClickCharacter = (item: StudioCharacter) => {
    if (viewMode === 'blocks' && activeScene) {
      appendBlockToActiveScene(createDefaultBlock('dialogue', { speaker: item.var, text: '' }));
      return;
    }
    handleInsertKind('dialogue', { speaker: item.var });
  };

  const handleOpenBlueprintNodeEditor = (node: StudioBlueprintNode) => {
    requestOpenScript(node.file, { line: node.line, sceneId: node.id, targetView: 'blocks' });
  };

  const handleChangeViewMode = (nextView: ViewMode) => {
    if (nextView === viewMode) return;
    if (nextView === 'blueprint') {
      if (!isDirty) void refreshBlueprint();
      setViewMode('blueprint');
      return;
    }
    const chosenNode = blueprint?.nodes.find((n) => n.id === selectedSceneId);
    if (chosenNode && chosenNode.file !== selectedPath) {
      requestOpenScript(chosenNode.file, {
        line: chosenNode.line,
        sceneId: chosenNode.id,
        targetView: nextView,
      });
      return;
    }
    setViewMode(nextView);
  };

  const runtimeReady = Boolean(overview?.sdk.valid || overview?.runtime?.runnable);
  const sdkPillText = overview?.sdk.valid
    ? tf('studio_sdk_ready', { version: overview.sdk.version || 'Ren\'Py' })
    : overview?.runtime?.source === 'game'
      ? t('studio_sdk_game_runtime')
      : t('studio_sdk_unset');

  const warpLine = viewMode === 'blocks' && activeScene
    ? (liveLabels.find((l) => l.id === activeScene.id)?.line ?? cursorLine)
    : cursorLine;
  const warpTarget = selectedPath ? `${selectedPath}:${warpLine}` : '';
  const assetItems = overview?.assets?.[assetCategory] ?? [];
  const recentProjects = overview?.recent_projects ?? [];

  const stepInfo = viewMode === 'blocks' && activeScene && activeScene.blocks.length > 0
    ? {
      current: Math.min(activeScene.blocks.length, Math.max(1, activeBlockIndex + 1)),
      total: activeScene.blocks.length,
      onPrev: () => setActiveBlockIndex((i) => Math.max(0, i - 1)),
      onNext: () => setActiveBlockIndex((i) => Math.min(activeScene.blocks.length - 1, i + 1)),
    }
    : null;

  return (
    <div className="rb-studio-page">
      {/* 顶栏 */}
      <header className="rb-studio-header">
        <div className="rb-studio-header-left">
          <h1 className="rb-studio-title">{t('app_mode_studio')}</h1>

          {overview?.bound ? (
            <Segmented
              size="small"
              value={viewMode}
              onChange={(val) => handleChangeViewMode(val as ViewMode)}
              options={[
                {
                  value: 'blueprint',
                  label: (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <Waypoints size={13} />
                      <span>{t('studio_view_blueprint')}</span>
                    </span>
                  ),
                },
                {
                  value: 'blocks',
                  label: (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <Blocks size={13} />
                      <span>{t('studio_view_blocks')}</span>
                    </span>
                  ),
                },
                {
                  value: 'code',
                  label: (
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                      <Code2 size={13} />
                      <span>{t('studio_view_code')}</span>
                    </span>
                  ),
                },
              ]}
            />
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
          {overview?.bound ? (
            <>
              {isDirty ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<Save size={13} />}
                  loading={savingScript}
                  onClick={() => void handleSaveScript(false)}
                >
                  {t('studio_save')} (Ctrl+S)
                </Button>
              ) : null}
              <Button
                type={isDirty ? 'default' : 'primary'}
                size="small"
                icon={<Play size={13} />}
                loading={launching}
                onClick={() => void handleLaunch()}
              >
                {t('studio_play')}
              </Button>
              <Button
                size="small"
                icon={<ShieldCheck size={13} />}
                loading={lintRunning}
                onClick={() => void handleRunLint()}
              >
                {lintRunning ? t('studio_lint_running') : t('studio_lint')}
              </Button>
              {selectedPath ? (
                <Button
                  size="small"
                  icon={<Wand2 size={13} />}
                  onClick={() => openAiModal(selectedSnippet.trim() ? 'polish' : 'continue')}
                >
                  {t('studio_ai_button')}
                </Button>
              ) : null}
              <Button
                size="small"
                icon={<Package size={13} />}
                onClick={() => setExportModalOpen(true)}
              >
                {t('studio_export_button')}
              </Button>
              {viewMode !== 'blueprint' ? (
                <Button
                  size="small"
                  icon={<Eye size={13} />}
                  type={showStage ? 'default' : 'dashed'}
                  onClick={() => setShowStage((prev) => !prev)}
                >
                  {t('studio_stage_toggle')}
                </Button>
              ) : null}
              <Tooltip title={t('studio_switch_project')}>
                <Button
                  size="small"
                  icon={<FolderOpen size={13} />}
                  onClick={() => void handlePickExistingProject()}
                />
              </Tooltip>
              <Tooltip title={t('studio_close_project')}>
                <Button
                  size="small"
                  icon={<LogOut size={13} />}
                  onClick={() => void handleCloseProject()}
                />
              </Tooltip>
              <Tooltip title={t('studio_refresh')}>
                <Button
                  size="small"
                  icon={<RefreshCw size={13} />}
                  onClick={() => void loadOverview()}
                />
              </Tooltip>
            </>
          ) : (
            <Button
              size="small"
              icon={<FolderPlus size={13} />}
              onClick={() => setScaffoldOpen(true)}
            >
              {t('studio_new_project')}
            </Button>
          )}
        </div>
      </header>

      {/* 顶栏下方 3 步创作流程导览条（蓝图连线 › 积木编剧 › 试玩与打包） */}
      {overview?.bound ? (
        <nav className="rb-studio-flow-bar" aria-label={t('app_mode_studio')}>
          <div className="rb-studio-flow-steps">
            <button
              type="button"
              className="rb-studio-flow-step"
              data-active={viewMode === 'blueprint' ? 'true' : 'false'}
              onClick={() => handleChangeViewMode('blueprint')}
            >
              <span className="rb-studio-flow-num">1</span>
              <span>{t('studio_flow_step1_title')}</span>
              <span className="rb-studio-flow-sub">{t('studio_flow_step1_sub')}</span>
            </button>
            <span className="rb-studio-flow-sep" aria-hidden="true">›</span>
            <button
              type="button"
              className="rb-studio-flow-step"
              data-active={viewMode === 'blocks' ? 'true' : 'false'}
              onClick={() => handleChangeViewMode('blocks')}
            >
              <span className="rb-studio-flow-num">2</span>
              <span>{t('studio_flow_step2_title')}</span>
              <span className="rb-studio-flow-sub">{t('studio_flow_step2_sub')}</span>
            </button>
            <span className="rb-studio-flow-sep" aria-hidden="true">›</span>
            <button
              type="button"
              className="rb-studio-flow-step"
              data-active="false"
              onClick={() => void handleLaunch()}
            >
              <span className="rb-studio-flow-num">3</span>
              <span>{t('studio_flow_step3_title')}</span>
              <span className="rb-studio-flow-sub">{t('studio_flow_step3_sub')}</span>
            </button>
          </div>
          <span className="rb-studio-flow-note">
            {viewMode === 'blueprint'
              ? t('studio_flow_tip_bp')
              : tf('studio_flow_tip_blocks', { id: activeScene?.id || selectedSceneId || '—' })}
          </span>
        </nav>
      ) : null}

      {/* 主区 */}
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
            <div className="rb-studio-isolated-banner">
              {t('studio_isolated_hint')}
            </div>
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
                onClick={() => void handlePickExistingProject()}
              >
                {t('studio_open_project')}
              </Button>
            </div>

            {recentProjects.length > 0 ? (
              <div className="rb-studio-recent-box">
                <div className="rb-studio-recent-title">{t('studio_recent_projects')}</div>
                <div className="rb-studio-recent-list">
                  {recentProjects.map((item) => (
                    <button
                      key={item.project_root}
                      type="button"
                      className="rb-studio-recent-item"
                      disabled={!item.exists || openProjectBusy}
                      onClick={() => void handleOpenProjectPath(item.project_root)}
                    >
                      <div className="rb-studio-recent-info">
                        <strong>{item.name}</strong>
                        <small>{item.project_root}</small>
                      </div>
                      {!item.exists ? <Tag color="error">{t('studio_recent_missing')}</Tag> : null}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </section>
        </div>
      ) : viewMode === 'blueprint' ? (
        /* 视图 1：全局可视化剧情蓝图画布（默认） */
        <StudioBlueprintCanvas
          projectRoot={overview.project?.project_root || ''}
          nodes={blueprint?.nodes ?? []}
          edges={blueprint?.edges ?? []}
          scripts={overview.scripts}
          selectedNodeId={selectedSceneId}
          onSelectNode={(node) => setSelectedSceneId(node.id)}
          onOpenNodeEditor={handleOpenBlueprintNodeEditor}
          onPlayNode={(node) => void handleLaunch(`${node.file}:${node.line}`)}
          onManageAssets={() => {
            setLeftTab('assets');
            setViewMode('blocks');
          }}
          onCreateNode={handleCreateBlueprintNode}
          onConnectNodes={handleConnectBlueprintNodes}
          onDisconnectEdge={handleDisconnectBlueprintEdge}
        />
      ) : (
        /* 视图 2 & 3：积木编剧（零代码）/ 代码视图 + 右侧互动舞台 */
        <div className="rb-studio-workspace" data-stage={showStage ? 'true' : 'false'}>
          {/* 左栏：脚本段落 / 角色 / 素材 */}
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
                              const isActiveLbl = isCurrent && (
                                viewMode === 'blocks'
                                  ? activeScene?.id === lbl.id
                                  : activeLabel?.id === lbl.id && activeLabel?.line === lbl.line
                              );
                              return (
                                <button
                                  key={`${script.path}:${lbl.id}:${lbl.line}`}
                                  type="button"
                                  className="rb-studio-label-btn"
                                  data-active={isActiveLbl ? 'true' : 'false'}
                                  onClick={() => requestOpenScript(script.path, { line: lbl.line, sceneId: lbl.id })}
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
                          src={studioAssetUrl(item.path)}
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

          {/* 中央主区：积木编剧 或 代码编辑 + Lint 诊断栏 */}
          <section className="rb-studio-main">
            {conflictDetail ? (
              <div className="rb-studio-conflict-bar" style={{ borderRadius: 6, border: '1px solid var(--rb-border)' }}>
                <span>{conflictDetail}</span>
                <div className="rb-studio-editor-controls">
                  <Button size="small" onClick={() => void loadScript(selectedPath, { line: cursorLine })}>
                    {t('studio_reload')}
                  </Button>
                  <Button size="small" danger onClick={() => void handleSaveScript(true)}>
                    {t('studio_force_save')}
                  </Button>
                </div>
              </div>
            ) : null}

            {viewMode === 'blocks' ? (
              scriptLoading ? (
                <div className="rb-studio-editor-shell">
                  <div className="rb-studio-editor-placeholder"><Spin /></div>
                </div>
              ) : !activeScene ? (
                <div className="rb-studio-editor-shell">
                  <div className="rb-studio-editor-placeholder">
                    {t('studio_bp_empty')}
                  </div>
                </div>
              ) : (
                <StudioBlockEditor
                  sceneId={activeScene.id}
                  scriptPath={selectedPath}
                  blocks={activeScene.blocks}
                  activeIndex={activeBlockIndex}
                  characters={overview.characters}
                  assets={overview.assets}
                  allNodeIds={allNodeIds}
                  onSelectIndex={setActiveBlockIndex}
                  onChangeBlocks={handleChangeSceneBlocks}
                  onBackToBlueprint={() => {
                    void refreshBlueprint();
                    setViewMode('blueprint');
                  }}
                />
              )
            ) : (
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
                        <Tooltip title={tf('studio_play_warp_tip', { target: warpTarget })}>
                          <Button size="small" icon={<Play size={12} />} onClick={() => void handleLaunch(warpTarget)}>
                            {t('studio_play_warp')}
                          </Button>
                        </Tooltip>
                        <Button
                          size="small"
                          onClick={() => void loadScript(selectedPath, { line: cursorLine })}
                          disabled={scriptLoading}
                        >
                          {t('studio_reload')}
                        </Button>
                      </>
                    ) : null}
                  </div>
                </div>

                {selectedPath ? (
                  <div className="rb-studio-snippet-bar">
                    <button type="button" className="rb-studio-snippet-btn" onClick={() => handleInsertKind('dialogue')}>
                      <MessageSquareText size={12} /> <span>{t('studio_snippet_dialogue')}</span>
                    </button>
                    <button type="button" className="rb-studio-snippet-btn" onClick={() => handleInsertKind('menu')}>
                      <GitBranch size={12} /> <span>{t('studio_snippet_menu')}</span>
                    </button>
                    <button type="button" className="rb-studio-snippet-btn" onClick={() => handleInsertKind('scene')}>
                      <ImageIcon size={12} /> <span>{t('studio_snippet_scene')}</span>
                    </button>
                    <button type="button" className="rb-studio-snippet-btn" onClick={() => handleInsertKind('show')}>
                      <Sparkles size={12} /> <span>{t('studio_snippet_show')}</span>
                    </button>
                    <button type="button" className="rb-studio-snippet-btn" onClick={() => handleInsertKind('label')}>
                      <FileCode2 size={12} /> <span>{t('studio_snippet_label')}</span>
                    </button>
                    <button type="button" className="rb-studio-snippet-btn" onClick={() => handleInsertKind('music')}>
                      <Music size={12} /> <span>{t('studio_snippet_music')}</span>
                    </button>
                    <span className="rb-studio-snippet-spacer" />
                    <span className="rb-studio-cursor-meta">
                      {tf('studio_line_col', { line: cursorLine, total: totalLines })}
                    </span>
                  </div>
                ) : null}

                {scriptLoading ? (
                  <div className="rb-studio-editor-placeholder"><Spin /></div>
                ) : !selectedPath ? (
                  <div className="rb-studio-editor-placeholder">{t('studio_no_script_selected')}</div>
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
            )}

          </section>

          {/* 右栏：互动舞台预览 */}
          {showStage ? (
            <StagePreviewPanel
              stage={stagePreview}
              defaultSpriteTag={defaultSpriteTag}
              stepInfo={stepInfo}
              onQuickPosition={handleQuickStagePosition}
              onInsertSnippet={insertSnippetIntoEditor}
            />
          ) : null}
        </div>
      )}

      {/* 底部 Lint 诊断抽屉（蓝图 / 积木 / 代码视图均可见，点击报错自动跳至对应代码行） */}
      {overview?.bound && lintResult ? (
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
              {lintResult.runtime_source ? <Tag>{lintResult.runtime_source}</Tag> : null}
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
                <Button size="small" type="text" onClick={() => setShowRawLint((prev) => !prev)}>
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
                          requestOpenScript(relPath, { line: issue.line || 1, targetView: 'code' });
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

      {/* 弹窗：新建 Ren'Py 8 工程 */}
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
          <div className="rb-studio-isolated-banner">{t('studio_isolated_hint')}</div>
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
                options={RESOLUTION_PRESETS.map((item) => ({ label: item.label, value: item.value }))}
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

      {/* 弹窗：手动输入打开已有工程（Web 端兜底） */}
      <Modal
        open={openProjectModal}
        title={t('studio_open_project')}
        okText={t('studio_open_project')}
        cancelText={t('studio_cancel')}
        confirmLoading={openProjectBusy}
        okButtonProps={{ disabled: !openProjectInput.trim() }}
        onCancel={() => setOpenProjectModal(false)}
        onOk={() => void handleOpenProjectPath(openProjectInput)}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-isolated-banner">{t('studio_isolated_hint')}</div>
          <Input
            value={openProjectInput}
            placeholder={t('studio_scaffold_dir_placeholder')}
            onChange={(e) => setOpenProjectInput(e.target.value)}
          />
        </div>
      </Modal>

      {/* 弹窗：SDK 配置 */}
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
            <Button icon={<Search size={14} />} loading={sdkBusy} onClick={() => void handleAutoDetectSdk()}>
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
              {overview.sdk.python_exe ? <div><strong>Python:</strong> {overview.sdk.python_exe}</div> : null}
              {overview.sdk.errors.length > 0 && !overview.sdk.valid ? (
                <div style={{ color: 'var(--rb-warning)' }}>{overview.sdk.errors.join('；')}</div>
              ) : null}
            </div>
          ) : null}
        </div>
      </Modal>

      {/* 弹窗：新建脚本 */}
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

      {/* 弹窗：新增角色 */}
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
              <Input id="studio-char-var" value={charVar} placeholder="e.g. alice" onChange={(e) => setCharVar(e.target.value)} />
            </div>
            <div className="rb-studio-field">
              <label htmlFor="studio-char-name">{t('studio_character_name')}</label>
              <Input id="studio-char-name" value={charName} placeholder="e.g. 爱丽丝" onChange={(e) => setCharName(e.target.value)} />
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
                <Input id="studio-char-color" value={charColor} onChange={(e) => setCharColor(e.target.value)} />
              </div>
            </div>
            <div className="rb-studio-field">
              <label htmlFor="studio-char-image">{t('studio_character_image')}</label>
              <Input id="studio-char-image" value={charImage} placeholder="e.g. alice" onChange={(e) => setCharImage(e.target.value)} />
            </div>
          </div>
        </div>
      </Modal>

      {/* 弹窗：导入素材 */}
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
              <Input id="studio-asset-src" value={assetSource} onChange={(e) => setAssetSource(e.target.value)} />
              {window.renpy?.pickFile ? (
                <Button
                  onClick={async () => {
                    const picked = await window.renpy?.pickFile({ filters: ASSET_PICKER_FILTERS[assetCategory] });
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
          <Checkbox checked={assetOverwrite} onChange={(e) => setAssetOverwrite(e.target.checked)}>
            {t('studio_import_asset_overwrite')}
          </Checkbox>
        </div>
      </Modal>

      {/* 确认弹窗：切换脚本丢弃未保存改动 */}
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
          if (target) {
            void loadScript(target.path, { line: target.line, sceneId: target.sceneId }).then(() => {
              if (target.targetView) setViewMode(target.targetView);
            });
          }
        }}
      >
        <p style={{ margin: 0 }}>{t('studio_unsaved_switch_confirm')}</p>
      </Modal>

      {/* 确认弹窗：切换/关闭工程丢弃未保存改动 */}
      <Modal
        open={Boolean(pendingProjectAction)}
        title={t('studio_unsaved')}
        okText={t('studio_reload')}
        okButtonProps={{ danger: true }}
        cancelText={t('studio_cancel')}
        onCancel={() => setPendingProjectAction(null)}
        onOk={() => {
          const action = pendingProjectAction;
          setPendingProjectAction(null);
          if (!action) return;
          if (action.kind === 'close') {
            void executeCloseProject();
          } else if (action.kind === 'pick') {
            void executePickExistingProject();
          } else if (action.kind === 'open') {
            void executeOpenProjectPath(action.folder);
          }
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
          {pendingDeletePath ? tf('studio_delete_script_confirm', { path: pendingDeletePath }) : ''}
        </p>
      </Modal>

      {/* AI 编剧助手 */}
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

      {/* 多语言本地化 & 分发打包 */}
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
