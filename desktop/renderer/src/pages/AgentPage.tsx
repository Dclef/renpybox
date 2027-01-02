import { Fragment, useCallback, useEffect, useRef, useState } from 'react';
import { Button, Checkbox, Popover, Select } from 'antd';
import { ArrowDown, Bot, History, ImagePlus, Plus, RefreshCw, ScrollText, Settings, Square } from 'lucide-react';
import * as api from '../api';
import { AgentMessageBody } from '../components/AgentMessageBody';
import { askUserOptions, budgetParts, canAutoSendQueuedMessage, canContinueAfterMaxIterations, contextCompactedNotice, dequeueAgentMessage, enqueueAgentMessage, formatToolSeconds, isAskUserConfirmation, isMachineApiFormat, languageFromTlPath, latestAssistantMessage, latestPlanSteps, metricsParts, planCurrentStep, planProgress, planSteps, removeQueuedAgentMessage, selectableAgentPlatforms, stageKey, toolArgSummary, toolStatusInfo } from '../lib/agentView.mjs';
import type { AgentQueuedMessage } from '../lib/agentView.mjs';
import type { AgentImageRef, AgentSnapshot, AgentThinkingLevel } from '../types';
import type { AppState } from '../useAppState';
import { Banner, Dialog } from '../ui';
import { useT, type TextKey } from '../i18n';
import { LlmTraceModal } from './LlmTraceModal';

// 工具中文名与 Qt5 LocalizerZH.agent_page_tool_* 保持一致。
const TOOL_NAMES: Record<string, TextKey> = {
  set_project: 'agent_page_tool_set_project', get_project_info: 'agent_page_tool_get_project_info', inspect_translation_project: 'agent_page_tool_inspect_translation_project',
  list_rpa_files: 'agent_page_tool_list_rpa_files', scan_script_errors: 'agent_page_tool_scan_script_errors',
  unpack_rpa_files: 'agent_page_tool_unpack_rpa_files', optimize_old_new_translations: 'agent_page_tool_optimize_old_new_translations',
  decompile_rpyc_files: 'agent_page_tool_decompile_rpyc_files', run_project_extraction: 'agent_page_tool_run_project_extraction',
  translation_status: 'agent_page_tool_translation_status', refresh_replace_fallback: 'agent_page_tool_refresh_replace_fallback',
  start_translation: 'agent_page_tool_start_translation', stop_translation: 'agent_page_tool_stop_translation',
  apply_translation: 'agent_page_tool_apply_translation', list_skills: 'agent_page_tool_list_skills', read_skill: 'agent_page_tool_read_skill',
  read_translation_batch: 'agent_page_tool_read_translation_batch', write_translation_batch: 'agent_page_tool_write_translation_batch',
  run_onekey_pipeline: 'agent_page_tool_run_onekey_pipeline', set_stage: 'agent_page_tool_set_stage',
  list_project_images: 'agent_page_tool_list_project_images', view_image: 'agent_page_tool_view_image',
  view_scene: 'agent_page_tool_view_scene',
  list_character_cards: 'agent_page_tool_list_character_cards', get_character_card: 'agent_page_tool_get_character_card',
  upsert_character_card: 'agent_page_tool_upsert_character_card', delete_character_card: 'agent_page_tool_delete_character_card',
  extract_characters_from_worldbook: 'agent_page_tool_extract_characters_from_worldbook',
  import_characters_from_glossary: 'agent_page_tool_import_characters_from_glossary',
  get_worldbook: 'agent_page_tool_get_worldbook', update_worldbook: 'agent_page_tool_update_worldbook',
  list_project_files: 'agent_page_tool_list_project_files', read_project_file: 'agent_page_tool_read_project_file',
  grep_project_files: 'agent_page_tool_grep_project_files',
  edit_tl_file: 'agent_page_tool_edit_tl_file', list_tl_snapshots: 'agent_page_tool_list_tl_snapshots',
  restore_tl_snapshot: 'agent_page_tool_restore_tl_snapshot',
  list_glossary: 'agent_page_tool_list_glossary', upsert_glossary_entries: 'agent_page_tool_upsert_glossary_entries',
  delete_glossary_entries: 'agent_page_tool_delete_glossary_entries',
  list_preserve: 'agent_page_tool_list_preserve', upsert_preserve_entries: 'agent_page_tool_upsert_preserve_entries',
  delete_preserve_entries: 'agent_page_tool_delete_preserve_entries', scan_preserve_variables: 'agent_page_tool_scan_preserve_variables',
  get_app_workspace_state: 'agent_page_tool_get_app_workspace_state', read_recent_logs: 'agent_page_tool_read_recent_logs',
  list_llm_traces: 'agent_page_tool_list_llm_traces', get_llm_trace: 'agent_page_tool_get_llm_trace',
  update_agent_plan: 'agent_page_tool_update_agent_plan',
  ask_user: 'agent_page_tool_ask_user',
};
const MAX_ATTACHMENTS = 4;
const IMAGE_FILE_NAME = /\.(png|jpe?g|webp|bmp|gif)$/i;

type AgentAttachment = { path: string; name: string; width: number; height: number };

function isImageFile(file: File): boolean {
  return IMAGE_FILE_NAME.test(file.name);
}

function storedFilename(filePath: string): string {
  return filePath.replace(/\\/g, '/').split('/').pop() || '';
}

function attachmentPreview(sessionId: string, filePath: string): string {
  const filename = storedFilename(filePath);
  return api.apiAssetUrl(`/api/agent/uploads?session_id=${encodeURIComponent(sessionId)}&filename=${encodeURIComponent(filename)}`);
}

function MessageImages(props: { images?: AgentImageRef[]; direct?: boolean }) {
  const images = props.images ?? [];
  if (!images.length) return null;
  return (
    <div className="agent-message-images">
      {images.map((image, index) => {
        const raw = image.src || '';
        // 用户图是 /api/agent/uploads 相对路径；工具图的 src 已是 data: URL，直接给 img。
        const src = !props.direct && raw.startsWith('/') ? api.apiAssetUrl(raw) : raw;
        return src ? (
          <img key={`${image.name}-${index}`} loading="lazy" alt={image.name} title={image.name} src={src} />
        ) : (
          <span key={`${image.name}-${index}`} title={image.name}>{image.name}</span>
        );
      })}
    </div>
  );
}
// 空会话快捷任务；点击只填入草稿，不直接发送。首条是「由 Agent 自己翻译」的主路径。
const SUGGESTIONS: { text: TextKey; description: TextKey }[] = [
  { text: 'agent_page_suggestion_translate', description: 'agent_page_suggestion_translate_desc' },
  { text: 'agent_page_suggestion_project', description: 'agent_page_suggestion_project_desc' },
  { text: 'agent_page_suggestion_rpa', description: 'agent_page_suggestion_rpa_desc' },
  { text: 'agent_page_suggestion_errors', description: 'agent_page_suggestion_errors_desc' },
  { text: 'agent_page_suggestion_old_new', description: 'agent_page_suggestion_old_new_desc' },
];
const DRAFT_KEY = 'renpybox.agent.draft';
// 与 Qt5 AUTO_FOLLOW_THRESHOLD 一致：离底部超过该距离视为用户在回看历史。
const FOLLOW_THRESHOLD = 80;

type AgentConfirmation = NonNullable<AgentSnapshot['confirmation']>;

function textValue(value: unknown): string {
  if (value === undefined || value === null) return '';
  return String(value);
}

function boolText(t: (key: TextKey) => string, value: unknown): string {
  if (value === true) return t('agent_page_yes');
  if (value === false) return t('agent_page_no');
  return '';
}

function incrementalText(t: (key: TextKey) => string, value: unknown): string {
  if (value === 'auto') return t('agent_page_incremental_auto');
  if (value === 'off') return t('agent_page_incremental_off');
  if (value === 'force') return t('agent_page_incremental_force');
  return textValue(value);
}

function fieldText(t: (key: TextKey) => string, value: unknown): string {
  if (typeof value === 'boolean') return boolText(t, value);
  return textValue(value);
}

function lastRunningProgress(session: AgentSnapshot | null) {
  const messages = session?.messages ?? [];
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    const tools = messages[index].tools ?? [];
    for (let toolIndex = tools.length - 1; toolIndex >= 0; toolIndex -= 1) {
      const tool = tools[toolIndex];
      if (tool.status === 'running' && tool.progress) return tool.progress;
    }
  }
  return undefined;
}

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(100, value));
}

function ProgressTrack(props: { percent: number; label: string }) {
  const shown = clampPercent(props.percent);
  return (
    <div className="agent-progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(shown)} aria-label={props.label}>
      <span style={{ width: `${shown}%` }} />
    </div>
  );
}

/** 把服务端可信上下文整理成可读的确认摘要；未知工具只给通用提示，原始参数另行折叠展示。 */
function confirmationSummary(t: (key: TextKey) => string, confirmation: AgentConfirmation): { title: string; facts: [string, string][]; note: string } {
  const data = confirmation.data ?? {};
  const args = confirmation.arguments ?? {};
  const text = (key: string) => String(data[key] ?? '');
  const count = (key: string) => String(Number(data[key] ?? 0) || 0);
  if (confirmation.name === 'run_onekey_pipeline') {
    return {
      title: t('agent_page_onekey_confirmation_title'),
      facts: [
        [t('agent_page_project_root'), text('project_root')],
        [t('agent_page_game_dir'), text('game_dir')],
        [t('agent_page_tl_dir'), text('tl_dir')],
        [t('agent_page_language'), text('language')],
        [t('agent_page_incremental'), incrementalText(t, args.incremental)],
        [t('agent_page_auto_apply'), boolText(t, args.auto_apply)],
        [t('agent_page_auto_fallback'), boolText(t, args.auto_fallback)],
        [t('agent_page_use_agent_model'), boolText(t, args.use_agent_model)],
      ],
      note: t('agent_page_onekey_note'),
    };
  }
  if (confirmation.name === 'decompile_rpyc_files') {
    return {
      title: t('agent_page_decompile_confirmation_title'),
      facts: [[t('agent_page_game_dir'), text('game_dir') || textValue(args.game_dir)]],
      note: t('agent_page_decompile_note'),
    };
  }
  if (confirmation.name === 'run_project_extraction') {
    return {
      title: t('agent_page_extract_confirmation_title'),
      facts: [
        [t('agent_page_incremental'), incrementalText(t, args.incremental)],
        [t('agent_page_supplement_mode'), fieldText(t, args.supplement_mode)],
        [t('agent_page_extract_official'), fieldText(t, args.extract_use_official)],
        [t('agent_page_exe_path'), textValue(args.exe_path)],
      ],
      note: t('agent_page_extract_note'),
    };
  }
  if (confirmation.name === 'apply_translation') {
    return {
      title: t('agent_page_apply_confirmation_title'),
      facts: [
        [t('agent_page_tl_dir'), text('tl_dir')],
        [t('agent_page_output_dir'), text('output_dir')],
        [t('agent_page_input_dir'), text('input_dir')],
        [t('agent_page_signature'), text('signature')],
      ],
      note: t('agent_page_apply_note'),
    };
  }
  if (confirmation.name === 'refresh_replace_fallback') {
    return {
      title: t('agent_page_fallback_confirmation_title'),
      facts: [[t('agent_page_tl_dir'), text('tl_dir')]],
      note: t('agent_page_fallback_note'),
    };
  }
  if (confirmation.name === 'restore_tl_snapshot') {
    const facts: [string, string][] = [
      [t('agent_page_snapshot_id'), textValue(args.snapshot_id)],
      [t('agent_page_language'), textValue(args.language) || text('language')],
    ];
    if (text('tl_dir')) facts.push([t('agent_page_tl_dir'), text('tl_dir')]);
    return {
      title: t('agent_page_restore_snapshot_confirmation_title'),
      facts,
      note: t('agent_page_restore_snapshot_note'),
    };
  }
  if (confirmation.name === 'start_translation') {
    return {
      title: t('agent_page_start_confirmation_title'),
      facts: [
        [t('agent_page_translation_status'), textValue(args.status)],
        [t('agent_page_preflight_confirmed'), boolText(t, args.preflight_confirmed)],
        [t('agent_page_use_agent_model'), boolText(t, args.use_agent_model)],
      ],
      note: t('agent_page_start_note'),
    };
  }
  if (confirmation.name === 'unpack_rpa_files') {
    return {
      title: t('agent_page_confirmation_unpack_title'),
      facts: [[t('agent_page_unpack_rpa_file'), `${count('count')}${t('agent_page_unpack_unit')}`], [t('agent_page_unpack_game_dir'), text('game_dir')]],
      note: t('agent_page_unpack_note'),
    };
  }
  if (confirmation.name === 'optimize_old_new_translations') {
    return {
      title: t('agent_page_old_new_confirmation_title'),
      facts: [
        [t('agent_page_old_new_tl_dir'), text('tl_dir')],
        [t('agent_page_old_new_supplement'), `${count('old_new_count')}${t('agent_page_entry_unit')}`],
        [t('agent_page_old_new_independent'), `${count('supplement_count')}${t('agent_page_entry_unit')}`],
        [t('agent_page_old_new_total'), `${count('total_count')}${t('agent_page_entry_unit')}`],
        [t('agent_page_old_new_conflicts'), `${count('conflict_count')}${t('agent_page_entry_unit')}`],
        [t('agent_page_old_new_output'), text('output_path')],
      ],
      note: t('agent_page_old_new_note'),
    };
  }
  return {
    title: t('agent_page_confirmation_generic_title').replace('{tool}', TOOL_NAMES[confirmation.name] ? t(TOOL_NAMES[confirmation.name]) : confirmation.name),
    facts: [],
    note: t('agent_page_confirmation_generic').replace('{tool}', TOOL_NAMES[confirmation.name] ? t(TOOL_NAMES[confirmation.name]) : confirmation.name),
  };
}

function formatRemaining(seconds: number): string {
  const total = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

function statusLabel(t: (key: TextKey) => string, status?: string): string {
  if (status === 'running') return t('agent_page_tool_running');
  if (status === 'cancelled') return t('agent_page_cancelled');
  if (status === 'failed') return t('agent_page_failed');
  return '';
}

const hasKeys = (value?: Record<string, unknown>) => Boolean(value && Object.keys(value).length);

export function AgentPage(props: { state: AppState; onOpenPlatforms: () => void }) {
  const { state, onOpenPlatforms } = props;
  const t = useT();
  const [session, setSession] = useState<AgentSnapshot | null>(null);
  const [draft, setDraft] = useState(() => {
    try { return sessionStorage.getItem(DRAFT_KEY) ?? ''; } catch { return ''; }
  });
  const [pending, setPending] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [actionError, setActionError] = useState('');
  const [retry, setRetry] = useState(0);
  const [resetDialog, setResetDialog] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [traceBrowse, setTraceBrowse] = useState(false);
  const [history, setHistory] = useState<api.AgentSessionSummary[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState('');
  const [historyDelete, setHistoryDelete] = useState<api.AgentSessionSummary | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const [showLatest, setShowLatest] = useState(false);
  const [dontAskUnpack, setDontAskUnpack] = useState(false);
  const [attachments, setAttachments] = useState<AgentAttachment[]>([]);
  const [queuedMessages, setQueuedMessages] = useState<AgentQueuedMessage[]>([]);
  const [queuePaused, setQueuePaused] = useState(false);
  const [thinkingOpen, setThinkingOpen] = useState<Record<string, boolean>>({});
  const [askUserDraft, setAskUserDraft] = useState('');
  const [now, setNow] = useState(() => Date.now());
  const queueSendLock = useRef(false);
  const autoConfirmedRef = useRef('');
  // 运行中点「新建任务」：先停止，等会话回到 idle 再清空（对齐 Qt5 _reset_after_worker）。
  const resetAfterStopRef = useRef(false);
  const workspaceRef = useRef<HTMLDivElement>(null);
  const chatRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const stopAgentRef = useRef<() => void>(() => {});
  const followRef = useRef(true);
  const mountedRef = useRef(true);
  const latest = useRef(session);
  latest.current = session;
  useEffect(() => {
    try {
      if (draft) sessionStorage.setItem(DRAFT_KEY, draft);
      else sessionStorage.removeItem(DRAFT_KEY);
    } catch {}
  }, [draft]);
  const accept = useCallback((next: AgentSnapshot) => {
    setSession(previous => previous && previous.session_id === next.session_id && previous.revision > next.revision ? previous : next);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    if (state.link !== 'open') return;
    let disposed = false;
    let fetching = false;
    let scheduled: number | undefined;
    const refresh = async () => {
      if (disposed || fetching) return;
      fetching = true;
      try {
        const next = await api.getAgentSession();
        if (!disposed) { accept(next); setLoadError(''); }
      } catch (error) {
        if (!disposed) setLoadError(error instanceof Error ? error.message : String(error));
      } finally { fetching = false; }
    };
    void refresh();
    const unsubscribe = state.subscribe(event => {
      if (event.event !== 'AGENT_UPDATE' || scheduled !== undefined) return;
      scheduled = window.setTimeout(() => { scheduled = undefined; void refresh(); }, 80);
    });
    const interval = window.setInterval(() => {
      if (!latest.current || latest.current.status !== 'idle') void refresh();
    }, 1500);
    return () => {
      disposed = true;
      unsubscribe();
      window.clearInterval(interval);
      if (scheduled !== undefined) window.clearTimeout(scheduled);
    };
  }, [state.link, state.subscribe, retry, accept]);

  useEffect(() => {
    if (followRef.current && chatRef.current) chatRef.current.scrollTop = chatRef.current.scrollHeight;
  }, [session?.revision]);

  const scrollToLatest = () => {
    const chat = chatRef.current;
    followRef.current = true;
    setShowLatest(false);
    if (chat) chat.scrollTop = chat.scrollHeight;
  };

  useEffect(() => {
    if (session?.status !== 'idle' || !session.run_id) return;
    void Promise.all([state.reloadSettings(), state.reloadProject(), state.reloadTranslation()]).catch(() => {});
  }, [session?.status, session?.run_id, state.reloadSettings, state.reloadProject, state.reloadTranslation]);

  const perform = async (operation: () => Promise<AgentSnapshot>): Promise<boolean> => {
    setPending(true);
    setActionError('');
    try {
      const next = await operation();
      if (mountedRef.current) accept(next);
      return true;
    } catch (error) {
      if (mountedRef.current) setActionError(error instanceof Error ? error.message : String(error));
      return false;
    } finally {
      if (mountedRef.current) setPending(false);
    }
  };
  const connected = state.link === 'open';
  const busy = session !== null && session.status !== 'idle';
  stopAgentRef.current = () => { setQueuePaused(true); void perform(api.stopAgent); };
  const reportCopyError = useCallback((message: string) => {
    state.pushToast('error', message);
  }, [state]);
  const values = state.settings?.values ?? {};
  // 只列支持工具调用的格式；传统机翻（GoogleFree / Bing）在 agentView 里显式排除。
  const platforms = selectableAgentPlatforms(values.platforms) as { id: number; name?: string; model?: string; api_format?: string }[];
  const selectedPlatform = (Array.isArray(values.platforms) ? values.platforms as { id: number; api_format?: string }[] : [])
    .find(entry => entry.id === Number(values.agent_platform ?? -1));
  // 历史配置可能指向机翻接口，明确提示而不是静默显示「未设置」。
  const platformUnsupported = !!selectedPlatform && isMachineApiFormat(selectedPlatform.api_format);
  const thinkingValue = String(values.agent_thinking_level ?? 'OFF').toUpperCase();
  const thinking = (['OFF', 'LOW', 'MEDIUM', 'HIGH', 'MAX'].includes(thinkingValue) ? thinkingValue : 'OFF') as AgentThinkingLevel;
  const platformId = Number(values.agent_platform ?? -1);
  const platform = platforms.find(entry => entry.id === platformId);
  const hasComposerContent = !!draft.trim() || attachments.length > 0;
  const canSend = connected && session !== null && !loadError && !!platform && !busy && !pending && !state.saving && hasComposerContent;
  const canQueue = connected && session !== null && !loadError && !!platform && busy && session.status !== 'stopping' && !pending && !state.saving && hasComposerContent;
  const canSubmit = canSend || canQueue;
  const canOnekey = connected && session !== null && !loadError && !!platform && !busy && !pending && !state.saving;
  const send = async (text?: string) => {
    const typed = (typeof text === 'string' ? text : draft).trim();
    const queued = attachments;
    const content = typed || (queued.length > 0 ? t('agent_page_image_only_message') : '');
    if (!connected || session === null || loadError || !platform || pending || state.saving || !content) return;
    if (busy) {
      if (session.status === 'stopping') return;
      setQueuedMessages(current => enqueueAgentMessage(current, {
        id: `${Date.now()}-${current.length}`,
        text: content,
        attachments: queued,
      }));
      setDraft('');
      setAttachments([]);
      inputRef.current?.focus();
      return;
    }
    followRef.current = true;
    setQueuePaused(false);
    const sent = await perform(() => api.sendAgentMessage(content, thinking, queued.map(item => item.path)));
    if (sent && mountedRef.current) { setDraft(''); setAttachments([]); inputRef.current?.focus(); }
  };
  const rememberAttachment = (item: AgentAttachment) => {
    setAttachments(current => {
      if (current.some(entry => entry.path === item.path)) return current;
      if (current.length >= MAX_ATTACHMENTS) return current;
      return [...current, item];
    });
  };
  const reportUploadFailure = (error: unknown) => {
    const reason = error instanceof Error ? error.message : String(error);
    state.pushToast('error', t('agent_page_upload_failed').replace('{reason}', reason));
  };
  const uploadDroppedFiles = async (files: File[]) => {
    if (!session || !files.length) return;
    const room = MAX_ATTACHMENTS - attachments.length;
    if (room <= 0 || files.length > room) state.pushToast('error', t('agent_page_image_too_many'));
    for (const file of files.slice(0, Math.max(0, room))) {
      try {
        rememberAttachment(await api.uploadAgentImage(session.session_id, file, file.name || 'image.png'));
      } catch (error) {
        reportUploadFailure(error);
      }
    }
  };
  const attachFromDialog = async () => {
    if (!session) return;
    if (attachments.length >= MAX_ATTACHMENTS) {
      state.pushToast('error', t('agent_page_image_too_many'));
      return;
    }
    const picked = await window.renpy?.pickFile?.({
      filters: [{ name: t('agent_page_attach_image'), extensions: ['png', 'jpg', 'jpeg', 'webp', 'bmp', 'gif'] }],
    });
    if (!picked || !mountedRef.current) return;
    if (!window.renpy?.agentUploadByPath) {
      reportUploadFailure(new Error('agentUploadByPath'));
      return;
    }
    try {
      rememberAttachment(await window.renpy.agentUploadByPath(session.session_id, picked));
    } catch (error) {
      if (mountedRef.current) reportUploadFailure(error);
    }
  };
  useEffect(() => {
    if (!resetAfterStopRef.current || session?.status !== 'idle' || !connected) return;
    resetAfterStopRef.current = false;
    void perform(api.resetAgent);
  }, [session?.status, connected]);

  const startNewTask = () => {
    setResetDialog(false);
    setQueuedMessages([]);
    setQueuePaused(false);
    if (!busy) { void perform(api.resetAgent); return; }
    resetAfterStopRef.current = true;
    if (session?.status === 'stopping') return;
    void perform(api.stopAgent).then(stopped => { if (!stopped) resetAfterStopRef.current = false; });
  };

  const projectPath = String(state.project?.renpy_project_path ?? '');
  const projectName = projectPath.split(/[\\/]/).filter(Boolean).at(-1) || t('agent_page_project_unset');
  // 对齐 Qt5 项目胶囊「项目名 · 语言」；语言取翻译目录 game/tl/<语言>。
  const projectLanguage = languageFromTlPath(state.project?.renpy_tl_folder);
  const projectLabel = projectPath && projectLanguage ? `${projectName} · ${projectLanguage}` : projectName;
  const confirmation = session?.confirmation;
  const runStatus = !connected ? 'offline' : busy ? (session?.status === 'stopping' ? 'stopping' : 'busy') : 'idle';
  const runStatusText = runStatus === 'offline' ? t('agent_page_status_offline') : runStatus === 'stopping' ? t('agent_page_status_stopping') : runStatus === 'busy' ? t('agent_page_tool_running') : t('agent_page_status_ready');
  // agent_unpack_auto_confirm 与 Qt5 共用：勾选「不再询问」后解包确认由页面自动放行。
  const unpackAutoConfirm = values.agent_unpack_auto_confirm === true;
  const fullAccess = values.agent_full_access === true;
  const autoApprove = confirmation?.name === 'unpack_rpa_files' && unpackAutoConfirm;
  const remaining = confirmation ? confirmation.expires_at - now / 1000 : 0;
  const expired = Boolean(confirmation) && remaining <= 0;

  useEffect(() => {
    setDontAskUnpack(false);
    setAskUserDraft('');
    if (!confirmation) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [confirmation?.id]);

  useEffect(() => {
    // 每个确认只自动放行一次；失败后保留确认区，交给用户手动处理。
    if (!confirmation || !autoApprove || !connected || autoConfirmedRef.current === confirmation.id) return;
    autoConfirmedRef.current = confirmation.id;
    void perform(() => api.confirmAgentTool(confirmation.id, true));
  }, [confirmation?.id, autoApprove, connected]);

  const resolveConfirmation = async (target: AgentConfirmation, approved: boolean) => {
    const done = await perform(() => api.confirmAgentTool(target.id, approved));
    if (done && approved && target.name === 'unpack_rpa_files' && dontAskUnpack) {
      void state.setSetting('agent_unpack_auto_confirm', true);
    }
  };

  const submitAskUser = async (target: AgentConfirmation, answer: string) => {
    setPending(true);
    setActionError('');
    try {
      const next = await api.answerAgentQuestion(target.id, answer);
      if (mountedRef.current) accept(next);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      if (mountedRef.current) {
        setActionError(message);
        state.pushToast('error', message);
      }
    } finally {
      if (mountedRef.current) setPending(false);
    }
  };

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setHistoryError('');
    try {
      const { sessions } = await api.listAgentSessions();
      if (mountedRef.current) setHistory(sessions);
    } catch (error) {
      if (mountedRef.current) setHistoryError(error instanceof Error ? error.message : String(error));
    } finally {
      if (mountedRef.current) setHistoryLoading(false);
    }
  }, []);

  const openHistory = async (target: api.AgentSessionSummary) => {
    // 运行中切换会话会让当前任务无处落盘，先阻止而不是静默丢弃。
    if (busy) return;
    const opened = await perform(() => api.openAgentSession(target.id));
    if (opened) {
      setHistoryOpen(false);
      followRef.current = true;
      setQueuedMessages([]);
      setQueuePaused(false);
    }
  };

  const removeHistory = async (target: api.AgentSessionSummary) => {
    setHistoryDelete(null);
    setHistoryLoading(true);
    setHistoryError('');
    try {
      await api.deleteAgentSession(target.id);
      if (mountedRef.current) setHistory(current => current.filter(entry => entry.id !== target.id));
    } catch (error) {
      if (mountedRef.current) setHistoryError(error instanceof Error ? error.message : String(error));
    } finally {
      if (mountedRef.current) setHistoryLoading(false);
    }
  };

  const historyPanel = (
    <div className="agent-history-panel">
      {historyLoading ? <p className="agent-history-hint">{t('tool_job_checking')}</p> : null}
      {historyError ? <p className="agent-history-hint" data-tone="error">{historyError}</p> : null}
      {!historyLoading && !historyError && !history.length ? (
        <p className="agent-history-hint">{t('agent_page_history_empty')}</p>
      ) : null}
      {history.map(entry => (
        <div className="agent-history-row" key={entry.id}>
          <button
            type="button"
            className="agent-history-open"
            disabled={busy || pending}
            title={t('agent_page_history_open')}
            onClick={() => void openHistory(entry)}
          >
            <span className="agent-history-title">{entry.title || t('agent_page_history_untitled')}</span>
            <span className="agent-history-meta">
              {t('agent_page_history_messages').replace('{count}', String(entry.message_count))}
            </span>
          </button>
          <Button
            type="text"
            danger
            size="small"
            disabled={busy || pending}
            aria-label={t('agent_page_history_delete')}
            title={t('agent_page_history_delete')}
            onClick={() => setHistoryDelete(entry)}
          >
            {t('agent_page_history_delete')}
          </Button>
        </div>
      ))}
    </div>
  );

  const refreshPlatforms = async () => {
    setRefreshing(true);
    try {
      await state.reloadSettings();
      if (mountedRef.current) state.pushToast('success', t('agent_page_refresh_done'));
    } catch (error) {
      if (mountedRef.current) setActionError(`刷新接口列表失败：${error instanceof Error ? error.message : String(error)}`);
    } finally {
      if (mountedRef.current) setRefreshing(false);
    }
  };

  const budget = budgetParts(session?.budget);
  const budgetText = budget.context
    ? (budget.iterations
      ? t('agent_page_budget').replace('{context}', budget.context).replace('{iterations}', budget.iterations)
      : t('agent_page_budget_context').replace('{context}', budget.context))
    : '';
  // 预算明细：以前只显示上下文总量，用户看不到还能塞多少、输出上限多高。
  const budgetDetail = budget.usable && budget.output && budget.messages
    ? t('agent_page_budget_detail')
      .replace('{usable}', budget.usable)
      .replace('{output}', budget.output)
      .replace('{messages}', budget.messages)
    : '';
  const runningProgress = session && session.status !== 'idle' ? lastRunningProgress(session) : undefined;
  const stageLabelKey = stageKey(session?.stage || runningProgress?.stage || '');
  const stagePercent = typeof runningProgress?.percent === 'number' && Number.isFinite(runningProgress.percent)
    ? clampPercent(runningProgress.percent)
    : null;
  const stageDetail = runningProgress?.detail ?? '';
  const currentPlanStep = planCurrentStep(latestPlanSteps(session?.messages));
  const showStageStrip = Boolean(
    session && (
      (session.status !== 'idle' && (stageLabelKey || stagePercent !== null || stageDetail))
      || currentPlanStep
    ),
  );
  const metrics = metricsParts(session?.metrics);
  const lastAssistant = latestAssistantMessage(session?.messages);
  const showContinue = canContinueAfterMaxIterations({
    sessionStatus: session?.status,
    connected,
    message: lastAssistant,
  });
  // 状态栏只在有数据时出现：还没跑过任务就不该显示「0 轮 0 步」。
  const showMetricsStrip = metrics.hasData;

  const canEscStop = connected
    && session?.status === 'running'
    && !confirmation
    && !pending
    && !settingsOpen
    && !historyOpen
    && !traceBrowse
    && !resetDialog
    && !historyDelete;

  useEffect(() => {
    if (!canEscStop) return;
    const insideOverlay = (node: EventTarget | null) =>
      node instanceof Element && Boolean(node.closest('.ant-select, .ant-select-dropdown, .ant-popover, .ant-dropdown, .ant-modal-root'));
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.repeat || event.isComposing || event.keyCode === 229) return;
      const root = workspaceRef.current;
      const active = document.activeElement;
      const focusedHere = active === document.body || (active instanceof Node && Boolean(root?.contains(active)));
      if (!focusedHere) return;
      if (insideOverlay(event.target) || insideOverlay(active)) return;
      event.preventDefault();
      stopAgentRef.current();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => { window.removeEventListener('keydown', onKeyDown); };
  }, [canEscStop]);

  useEffect(() => {
    setQueuedMessages([]);
    setQueuePaused(false);
  }, [session?.session_id]);

  useEffect(() => {
    if (!canAutoSendQueuedMessage({
      connected,
      sessionStatus: session?.status,
      confirmation,
      pending,
      paused: queuePaused,
      queueLength: queuedMessages.length,
    })) return;
    if (queueSendLock.current || !platform || loadError || state.saving) return;
    const { next, rest } = dequeueAgentMessage(queuedMessages);
    if (!next) return;
    queueSendLock.current = true;
    const content = next.text || (next.attachments.length ? t('agent_page_image_only_message') : '');
    const paths = next.attachments
      .map(item => (item && typeof item === 'object' && 'path' in item ? String((item as AgentAttachment).path) : ''))
      .filter(Boolean);
    void perform(() => api.sendAgentMessage(content, thinking, paths)).then(sent => {
      if (sent && mountedRef.current) setQueuedMessages(rest);
      queueSendLock.current = false;
    });
  }, [connected, session?.status, confirmation, pending, queuePaused, queuedMessages, platform, loadError, state.saving, thinking, t]);

  let latestPlanKey = '';
  if (session?.messages.length) {
    outer: for (let mi = session.messages.length - 1; mi >= 0; mi -= 1) {
      const msg = session.messages[mi];
      const msgTools = msg.tools ?? [];
      for (let ti = msgTools.length - 1; ti >= 0; ti -= 1) {
        const candidate = msgTools[ti];
        const candidateTone = toolStatusInfo(candidate).tone;
        if ((candidateTone === 'done' || candidateTone === 'running') && planSteps(candidate)) {
          latestPlanKey = `${msg.id}:${ti}`;
          break outer;
        }
      }
    }
  }
  const settingsPanel = (
    <div className="agent-settings-panel">
      {budgetText ? <p className="agent-budget">{budgetText}</p> : null}
      {budgetDetail ? <p className="agent-budget">{budgetDetail}</p> : null}
      <Button block icon={<RefreshCw size={14} strokeWidth={1.75} />} loading={refreshing} disabled={!connected} onClick={() => void refreshPlatforms()}>
        {t('agent_page_settings_refresh')}</Button>
      <Button block onClick={() => { setSettingsOpen(false); onOpenPlatforms(); }}>{t('agent_page_manage_platforms')}</Button>
      <Checkbox
        checked={!unpackAutoConfirm}
        disabled={!connected || state.saving}
        onChange={event => { void state.setSetting('agent_unpack_auto_confirm', !event.target.checked); }}
      >
        {t('agent_page_settings_unpack_confirm')}</Checkbox>
      <Checkbox
        checked={fullAccess}
        disabled={!connected || state.saving}
        title={t('agent_page_settings_full_access_hint')}
        onChange={event => { void state.setSetting('agent_full_access', event.target.checked); }}
      >
        {t('agent_page_settings_full_access')}</Checkbox>
      <p className="agent-budget">{t('agent_page_settings_full_access_hint')}</p>
    </div>
  );

  return (
    <div className="agent-workspace" ref={workspaceRef}>
      <header className="agent-topbar">
        <div className="agent-identity">
          <span className="agent-avatar" aria-hidden="true">
            <Bot size={18} strokeWidth={1.75} />
          </span>
          <div className="agent-heading">
            <div className="agent-title-row">
              <h1 className="agent-title">{t('agent_page_title')}</h1>
              <span className="agent-status" data-state={runStatus}>{runStatusText}</span>
            </div>
            <span
              className="agent-project-pill"
              data-state={projectPath ? 'ready' : 'unset'}
              title={projectPath || t('agent_page_project_unset_hint')}
            >
              <span className="agent-project-dot" aria-hidden="true" />
              <span className="agent-project-label">{projectLabel}</span>
            </span>
          </div>
        </div>
        <div className="agent-controls">
          <label className="agent-select">
            <span>{t('agent_page_platform_short')}</span>
            <Select
              style={{ width: 190, maxWidth: '100%' }}
              popupMatchSelectWidth={false}
              aria-label={t('agent_page_platform')}
              allowClear={false}
              value={platform ? String(platformId) : '-1'}
              disabled={!connected || busy || pending || state.saving}
              // 与 Qt5 下拉一致显示「名称 [格式]」，便于区分同名模型的不同协议。
              options={[{ value: '-1', label: t('agent_page_platform_placeholder') }, ...platforms.map(entry => ({ value: String(entry.id), label: `${entry.name || entry.model || t('agent_page_platform_entry').replace('{id}', String(entry.id))} [${entry.api_format}]` }))]}
              onChange={value => {
                void state.setSetting('agent_platform', Number(value)).then(saved => {
                  if (saved && session?.messages.length) {
                    state.pushToast('info', t('agent_page_platform_switched'));
                  }
                });
              }}
            />
            {platformUnsupported ? (
              <span className="agent-select-hint" role="status">
                {t('agent_page_platform_machine_unsupported')}
              </span>
            ) : null}
          </label>
          <label className="agent-select">
            <span>{t('agent_page_thinking')}</span>
            <Select
              style={{ width: 120, maxWidth: '100%' }}
              aria-label={t('agent_page_thinking_level')}
              allowClear={false}
              value={thinking}
              disabled={!connected || busy || pending || state.saving}
              options={([['OFF', t('agent_page_thinking_off')], ['LOW', t('agent_page_thinking_low')], ['MEDIUM', t('agent_page_thinking_medium')], ['HIGH', t('agent_page_thinking_high')], ['MAX', t('agent_page_thinking_max')]] as const).map(([value, label]) => ({ value, label }))}
              onChange={value => { state.setSetting('agent_thinking_level', value); }}
            />
          </label>
          <div className="agent-control-actions">
            <Popover
              trigger="click"
              placement="bottomRight"
              title={t('agent_page_settings_title')}
              content={settingsPanel}
              open={settingsOpen}
              onOpenChange={setSettingsOpen}
            >
              <Button type="text" aria-label={t('agent_page_settings_title')} title={t('agent_page_settings_title')} icon={<Settings size={16} strokeWidth={1.75} />} />
            </Popover>
            <Popover
              trigger="click"
              placement="bottomRight"
              title={t('agent_page_history_title')}
              content={historyPanel}
              open={historyOpen}
              onOpenChange={next => {
                setHistoryOpen(next);
                if (next) void loadHistory();
              }}
            >
              <Button
                type="text"
                aria-label={t('agent_page_history_title')}
                title={t('agent_page_history_title')}
                icon={<History size={16} strokeWidth={1.75} />}
              />
            </Popover>
            <Button
              type="text"
              aria-label={t('llm_trace_recent')}
              title={t('llm_trace_recent')}
              icon={<ScrollText size={16} strokeWidth={1.75} />}
              onClick={() => setTraceBrowse(true)}
            />
            <Button
              type="primary"
              icon={<Plus size={14} strokeWidth={1.75} />}
              disabled={!connected || !session || pending || session.status === 'stopping' || !session.messages.length}
              onClick={() => setResetDialog(true)}
            >
              {t('agent_page_new_task')}</Button>
          </div>
        </div>
      </header>

      {loadError ? <Banner tone="error">{t('agent_page_load_failed')}{loadError} <Button type="default" size="small" onClick={() => setRetry(previous => previous + 1)}>{t('agent_page_retry')}</Button></Banner> : null}
      {actionError ? <Banner tone="error" onDismiss={() => setActionError('')}>{actionError}</Banner> : null}
      {connected && !platform ? (
        <Banner tone="info">
          {t('agent_page_platform_hint')}<Button type="link" size="small" onClick={onOpenPlatforms}>{t('agent_page_manage_platforms')}</Button>
        </Banner>
      ) : null}

      <div className="agent-chat-frame">
        <div ref={chatRef} className="agent-chat" role="log" aria-label={t('agent_page_chat')} aria-live="off" onScroll={() => {
          const chat = chatRef.current;
          if (!chat) return;
          followRef.current = chat.scrollHeight - chat.scrollTop - chat.clientHeight < FOLLOW_THRESHOLD;
          setShowLatest(!followRef.current);
        }}>
          {!session?.messages.length ? (
            <div className="agent-empty">
              <span className="agent-empty-icon" aria-hidden="true">
                <Bot size={28} strokeWidth={1.75} />
              </span>
              <h2>{t('agent_page_empty_title')}</h2>
              <p>{t('agent_page_empty_description')}</p>
              {!projectPath ? <p className="agent-empty-hint">{t('agent_page_empty_hint')}</p> : null}
              <section className="agent-onekey">
                <h3>{t('agent_page_onekey_title')}</h3>
                <p>{t('agent_page_onekey_desc')}</p>
                <Button
                  type="primary"
                  disabled={!canOnekey}
                  onClick={() => {
                    const prompt = t('agent_page_onekey_prompt');
                    setDraft(prompt);
                    void send(prompt);
                  }}
                >
                  {t('agent_page_onekey_action')}</Button>
              </section>
              <div className="agent-suggestions">
                {SUGGESTIONS.map(item => (
                  <button
                    type="button"
                    key={item.text}
                    className="agent-suggestion"
                    title={t(item.description)}
                    disabled={busy}
                    onClick={() => {
                      setDraft(t(item.text));
                      // 与 Qt5 一致：填入后聚焦并全选，便于直接发送或改写。
                      requestAnimationFrame(() => { inputRef.current?.focus(); inputRef.current?.select(); });
                    }}
                  >
                    <span className="agent-suggestion-copy">
                      <span className="agent-suggestion-text">{t(item.text)}</span>
                      <span className="agent-suggestion-desc">{t(item.description)}</span>
                    </span>
                    <span className="agent-suggestion-arrow" aria-hidden="true">↗</span>
                  </button>
                ))}
              </div>
            </div>
          ) : session.messages.map(message => {
            const label = statusLabel(t, message.status);
            return (
              <article className="agent-message" data-role={message.role} data-status={message.status} key={message.id}>
                <div className="agent-message-meta">
                  <strong>{message.role === 'user' ? t('agent_page_user_label') : 'Agent'}</strong>
                  {label ? <span className="agent-message-status" data-status={message.status}>{label}</span> : null}
                </div>
                {message.reasoning ? (
                  <details
                    className="agent-detail"
                    open={thinkingOpen[message.id] ?? message.status === 'running'}
                    onToggle={event => {
                      const nextOpen = event.currentTarget.open;
                      setThinkingOpen(current => current[message.id] === nextOpen ? current : { ...current, [message.id]: nextOpen });
                    }}
                  >
                    <summary>{t('agent_page_thinking_process')}</summary>
                    <div className="agent-plain-text">{message.reasoning}</div>
                  </details>
                ) : null}
                {(() => {
                  const tools = message.tools ?? [];
                  let imageHost = tools.length - 1;
                  for (let toolIndex = tools.length - 1; toolIndex >= 0; toolIndex -= 1) {
                    const name = tools[toolIndex].name;
                    if (name === 'view_image' || name === 'view_scene') {
                      imageHost = toolIndex;
                      break;
                    }
                  }
                  return tools.map((tool, index) => {
                  const info = toolStatusInfo(tool);
                  const steps = (info.tone === 'done' || info.tone === 'running') ? planSteps(tool) : null;
                  if (steps) {
                    const progress = planProgress(steps);
                    const isLatestPlan = latestPlanKey === `${message.id}:${index}`;
                    return (
                      <Fragment key={index}>
                        {tool.note ? <AgentMessageBody text={tool.note} onCopyError={reportCopyError} /> : null}
                        <details className="agent-detail agent-tool agent-plan-card" data-status={info.tone} open={isLatestPlan}>
                          <summary>
                            <span className="agent-tool-name" title={tool.name}>{TOOL_NAMES[tool.name] ? t(TOOL_NAMES[tool.name]) : tool.name}</span>
                            <span className="agent-tool-meta">
                              <span className="agent-plan-progress">{progress.done}/{progress.total}</span>
                              {(info.tone === 'done' || info.tone === 'failed') && formatToolSeconds(tool.seconds) ? (
                                <span className="agent-tool-seconds">{formatToolSeconds(tool.seconds)}</span>
                              ) : null}
                              <span className="agent-tool-status">{t(info.key)}</span>
                            </span>
                          </summary>
                          <ol className="agent-plan">
                            {steps.map((step, stepIndex) => (
                              <li key={`${step.id}-${stepIndex}`} data-status={step.status}>
                                <span className="agent-plan-badge">{t(`agent_page_plan_status_${step.status}` as TextKey)}</span>
                                <span className="agent-plan-body">
                                  <span className="agent-plan-title">{step.title}</span>
                                  {step.note ? <span className="agent-plan-note">{step.note}</span> : null}
                                </span>
                              </li>
                            ))}
                          </ol>
                        </details>
                      </Fragment>
                    );
                  }
                  return (
                    <Fragment key={index}>
                    {/* 模型调这批工具前说的话放在卡片上方，和工具按时间顺序排列。 */}
                    {tool.note ? <AgentMessageBody text={tool.note} onCopyError={reportCopyError} /> : null}
                    {/* 失败时默认展开，让错误原因直接可见；其余状态折叠，点击查看参数和结果。 */}
                    <details className="agent-detail agent-tool" data-status={info.tone} open={info.tone === 'failed'}>
                      <summary>
                        <span className="agent-tool-heading">
                          <span className="agent-tool-name" title={tool.name}>{TOOL_NAMES[tool.name] ? t(TOOL_NAMES[tool.name]) : tool.name}</span>
                          {toolArgSummary(tool.arguments) ? (
                            <span className="agent-tool-arg-summary" title={toolArgSummary(tool.arguments)}>{toolArgSummary(tool.arguments)}</span>
                          ) : null}
                        </span>
                        <span className="agent-tool-meta">
                          {(info.tone === 'done' || info.tone === 'failed') && formatToolSeconds(tool.seconds) ? (
                            <span className="agent-tool-seconds">{formatToolSeconds(tool.seconds)}</span>
                          ) : null}
                          <span className="agent-tool-status">{t(info.key)}</span>
                        </span>
                      </summary>
                      {tool.message ? <p className="agent-tool-message">{tool.message}</p> : null}
                      {tool.status === 'running' && tool.progress ? (
                        <div className="agent-tool-progress">
                          <div className="agent-tool-progress-meta">
                            <span>{Math.round(clampPercent(tool.progress.percent))}%</span>
                            {tool.progress.detail ? <span>{tool.progress.detail}</span> : null}
                          </div>
                          <ProgressTrack percent={tool.progress.percent} label={t('agent_page_tool_progress')} />
                        </div>
                      ) : null}
                      {!tool.message && tool.status === 'running' && !tool.progress ? <p className="agent-tool-message">{t('agent_page_tool_running_detail')}</p> : null}
                      {hasKeys(tool.arguments) ? (
                        <>
                          <span className="agent-tool-label">{t('agent_page_tool_arguments')}</span>
                          <pre>{JSON.stringify(tool.arguments, null, 2)}</pre>
                        </>
                      ) : null}
                      {hasKeys(tool.data) ? (
                        <>
                          <span className="agent-tool-label">{t('agent_page_tool_result')}</span>
                          <pre>{JSON.stringify(tool.data, null, 2)}</pre>
                        </>
                      ) : null}
                      {index === imageHost ? <MessageImages images={message.tool_images} direct /> : null}
                    </details>
                    </Fragment>
                  );
                });
                })()}
                <MessageImages images={message.images} />
                {message.role === 'assistant' && contextCompactedNotice(message, t('agent_page_context_compacted')) ? (
                  <div className="agent-context-compacted" role="status">
                    {contextCompactedNotice(message, t('agent_page_context_compacted'))}
                  </div>
                ) : null}
                {message.role === 'assistant' ? <AgentMessageBody text={message.content} onCopyError={reportCopyError} /> : <div className="agent-plain-text">{message.content}</div>}
                {message.status === 'running' && !message.content ? (
                  <span className="agent-processing">
                    <span className="agent-processing-dots" aria-hidden="true"><i /><i /><i /></span>
                    {confirmation ? t('agent_page_waiting_confirmation') : t('agent_page_running')}
                  </span>
                ) : null}
                {/* 主动停止/拒绝属于正常结束（Qt5 不追加错误条），用中性色提示，失败才用错误色。 */}
                {message.error ? <div className="agent-message-error" role="status" data-tone={message.status === 'cancelled' ? 'cancelled' : 'failed'}>{message.error}</div> : null}
                {showContinue && lastAssistant && message.id === lastAssistant.id ? (
                  <Button
                    type="primary"
                    size="small"
                    className="agent-continue"
                    disabled={!connected || busy || pending || !platform || Boolean(loadError)}
                    onClick={() => { void send(t('agent_page_continue_prompt')); }}
                  >
                    {t('agent_page_continue')}
                  </Button>
                ) : null}
                {message.role === 'assistant' && message.content ? (
                  <button
                    type="button"
                    className="agent-copy"
                    onClick={() => {
                      void navigator.clipboard.writeText(message.content)
                        .then(() => state.pushToast('success', t('agent_page_copied')))
                        .catch(() => state.pushToast('error', t('agent_page_copy_failed')));
                    }}
                  >
                    {t('agent_page_copy')}</button>
                ) : null}
              </article>
            );
          })}
        </div>
        {showLatest && session?.messages.length ? (
          <Button
            className="agent-scroll-latest"
            shape="circle"
            aria-label={t('agent_page_scroll_latest')}
            title={t('agent_page_scroll_latest')}
            icon={<ArrowDown size={16} strokeWidth={1.75} />}
            onClick={scrollToLatest}
          />
        ) : null}
      </div>

      {showStageStrip ? (
        <div className="agent-stage-strip" role="status">
          {stageLabelKey ? <strong>{t(stageLabelKey as TextKey)}</strong> : null}
          {stagePercent !== null ? <span className="agent-stage-percent">{Math.round(stagePercent)}%</span> : null}
          {stagePercent !== null ? <ProgressTrack percent={stagePercent} label={t('agent_page_stage_strip')} /> : null}
          {stageDetail ? <span className="agent-stage-detail" title={stageDetail}>{stageDetail}</span> : null}
          {currentPlanStep ? (
            <span className="agent-stage-plan" title={currentPlanStep.title}>
              {t('agent_page_plan_current_step').replace('{title}', currentPlanStep.title || '')}
            </span>
          ) : null}
        </div>
      ) : null}

      {showMetricsStrip ? (
        <div className="agent-metrics-strip" role="status">
          <span className="agent-metrics-rounds">
            {metrics.steps > 0
              ? t('agent_page_metrics_rounds_steps')
                .replace('{rounds}', String(metrics.rounds))
                .replace('{steps}', String(metrics.steps))
              : t('agent_page_metrics_rounds').replace('{rounds}', String(metrics.rounds))}
          </span>
          {metrics.tokensPerSecond > 0 ? (
            <span className="agent-metrics-item">
              {t('agent_page_metrics_throughput').replace('{speed}', String(Math.round(metrics.tokensPerSecond)))}
            </span>
          ) : null}
          {metrics.lastRoundSeconds > 0 ? (
            <span className="agent-metrics-item">
              {t('agent_page_metrics_last_round').replace('{seconds}', formatToolSeconds(metrics.lastRoundSeconds).replace(/s$/, ''))}
            </span>
          ) : null}
          {metrics.requests > 0 ? (
            <span className="agent-metrics-item">
              {t('agent_page_metrics_requests').replace('{count}', String(metrics.requests))}
            </span>
          ) : null}
          {metrics.inputTokens && metrics.outputTokens ? (
            <span className="agent-metrics-item">
              {t('agent_page_metrics_io')
                .replace('{input}', metrics.inputTokens)
                .replace('{output}', metrics.outputTokens)}
            </span>
          ) : null}
          {metrics.totalTokens ? (
            <span className="agent-metrics-item">
              {t('agent_page_metrics_total').replace('{total}', metrics.totalTokens)}
            </span>
          ) : null}
          {metrics.cacheHitPercent !== null ? (
            <span className="agent-metrics-item">
              {t('agent_page_metrics_cache').replace('{percent}', String(metrics.cacheHitPercent))}
            </span>
          ) : null}
          {metrics.contextPercent > 0 ? (
            <span className="agent-metrics-item agent-metrics-context" title={t('agent_page_metrics_context_title')}>
              <ProgressTrack percent={metrics.contextPercent} label={t('agent_page_metrics_context_title')} />
              <span>{metrics.contextPercent}%</span>
            </span>
          ) : null}
        </div>
      ) : null}

      {confirmation && isAskUserConfirmation(confirmation) ? (() => {
        const locked = !connected || pending;
        const options = askUserOptions(confirmation);
        const question = String(confirmation.question || confirmation.arguments?.question || '');
        return (
          <section className="agent-confirmation agent-ask-user" aria-label={t('agent_page_ask_user_aria')}>
            <div className="agent-confirmation-copy">
              <strong>{t('agent_page_ask_user_title')}</strong>
              <p>{question}</p>
            </div>
            {options.length ? (
              <div className="agent-ask-user-options">
                {options.map(option => (
                  <Button key={option} disabled={locked || expired} onClick={() => void submitAskUser(confirmation, option)}>
                    {option}
                  </Button>
                ))}
              </div>
            ) : null}
            <textarea
              aria-label={t('agent_page_ask_user_placeholder')}
              placeholder={t('agent_page_ask_user_placeholder')}
              value={askUserDraft}
              disabled={locked || expired}
              rows={3}
              onChange={event => setAskUserDraft(event.target.value)}
            />
            <div className="agent-confirmation-actions">
              <span role="timer" aria-live="off">
                {expired ? t('agent_page_confirmation_expired') : t('agent_page_remaining').replace('{time}', formatRemaining(remaining))}
              </span>
              <Button type="default" disabled={locked || expired} onClick={() => void submitAskUser(confirmation, '')}>
                {t('agent_page_ask_user_skip')}
              </Button>
              <Button type="primary" disabled={locked || expired} onClick={() => void submitAskUser(confirmation, askUserDraft)}>
                {t('agent_page_ask_user_submit')}
              </Button>
            </div>
          </section>
        );
      })() : confirmation ? (() => {
        const summary = confirmationSummary(t, confirmation);
        const locked = !connected || pending;
        return (
          <section className="agent-confirmation" aria-label={t('agent_page_confirmation_aria')}>
            <div className="agent-confirmation-copy">
              <strong>{summary.title}</strong>
              <p>{summary.note}{t('agent_page_confirmation_note')}</p>
            </div>
            {summary.facts.length ? (
              <dl className="agent-confirmation-facts">
                {summary.facts.map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd title={value}>{value || '—'}</dd>
                  </div>
                ))}
              </dl>
            ) : null}
            <details className="agent-detail" open={!summary.facts.length}>
              <summary>{t('agent_page_execution_arguments')}</summary>
              <pre>{JSON.stringify({ arguments: confirmation.arguments, context: confirmation.data }, null, 2)}</pre>
            </details>
            <div className="agent-confirmation-actions">
              {confirmation.name === 'unpack_rpa_files' ? (
                <Checkbox checked={dontAskUnpack} disabled={locked || autoApprove} onChange={event => setDontAskUnpack(event.target.checked)}>
                  {t('agent_page_unpack_dont_ask')}</Checkbox>
              ) : null}
              <span role="timer" aria-live="off">
                {autoApprove && pending ? t('agent_page_auto_unpack_confirming') : expired ? t('agent_page_confirmation_expired') : t('agent_page_remaining').replace('{time}', formatRemaining(remaining))}
              </span>
              <Button type="default" disabled={locked || expired} onClick={() => void resolveConfirmation(confirmation, false)}>{t('agent_page_reject')}</Button>
              <Button type="primary" disabled={locked || expired} onClick={() => void resolveConfirmation(confirmation, true)}>{t('agent_page_confirm_run')}</Button>
            </div>
          </section>
        );
      })() : null}

      <form
        className="agent-composer"
        onSubmit={event => { event.preventDefault(); void send(); }}
        onDragOver={event => event.preventDefault()}
        onDrop={event => {
          event.preventDefault();
          void uploadDroppedFiles(Array.from(event.dataTransfer.files).filter(isImageFile));
        }}
        onPaste={event => {
          const files = Array.from(event.clipboardData.files).filter(isImageFile);
          if (!files.length) return;
          event.preventDefault();
          void uploadDroppedFiles(files);
        }}
      >
        {queuedMessages.length ? (
          <div className="agent-queue" role="status">
            <div className="agent-queue-head">
              <strong>{t('agent_page_queue_count').replace('{count}', String(queuedMessages.length))}</strong>
              {queuePaused ? <span>{t('agent_page_queue_paused')}</span> : null}
              <Button type="link" size="small" onClick={() => setQueuedMessages([])}>{t('agent_page_queue_clear')}</Button>
              {queuePaused && session?.status === 'idle' ? (
                <Button type="link" size="small" onClick={() => setQueuePaused(false)}>{t('agent_page_queue_resume')}</Button>
              ) : null}
            </div>
            {queuedMessages.map(item => (
              <div className="agent-queue-row" key={item.id}>
                <span title={item.text}>{item.text || t('agent_page_image_only_message')}</span>
                <Button type="text" size="small" onClick={() => setQueuedMessages(current => removeQueuedAgentMessage(current, item.id))}>
                  {t('agent_page_queue_remove')}
                </Button>
              </div>
            ))}
          </div>
        ) : null}
        {attachments.length && session ? (
          <div className="agent-attachments">
            {attachments.map(item => (
              <div className="agent-attachment" key={item.path}>
                <img alt={item.name} title={item.name} src={attachmentPreview(session.session_id, item.path)} />
                <button
                  type="button"
                  aria-label={item.name}
                  onClick={() => setAttachments(current => current.filter(entry => entry.path !== item.path))}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        ) : null}
        <textarea
          ref={inputRef}
          aria-label={t('agent_page_input_aria')}
          placeholder={t('agent_page_input_placeholder')}
          value={draft}
          maxLength={16000}
          rows={3}
          onChange={event => setDraft(event.target.value)}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
              event.preventDefault();
              void send();
            }
          }}
        />
        <div className="agent-composer-footer">
          <span role="status">
            {!connected
              ? t('agent_page_hint_offline')
              : session?.status === 'stopping'
                ? t('agent_page_hint_stopping')
                : confirmation
                  ? t('agent_page_hint_confirmation')
                  : busy
                    ? t('agent_page_hint_busy')
                    : !platform
                      ? t('agent_page_hint_no_platform')
                      : t('agent_page_send_hint')}
          </span>
          <span className="agent-composer-actions">
            <Button
              type="default"
              icon={<ImagePlus size={14} strokeWidth={1.75} />}
              disabled={!connected || session === null || !!loadError || pending}
              onClick={() => void attachFromDialog()}
            >
              {t('agent_page_attach_image')}
            </Button>
            {busy ? (
              <Button
                type="default"
                disabled={!connected || pending || session?.status === 'stopping'}
                onClick={() => {
                  setQueuePaused(true);
                  void perform(api.stopAgent);
                }}
                icon={<Square size={14} strokeWidth={1.75} />}
              >
                {t('agent_page_stop')}</Button>
            ) : null}
            <Button htmlType="submit" disabled={!canSubmit}>
              {pending ? t('agent_page_sending') : busy ? t('agent_page_queue') : t('agent_page_send')}
            </Button>
          </span>
        </div>
      </form>

      {resetDialog ? (
        <Dialog
          title={t('agent_page_new_task_title')}
          confirmText={t('agent_page_new_task_confirm')}
          onCancel={() => setResetDialog(false)}
          onConfirm={startNewTask}
        >
          {busy ? t('agent_page_new_task_running') : t('agent_page_new_task_idle')}{t('agent_page_new_task_keep_files')}</Dialog>
      ) : null}

      {historyDelete ? (
        <Dialog
          title={t('agent_page_history_delete_title')}
          confirmText={t('agent_page_history_delete_confirm')}
          onCancel={() => setHistoryDelete(null)}
          onConfirm={() => { void removeHistory(historyDelete); }}
        >
          {t('agent_page_history_delete_body')}</Dialog>
      ) : null}
      <LlmTraceModal traceId={null} browse={traceBrowse} caller="agent" onClose={() => setTraceBrowse(false)} t={t} />
    </div>
  );
}
