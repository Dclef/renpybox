/** 项目资料工作台：手动编辑保存在项目资产仓库，提示词预览复用真实构造器。 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Checkbox, Dropdown, Form, Input, Progress, Select, Spin, Tabs, Tag } from 'antd';

import { cancelJob, getStoryBlueprintReadiness, request } from '../api';
import { useT, type TextKey } from '../i18n';
import type { PageKey } from '../nav';
import type { JobSnapshot, StoryBlueprintReadiness } from '../types';
import type { AppState } from '../useAppState';
import { Banner, Dialog, Empty, PageHeader, SettingsGroup, Switch } from '../ui';
import { LlmTraceModal } from './LlmTraceModal';
import { CharacterImportModal, type CharacterImportSource } from './workbench/CharacterImportModal';
import { RelationGraphTab } from './workbench/RelationGraphTab';
import { isLikelyCharacter } from './workbench/relationGraph';
import { countInferablePairs, resolveDraftNotice } from './workbench/workbenchDrafts.mjs';
import type { CharacterAvatar, CharacterRelation } from './workbench/relationGraph';

interface CharacterCard {
  id: string;
  name: string;
  name_translation: string;
  aliases: string[];
  match_keywords: string[];
  identity: string;
  personality: string;
  speech_style: string;
  relationship_notes: string;
  prompt_notes: string;
  sample_lines: string[];
  enabled: boolean;
  is_primary: boolean;
  // 以下四项由扫描/模型同步，老载荷可能整块缺失（后端无头像时给 null），图谱页自己会兜底。
  faction?: string | null;
  relations?: CharacterRelation[] | null;
  co_occurrence?: Record<string, number> | null;
  avatar?: CharacterAvatar | null;
}
interface EditableAssets {
  worldbook: Record<string, string>;
  characters: CharacterCard[];
  worldbook_enabled: boolean;
  characters_enabled: boolean;
}
interface WorkbenchSnapshot extends EditableAssets {
  storage_key: string;
  revision: number;
  worldbook_draft: Record<string, string>;
  character_drafts: CharacterCard[];
}
/** AI 复核 / 推断关系的返回：写回后的新快照 + 采纳/否决条数 + 这次花掉的 token。 */
interface RelationReviewResult {
  ok: boolean;
  mode?: 'review' | 'infer';
  applied: number;
  rejected: number;
  think?: string;
  usage: { prompt_tokens: number; completion_tokens: number };
  snapshot: WorkbenchSnapshot;
}
/** AI 清洗角色的返回：判定数 / 丢掉几个 / 被补上阵营标记者，以及新快照。 */
interface CharacterCleanResult {
  ok: boolean;
  judged: number;
  dropped: number;
  enriched: number;
  think?: string;
  usage: { prompt_tokens: number; completion_tokens: number };
  snapshot: WorkbenchSnapshot;
}
/** 模型请求的实时进度（后端 /api/workbench/activity）。 */
interface AiActivity {
  active: boolean;
  label: string;
  trace_id?: string;
  think: string;
  content: string;
  elapsed: number;
  idle: number;
}
interface PromptPreview {
  matched_names: string[];
  world_context: string;
  character_context: string;
  context: string;
}

type AnalysisAction = 'scan' | 'all' | 'worldbook' | 'characters';
type AnalysisScope = 'current' | 'full';
interface AnalysisJob extends JobSnapshot { cancel_requested?: boolean }
interface AnalysisResult {
  storage_key: string;
  action: AnalysisAction;
  scope: AnalysisScope;
  message?: string;
  worker_active?: boolean;
  worldbook_fields?: number;
  character_count?: number;
  trace_id?: string;
  trace_ids?: string[];
}

function analysisResult(job: AnalysisJob | null): AnalysisResult | null {
  return job?.result && typeof job.result === 'object' ? job.result as AnalysisResult : null;
}
function analysisRunning(job: AnalysisJob | null): boolean {
  return Boolean(job && (job.status === 'pending' || job.status === 'running' || analysisResult(job)?.worker_active));
}

type TabKey = 'overview' | 'worldbook' | 'characters' | 'preview' | 'graph';
const TABS: { key: TabKey; label: string }[] = [
  { key: 'overview', label: '概览' }, { key: 'worldbook', label: '世界观' },
  { key: 'characters', label: '角色卡' }, { key: 'preview', label: '提示词预览' },
  { key: 'graph', label: '关系图谱' },
];
const WORLD_FIELDS = [
  ['project_name', '项目名称'], ['genre', '作品类型'], ['setting_summary', '背景摘要'],
  ['tone_style', '整体语气'], ['era_background', '时代与环境'], ['narrative_rules', '叙事规则'],
  ['format_rules', '格式规则'], ['spoiler_notes', '剧透备注'], ['reference_notes', '补充参考'],
] as const;
const CHARACTER_FIELDS = [
  ['name', '角色名称'], ['name_translation', '推荐译名'], ['identity', '身份与经历'],
  ['personality', '性格'], ['speech_style', '说话风格'], ['prompt_notes', '翻译提示'],
  ['aliases', '别名'], ['match_keywords', '匹配关键词'], ['relationship_notes', '关系备注'],
  ['sample_lines', '台词示例'],
] as const;
const LIST_FIELDS = new Set(['aliases', 'match_keywords', 'sample_lines']);

function editable(snapshot: WorkbenchSnapshot): EditableAssets {
  // 扩展世界观字段由后端保留，表单只编辑原工作台公开的九个字段。
  // 载荷缺字段时（后端异常）按空对象/空数组兜底，否则渲染期会抛 TypeError 把整页打到 ErrorBoundary。
  const worldbook = snapshot.worldbook ?? {};
  return {
    worldbook: Object.fromEntries(WORLD_FIELDS.map(([key]) => [key, String(worldbook[key] ?? '')])),
    characters: structuredClone(snapshot.characters ?? []),
    worldbook_enabled: snapshot.worldbook_enabled,
    characters_enabled: snapshot.characters_enabled,
  };
}
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);

export function WorkbenchPage(props: { state: AppState; onDirtyChange?: (dirty: boolean) => void; onNavigate?: (page: PageKey) => void }) {
  const { state, onDirtyChange, onNavigate } = props;
  const t = useT();
  const [tab, setTab] = useState<TabKey>('overview');
  const [snapshot, setSnapshot] = useState<WorkbenchSnapshot | null>(null);
  const [draft, setDraft] = useState<EditableAssets | null>(null);
  const [selectedId, setSelectedId] = useState('');
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [confirm, setConfirm] = useState<'delete' | 'reload' | 'apply' | 'analysis' | 'remove-all' | 'relations' | 'clean' | 'infer' | null>(null);
  /** 最近一次 AI 调用的思考内容：模型返回里带着，展示出来方便核对结论怎么来的。 */
  const [aiThink, setAiThink] = useState('');
  /** 正在跑的模型请求的实时输出，等待期间每秒刷一次。 */
  const [activity, setActivity] = useState<AiActivity | null>(null);
  const [traceModalId, setTraceModalId] = useState<string | null>(null);
  const [importSource, setImportSource] = useState<CharacterImportSource>(null);
  const [forceRescan, setForceRescan] = useState(false);
  const [snapshotProjectKey, setSnapshotProjectKey] = useState('');
  const [analysisAction, setAnalysisAction] = useState<Exclude<AnalysisAction, 'scan'>>('all');
  const [analysisScope, setAnalysisScope] = useState<AnalysisScope>('current');
  const [analysisJob, setAnalysisJob] = useState<AnalysisJob | null>(null);
  const [analysisChecking, setAnalysisChecking] = useState(true);
  const [analysisError, setAnalysisError] = useState('');
  const [analysisPollError, setAnalysisPollError] = useState('');
  const [cancelling, setCancelling] = useState(false);
  const analysisSequence = useRef(0);
  const analysisJobRef = useRef<AnalysisJob | null>(null);
  const refreshedJob = useRef('');
  const snapshotRef = useRef<WorkbenchSnapshot | null>(null);
  const engineStatusRef = useRef(state.translation.engine_status);
  const busyRef = useRef(false);
  const [sample, setSample] = useState('');
  /** 项目体检：解包 → 绑工程 → 有没有 .rpy，决定关系图谱给哪种引导。 */
  const [readiness, setReadiness] = useState<StoryBlueprintReadiness | null>(null);
  const [preview, setPreview] = useState<PromptPreview | null>(null);
  const sequence = useRef(0);
  const dirtyRef = useRef(false);
  const projectRef = useRef('');
  const projectKey = JSON.stringify([state.project?.renpy_project_path, state.project?.renpy_tl_folder,
    state.settings?.values.input_folder, state.settings?.values.output_folder]);
  projectRef.current = projectKey;
  const dirty = Boolean(snapshot && draft && JSON.stringify(editable(snapshot)) !== JSON.stringify(draft));
  dirtyRef.current = dirty;
  // 后端 _snapshot() 总是带 worldbook_draft/character_drafts，但载荷意外缺字段时不能让整页崩掉。
  const hasDrafts = Boolean(snapshot && (Object.values(snapshot.worldbook_draft ?? {}).some(Boolean) || (snapshot.character_drafts ?? []).length));
  busyRef.current = busy || loading;
  snapshotRef.current = snapshot;
  analysisJobRef.current = analysisJob;
  engineStatusRef.current = state.translation.engine_status;
  const projectCurrent = snapshotProjectKey === projectKey;
  const analysisActive = analysisRunning(analysisJob);
  const cancellationRequested = analysisActive && (cancelling || analysisJob?.cancel_requested);
  const mutationBlocked = busy || loading || !projectCurrent || analysisActive;
  const canAnalyze = Boolean(snapshot && !mutationBlocked && !dirty && !analysisChecking
    && state.link === 'open' && state.translation.engine_status === 'IDLE'
    && !state.translation.stop_barrier && !state.translation.single_tasks);
  const visibleCharacters = draft?.characters.filter((card) =>
    [card.name, card.name_translation, ...card.aliases, ...card.match_keywords]
      .join(' ').toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())) ?? [];
  const selected = draft?.characters.find((card) => card.id === selectedId);
  const worldCount = draft ? Object.values(draft.worldbook).filter((text) => text.trim()).length : 0;
  // 图谱要能直接看扫描结果：扫描出来的角色先进「待审核草稿」，得先去角色卡页点「应用草稿」
  // 才有正式资料。但那一步不好撤回，而看图正是审核前最需要做的事，所以这里把草稿也并进来。
  // 同 id 以正式资料为准；正式资料里没有的草稿会在图谱里以「草稿」标注。
  // 实时面板优先显示「正在跑的那次」，跑完再用结果里带回来的完整思考。
  const liveRunning = Boolean(activity?.active);
  const liveThink = activity?.think ?? '';
  const liveContent = activity?.content ?? '';
  const liveElapsed = activity?.elapsed ?? 0;
  const liveIdle = activity?.idle ?? 0;
  // 清洗的对象是扫描产物，也就是「待审核草稿」，不是用户已经确认过的正式资料。
  const draftPendingCount = (snapshot?.character_drafts ?? []).filter((card) => isLikelyCharacter(card)).length;
  // AI 复核只处理「有源码证据的规则边」：同一对人只算一次，和 backend 的去重口径一致。
  const ruleEdgePairs = useMemo(() => {
    const seen = new Set<string>();
    for (const card of draft?.characters ?? []) {
      for (const relation of card.relations ?? []) {
        if (String(relation.source ?? '').toLowerCase() !== 'rule') continue;
        seen.add(`${String(card.name).toLocaleLowerCase()}->${String(relation.target).toLocaleLowerCase()}`);
      }
    }
    return seen.size;
  }, [draft?.characters]);
  const graphCharacters = useMemo(() => {
    const saved = draft?.characters ?? [];
    const known = new Set(saved.map((card) => card.id));
    const pending = (snapshot?.character_drafts ?? [])
      .filter((card) => card.id && !known.has(card.id) && isLikelyCharacter(card));
    return [...saved, ...pending];
  }, [draft?.characters, snapshot?.character_drafts]);
  // 「AI 推断关系」的候选：同场共现、且没被人工/否决边挡路的角色对（口径与后端一致）。
  // 规则边一条都没有时，这是唯一能在图谱里看到关系的路，所以按钮必须跟着这个数走。
  const inferablePairs = useMemo(() => countInferablePairs(graphCharacters), [graphCharacters]);

  useEffect(() => { onDirtyChange?.(dirty); }, [dirty, onDirtyChange]);
  useEffect(() => () => { onDirtyChange?.(false); }, [onDirtyChange]);

  const adopt = useCallback((next: WorkbenchSnapshot) => {
    // 载荷缺字段（后端异常/老版本）时按空数组兜底，否则这里会抛 TypeError 让整页落到 ErrorBoundary。
    const characters = next.characters ?? [];
    setSnapshot(next);
    setSnapshotProjectKey(projectRef.current);
    setDraft(editable(next));
    setSelectedId((current) => characters.some((card) => card.id === current) ? current : characters[0]?.id ?? '');
    setPreview(null);
    setError('');
  }, []);

  const reload = useCallback(async () => {
    const current = ++sequence.current;
    const key = projectRef.current;
    setLoading(true);
    setError('');
    try {
      const next = await request<WorkbenchSnapshot>('/api/workbench');
      if (current === sequence.current && key === projectRef.current) adopt(next);
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally {
      if (current === sequence.current && key === projectRef.current) setLoading(false);
    }
  }, [adopt]);

  useEffect(() => {
    sequence.current += 1;
    analysisSequence.current += 1;
    analysisJobRef.current = null;
    refreshedJob.current = '';
    setAnalysisJob(null);
    setAnalysisChecking(true);
    setAnalysisError('');
    setAnalysisPollError('');
    setCancelling(false);
    setBusy(false);
    setLoading(false);
    setPreview(null);
    setConfirm(null);
    // 外部切换项目时保留手动编辑，用户可以先导出，再明确重新加载。
    if (dirtyRef.current) {
      setError('项目已变更，请先导出未保存的资料，再重新加载当前项目。');
    } else {
      setSnapshot(null);
      setDraft(null);
      void reload();
    }
    return () => { sequence.current += 1; analysisSequence.current += 1; };
  }, [reload, projectKey]);

  // 关系图谱的引导要按「卡在哪一步」说话，所以换项目就重新体检一次。
  useEffect(() => {
    let alive = true;
    void (async () => {
      try {
        const next = await getStoryBlueprintReadiness();
        if (alive) setReadiness(next);
      } catch {
        if (alive) setReadiness(null);
      }
    })();
    return () => { alive = false; };
  }, [projectKey, state.project]);

  useEffect(() => {
    if (!snapshotProjectKey || snapshotProjectKey !== projectKey || state.link !== 'open') return;
    let alive = true;
    let timer: number;
    const key = projectKey;
    const poll = async () => {
      const current = analysisSequence.current;
      const operation = sequence.current;
      const valid = () => alive && key === projectRef.current && current === analysisSequence.current;
      try {
        const { job } = await request<{ job: AnalysisJob | null }>('/api/workbench/analysis');
        if (!valid()) return;
        const result = analysisResult(job);
        if (job && result?.storage_key !== snapshotRef.current?.storage_key) return;
        const wasActive = analysisRunning(analysisJobRef.current);
        analysisJobRef.current = job;
        setAnalysisJob(job);
        setAnalysisPollError('');
        setAnalysisChecking(false);
        if (!analysisRunning(job)) setCancelling(false);
        if (analysisRunning(job) || wasActive || (job && engineStatusRef.current !== 'IDLE')) {
          await state.reloadTranslation();
        }
        if (job?.status === 'done' && !analysisRunning(job) && !busyRef.current && refreshedJob.current !== job.id) {
          const next = await request<WorkbenchSnapshot>('/api/workbench');
          if (!valid() || busyRef.current || operation !== sequence.current || next.storage_key !== snapshotRef.current?.storage_key) return;
          const previous = snapshotRef.current;
          if (previous && JSON.stringify(editable(previous)) === JSON.stringify(editable(next))) {
            // 正式资料未被外部更新时，只刷新草稿和版本，保留手工输入。
            setSnapshot({ ...previous, revision: next.revision, worldbook_draft: next.worldbook_draft, character_drafts: next.character_drafts });
          } else if (!dirtyRef.current) {
            adopt(next);
          } else {
            setError(t('workbench_external_update'));
          }
          refreshedJob.current = job.id;
          // 扫完之后体检信息可能变了（比如刚解包过、或换了目录），顺手刷一次，
          // 免得关系图谱还停在上一次的引导上。
          void getStoryBlueprintReadiness().then(setReadiness).catch(() => undefined);
        }
      } catch (failure) {
        if (valid()) {
          setAnalysisChecking(false);
          setAnalysisPollError(errorText(failure));
        }
      } finally {
        if (alive) timer = window.setTimeout(() => void poll(), 1500);
      }
    };
    void poll();
    return () => { alive = false; window.clearTimeout(timer); };
  }, [adopt, projectKey, snapshotProjectKey, state.link, state.reloadTranslation, t]);

  async function startAnalysis(action: AnalysisAction) {
    setConfirm(null);
    if (!snapshot || !canAnalyze) return;
    const current = ++analysisSequence.current;
    const key = projectRef.current;
    const storageKey = snapshot.storage_key;
    setBusy(true);
    setAnalysisError('');
    try {
      const { job } = await request<{ job: AnalysisJob }>('/api/workbench/analysis', {
        method: 'POST', body: JSON.stringify({ storage_key: storageKey, revision: snapshot.revision, action, scope: analysisScope, force_rescan: forceRescan }),
      });
      if (current !== analysisSequence.current || key !== projectRef.current) return;
      analysisJobRef.current = job;
      setAnalysisJob(job);
      refreshedJob.current = '';
      setCancelling(false);
      await state.reloadTranslation();
    } catch (failure) {
      if (current === analysisSequence.current && key === projectRef.current) setAnalysisError(errorText(failure));
    } finally {
      if (current === analysisSequence.current && key === projectRef.current) {
        analysisSequence.current += 1;
        setBusy(false);
      }
    }
  }

  async function cancelAnalysis() {
    if (!analysisJob || !analysisActive || cancellationRequested || state.link !== 'open') return;
    const current = ++analysisSequence.current;
    const key = projectRef.current;
    setCancelling(true);
    setAnalysisError('');
    try {
      const job = await cancelJob(analysisJob.id);
      if (current !== analysisSequence.current || key !== projectRef.current) return;
      analysisJobRef.current = job;
      setAnalysisJob(job);
      if (!analysisRunning(job)) setCancelling(false);
      await state.reloadTranslation();
    } catch (failure) {
      if (current === analysisSequence.current && key === projectRef.current) {
        setCancelling(false);
        setAnalysisError(errorText(failure));
      }
    } finally {
      if (current === analysisSequence.current && key === projectRef.current) analysisSequence.current += 1;
    }
  }

  async function save() {
    if (!snapshot || !draft || mutationBlocked) return;
    if (draft.characters.some((card) => !card.name.trim())) {
      setError('请填写每张角色卡的名称后再保存。');
      return;
    }
    const current = ++sequence.current;
    const key = projectRef.current;
    setBusy(true);
    setError('');
    try {
      const next = await request<WorkbenchSnapshot>('/api/workbench', {
        method: 'PATCH', body: JSON.stringify({ storage_key: snapshot.storage_key, revision: snapshot.revision, ...draft }),
      });
      if (current === sequence.current && key === projectRef.current) {
        adopt(next);
        state.pushToast('success', '项目资料已保存');
      }
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally { if (current === sequence.current && key === projectRef.current) setBusy(false); }
  }

  async function applyDrafts() {
    setConfirm(null);
    if (!snapshot || mutationBlocked || dirty) return;
    const current = ++sequence.current;
    const key = projectRef.current;
    setBusy(true);
    setError('');
    try {
      const next = await request<WorkbenchSnapshot>('/api/workbench/apply-drafts', {
        method: 'POST', body: JSON.stringify({ storage_key: snapshot.storage_key, revision: snapshot.revision }),
      });
      if (current === sequence.current && key === projectRef.current) {
        adopt(next);
        state.pushToast('success', '草稿已应用到正式项目资料');
      }
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally { if (current === sequence.current && key === projectRef.current) setBusy(false); }
  }

  useEffect(() => {
    if (!busy) { setActivity(null); return undefined; }
    let stopped = false;
    const tick = () => {
      // 只读快照，抢不到也不要打断主流程。
      request<AiActivity>('/api/workbench/activity')
        .then((snap) => { if (!stopped) setActivity(snap); })
        .catch(() => { /* 请求失败时保持上一次内容 */ });
    };
    tick();
    const timer = window.setInterval(tick, 1_200);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [busy]);

  async function cleanCharacters() {
    setConfirm(null);
    if (!snapshot || mutationBlocked || dirty) return;
    const current = ++sequence.current;
    const key = projectRef.current;
    setBusy(true);
    setError('');
    try {
      // 清洗只动「待审核草稿」，正式角色资料不碰：扫描是机械的，脏名字都在草稿里。
      const result = await request<CharacterCleanResult>('/api/workbench/characters/clean', {
        method: 'POST',
        body: JSON.stringify({ storage_key: snapshot.storage_key, revision: snapshot.revision }),
      });
      if (current === sequence.current && key === projectRef.current) {
        adopt(result.snapshot);
        setAiThink(result.think ?? '');
        const usage = result.usage ?? { prompt_tokens: 0, completion_tokens: 0 };
        state.pushToast('success', `角色清洗完成：判定 ${result.judged} 个，移除 ${result.dropped} 个非角色，补充资料 ${result.enriched} 个（${usage.prompt_tokens + usage.completion_tokens} tokens）`);
      }
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally { if (current === sequence.current && key === projectRef.current) setBusy(false); }
  }

  async function reviewRelations() {
    setConfirm(null);
    if (!snapshot || mutationBlocked || dirty) return;
    const current = ++sequence.current;
    const key = projectRef.current;
    setBusy(true);
    setError('');
    try {
      // 后端只复核有证据的规则边，模型只能确认/改写/否决，不能自己新增人物对。
      // 结果直接写回角色卡，所以返回的是新快照，本地草稿同步重建。
      const result = await request<RelationReviewResult>('/api/workbench/relations/analyze', {
        method: 'POST',
        body: JSON.stringify({
          storage_key: snapshot.storage_key,
          revision: snapshot.revision,
          ref: '规则证据',
          max_pairs: 0,
        }),
      });
      if (current === sequence.current && key === projectRef.current) {
        adopt(result.snapshot);
        setAiThink(result.think ?? '');
        const usage = result.usage ?? { prompt_tokens: 0, completion_tokens: 0 };
        state.pushToast('success', `AI 复核完成：采纳 ${result.applied} 条、否决 ${result.rejected} 条（被否决的边保留在图谱里，可以恢复成人工关系；${usage.prompt_tokens + usage.completion_tokens} tokens）`);
      }
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally { if (current === sequence.current && key === projectRef.current) setBusy(false); }
  }

  async function inferRelations() {
    setConfirm(null);
    if (!snapshot || mutationBlocked || dirty) return;
    const current = ++sequence.current;
    const key = projectRef.current;
    setBusy(true);
    setError('');
    try {
      // 规则边一条都挖不到时，用「同场共现 + 双方人设」让模型推断关系。
      // 后端只写 source=ai 的边：人工/否决边永不覆盖，所以这个动作可以放心重跑。
      const result = await request<RelationReviewResult>('/api/workbench/relations/analyze', {
        method: 'POST',
        body: JSON.stringify({
          storage_key: snapshot.storage_key,
          revision: snapshot.revision,
          mode: 'infer',
          max_pairs: 0,
        }),
      });
      if (current === sequence.current && key === projectRef.current) {
        adopt(result.snapshot);
        setAiThink(result.think ?? '');
        const usage = result.usage ?? { prompt_tokens: 0, completion_tokens: 0 };
        state.pushToast('success', `AI 推断完成：写入 ${result.applied} 对关系、${result.rejected} 对证据不足没写（同场次数已记进证据强度；${usage.prompt_tokens + usage.completion_tokens} tokens）`);
      }
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally { if (current === sequence.current && key === projectRef.current) setBusy(false); }
  }

  async function previewPrompt() {
    if (!snapshot || dirty || mutationBlocked) return;
    const current = ++sequence.current;
    const key = projectRef.current;
    setBusy(true);
    setError('');
    try {
      const next = await request<PromptPreview>('/api/workbench/preview', {
        method: 'POST', body: JSON.stringify({ storage_key: snapshot.storage_key, revision: snapshot.revision, sample }),
      });
      if (current === sequence.current && key === projectRef.current) setPreview(next);
    } catch (failure) {
      if (current === sequence.current && key === projectRef.current) setError(errorText(failure));
    } finally { if (current === sequence.current && key === projectRef.current) setBusy(false); }
  }

  function addCharacter() {
    if (!draft) return;
    const id = `character_${crypto.randomUUID()}`;
    const name = `新角色 ${draft.characters.length + 1}`;
    const card: CharacterCard = {
      id, name, name_translation: '', aliases: [], match_keywords: [name], identity: '',
      personality: '', speech_style: '', relationship_notes: '', prompt_notes: '', sample_lines: [],
      enabled: true, is_primary: false,
    };
    setDraft({ ...draft, characters: [...draft.characters, card] });
    setSelectedId(id);
    setSearch('');
    setTab('characters');
    setPreview(null);
  }

  function updateCharacter(key: keyof CharacterCard, value: unknown) {
    if (!draft || !selected) return;
    setDraft({ ...draft, characters: draft.characters.map((card) => card.id === selected.id ? { ...card, [key]: value } : card) });
    setPreview(null);
  }

  const jobResult = analysisResult(analysisJob);
  // 草稿横幅只认实时快照：清洗 / 应用 / 重扫之后立刻改口，不再停在扫描那一刻的数字上。
  // jobResult 只用来判断「刚才确实扫出过草稿、现在归零了」＝已经被应用，而不是直接照抄旧数字。
  const draftWorldbookCount = Object.values(snapshot?.worldbook_draft ?? {})
    .filter((text) => Boolean(String(text ?? '').trim())).length;
  const draftNotice = resolveDraftNotice({
    characters: draftPendingCount,
    worldbook: draftWorldbookCount,
    generatedCharacters: jobResult?.character_count ?? 0,
    generatedWorldbook: jobResult?.worldbook_fields ?? 0,
  });
  const analysisLabels = {
    scan: t('workbench_scan'), all: t('workbench_analysis_all'),
    worldbook: t('workbench_analysis_worldbook'), characters: t('workbench_analysis_characters'),
  };
  const scopeLabels = { current: t('workbench_scope_current'), full: t('workbench_scope_full') };
  const statusLabels = {
    pending: t('workbench_status_pending'), running: t('workbench_status_running'),
    done: t('workbench_status_done'), failed: t('workbench_status_failed'), cancelled: t('workbench_status_cancelled'),
  };
  const analysisHint = !projectCurrent ? t('workbench_project_changed')
    : dirty ? t('workbench_analysis_dirty')
    : state.link !== 'open' ? t('workbench_analysis_disconnected')
    : state.translation.engine_status !== 'IDLE' || state.translation.stop_barrier || state.translation.single_tasks
      ? t('workbench_analysis_engine_busy') : t('workbench_analysis_hint');
  const platforms = state.settings?.values.platforms;
  const activePlatform = Array.isArray(platforms)
    ? platforms.find((platform) => platform.id === Number(state.settings?.values.activate_platform ?? -1)) : undefined;

  function exportAssets() {
    if (!snapshot || !draft) return;
    const data = {
      schema_version: 1, worldbook: { ...snapshot.worldbook, ...draft.worldbook }, character_cards: draft.characters,
      worldbook_draft: snapshot.worldbook_draft, character_drafts: snapshot.character_drafts,
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json;charset=utf-8' }));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'RenpyBox_Workbench.json';
    anchor.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="rb-page rb-workbench">
      <PageHeader
        title="角色与世界观"
        description="维护当前项目的背景、角色资料与翻译上下文"
        actions={(
          <>
            <Dropdown
              menu={{
                items: [
                  { key: 'glossary', label: '术语表' },
                  { key: 'preserve', label: '禁翻表' },
                  { key: 'custom-prompt', label: '翻译提示词' },
                ],
                onClick: ({ key }) => onNavigate?.(key as PageKey),
              }}
            >
              <Button type="default">快捷入口</Button>
            </Dropdown>
            <Button type="default" disabled={!draft || busy || loading} onClick={exportAssets}>导出资料</Button>
            <Button type="default" disabled={!hasDrafts || dirty || mutationBlocked} title={dirty ? '先保存手动编辑，再应用草稿' : undefined} onClick={() => setConfirm('apply')}>应用草稿</Button>
            <Button type={dirty ? 'primary' : 'default'} disabled={!dirty || mutationBlocked} onClick={() => void save()}>{busy ? '处理中…' : '保存修改'}</Button>
          </>
        )}
      />
      <div className="rb-workbench-statusbar">
        <Tag variant="filled" color={loading ? 'default' : dirty ? 'warning' : snapshot ? 'success' : 'default'}>
          {loading ? '正在读取项目资料…' : dirty ? '有未保存的修改' : snapshot ? '项目资料已同步' : '等待选择项目'}
        </Tag>
        <span className="rb-workbench-status-metrics">
          {draft ? `背景设定 ${worldCount} 项 · 角色资料 ${draft.characters.length} 位 · 待审核草稿 ${draftPendingCount} 张` : '选择项目后，即可维护独立的背景与角色资料。'}
        </span>
        <span className="rb-workbench-status-hint">{dirty ? '点击「保存修改」后用于后续翻译。' : '保存后立即用于下一次翻译与提示词预览。'}</span>
      </div>
      {error ? (
        <Banner tone="error">
          {error}{' '}
          <Button type="default" size="small" disabled={busy || loading} onClick={() => dirty ? setConfirm('reload') : void reload()}>重新加载</Button>
        </Banner>
      ) : null}
      {analysisJob && projectCurrent ? (
        <div className="rb-workbench-analysis-status" role="status" aria-live="polite">
          <div>
            <strong>{analysisActive ? <Spin size="small" aria-hidden /> : null}{cancellationRequested ? t('workbench_status_cancelling') : statusLabels[analysisJob.status]}</strong>
            <span>{jobResult ? analysisLabels[jobResult.action] : t('workbench_analysis_title')} · {jobResult ? scopeLabels[jobResult.scope] : scopeLabels[analysisScope]}</span>
            {analysisJob.error || jobResult?.message ? <p>{analysisJob.error || jobResult?.message}</p> : null}
            {analysisActive && analysisJob.total > 0 ? (
              <Progress
                className="rb-workbench-analysis-progress"
                percent={Math.min(100, Math.max(0, Math.round((analysisJob.progress || 0) * 100)))}
                size="small"
                status={cancellationRequested ? 'exception' : 'active'}
                showInfo
              />
            ) : null}
            {analysisJob.status === 'done' && !analysisActive && draftNotice.visible ? <p role="status">{draftNotice.message}</p> : null}
            {cancellationRequested ? <p>{t('workbench_cancel_hint')}</p> : null}
          </div>
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            {(jobResult?.trace_id || activity?.trace_id) ? (
              <Button type="default" size="small" onClick={() => setTraceModalId(jobResult?.trace_id || activity?.trace_id || null)}>
                {t('workbench_view_trace')}
              </Button>
            ) : null}
            {analysisActive ? <Button type="default" size="small" disabled={cancellationRequested || state.link !== 'open'} onClick={() => void cancelAnalysis()}>{t('workbench_cancel_analysis')}</Button> : null}
          </div>
        </div>
      ) : null}
      {analysisError || analysisPollError ? <Banner tone="error">{analysisError || analysisPollError}</Banner> : null}
      <Tabs
        className="rb-workbench-tabs"
        activeKey={tab}
        onChange={(value) => setTab(value as TabKey)}
        items={TABS.map((item) => ({ key: item.key, label: item.label }))}
      />
      <div className="rb-workbench-scroll">
        {!draft ? <Empty>{loading ? '正在加载…' : '项目资料暂不可用，请检查项目设置。'}</Empty> : tab === 'overview' ? (
          <>
            <div className="rb-workbench-summary">
              <div>
                <span className="rb-workbench-kicker">项目背景</span>
                <h2>{draft.worldbook.project_name || '项目背景尚未填写'}</h2>
                <p>{draft.worldbook.setting_summary || '填写背景、语气与人物关系，保存后用于下一次翻译。'}</p>
                <Button type="default" onClick={() => setTab('worldbook')}>完善世界观</Button>
              </div>
              <div className="rb-workbench-stats">
                <div><strong>{worldCount}</strong><span>背景设定</span></div>
                <div><strong>{draft.characters.length}</strong><span>角色资料</span></div>
                <div><strong>{draftPendingCount}</strong><span>待审核草稿</span></div>
              </div>
            </div>
            <SettingsGroup title={t('workbench_analysis_title')} description={t('workbench_analysis_description')}>
              <div className="rb-workbench-analysis">
                <div className="rb-workbench-analysis-row">
                  <span className="rb-workbench-analysis-label">{t('workbench_analysis_scope')}</span>
                  <Select
                    value={analysisScope}
                    allowClear={false}
                    options={Object.entries(scopeLabels).map(([value, label]) => ({ value, label }))}
                    disabled={busy || analysisActive}
                    onChange={(value) => setAnalysisScope(value as AnalysisScope)}
                  />
                  <Button type="default" disabled={!canAnalyze} onClick={() => void startAnalysis('scan')}>{t('workbench_scan')}</Button>
                  <Checkbox checked={forceRescan} disabled={busy || analysisActive} onChange={(e) => setForceRescan(e.target.checked)}>{t('workbench_force_rescan')}</Checkbox>
                </div>
                <div className="rb-workbench-analysis-row">
                  <span className="rb-workbench-analysis-label">{t('workbench_analysis_content')}</span>
                  <Select
                    value={analysisAction}
                    allowClear={false}
                    options={(['all', 'worldbook', 'characters'] as const).map((value) => ({ value, label: analysisLabels[value] }))}
                    disabled={busy || analysisActive}
                    onChange={(value) => setAnalysisAction(value as Exclude<AnalysisAction, 'scan'>)}
                  />
                  <Button type="primary" disabled={!canAnalyze} onClick={() => setConfirm('analysis')}>{t('workbench_generate')}</Button>
                </div>
              </div>
              <p className="rb-workbench-analysis-hint">{analysisChecking && projectCurrent ? t('workbench_analysis_checking') : analysisHint}</p>
            </SettingsGroup>
            <SettingsGroup title="翻译上下文" description="世界观作为全局背景；角色卡根据原文中的名称、别名和关键词按需匹配。">
              <div className="rb-workbench-switches">
                <div className="rb-workbench-switch">
                  <span><strong>注入世界观</strong><small>把背景设定作为全局上下文注入提示词。</small></span>
                  <Switch checked={draft.worldbook_enabled} disabled={busy} label="注入世界观" onChange={(value) => { setDraft({ ...draft, worldbook_enabled: value }); setPreview(null); }} />
                </div>
                <div className="rb-workbench-switch">
                  <span><strong>注入角色卡</strong><small>命中角色名、别名或关键词时注入角色资料。</small></span>
                  <Switch checked={draft.characters_enabled} disabled={busy} label="注入角色卡" onChange={(value) => { setDraft({ ...draft, characters_enabled: value }); setPreview(null); }} />
                </div>
              </div>
            </SettingsGroup>
            {hasDrafts ? (
              <SettingsGroup title={t('workbench_drafts_title')} description={t('workbench_drafts_description')}>
                <div className="rb-workbench-draft-review">
                  {Object.values(snapshot?.worldbook_draft ?? {}).some(Boolean) ? (
                    <section>
                      <h3>{t('workbench_draft_worldbook')}</h3>
                      <dl className="rb-workbench-draft-fields">
                        {WORLD_FIELDS.map(([key]) => snapshot?.worldbook_draft?.[key] ? (
                          <div key={key}><dt>{t('workbench_world_' + key as TextKey)}</dt><dd>{snapshot?.worldbook_draft?.[key]}</dd></div>
                        ) : null)}
                      </dl>
                    </section>
                  ) : null}
                  {(snapshot?.character_drafts ?? []).length ? (
                    <section>
                      <h3>{t('workbench_draft_characters')} · {(snapshot?.character_drafts ?? []).length}</h3>
                      {(snapshot?.character_drafts ?? []).map((card) => (
                        <details className="rb-workbench-draft-character" key={card.id}>
                          <summary><strong>{card.name || t('workbench_unnamed')}</strong><span>{card.name_translation || card.identity || t('workbench_draft_review_hint')}</span></summary>
                          <dl className="rb-workbench-draft-fields">
                            {CHARACTER_FIELDS.slice(1).map(([key]) => {
                              const value = Array.isArray(card[key]) ? (card[key] as string[]).filter(Boolean).join('\n') : String(card[key] ?? '');
                              return value ? <div key={key}><dt>{t('workbench_character_' + key as TextKey)}</dt><dd>{value}</dd></div> : null;
                            })}
                          </dl>
                        </details>
                      ))}
                    </section>
                  ) : null}
                  <div className="rb-workbench-preview-actions">
                    <span>{dirty ? t('workbench_analysis_dirty') : t('workbench_draft_apply_hint')}</span>
                    <Button disabled={dirty || mutationBlocked} onClick={() => setConfirm('apply')}>{t('workbench_apply_drafts')}</Button>
                  </div>
                </div>
              </SettingsGroup>
            ) : null}
          </>
        ) : tab === 'worldbook' ? (
          <SettingsGroup title="故事背景与翻译约定" description="内容保存在当前项目中。无需填写所有字段，优先记录背景摘要与整体语气。">
            <div className="workbench-form-grid">
              {WORLD_FIELDS.map(([key, label], index) => index < 2 ? (
                <Form.Item key={key} className="workbench-field" label={label} style={{ marginBottom: 0 }}>
                  <Input
                    value={draft.worldbook[key]}
                    disabled={busy}
                    onChange={(event) => { setDraft({ ...draft, worldbook: { ...draft.worldbook, [key]: event.target.value } }); setPreview(null); }}
                  />
                </Form.Item>
              ) : (
                <Form.Item key={key} className="workbench-field workbench-field-wide" label={label} style={{ marginBottom: 0 }}>
                  <Input.TextArea
                    autoSize={{ minRows: key === 'setting_summary' ? 4 : 3 }}
                    value={draft.worldbook[key]}
                    disabled={busy}
                    placeholder={key === 'spoiler_notes' ? '仅供译者理解，避免在译文中直接透露' : undefined}
                    onChange={(event) => { setDraft({ ...draft, worldbook: { ...draft.worldbook, [key]: event.target.value } }); setPreview(null); }}
                  />
                </Form.Item>
              ))}
            </div>
          </SettingsGroup>
        ) : tab === 'characters' ? (
          <div className="rb-workbench-characters">
            <aside className="rb-workbench-roster">
              <div className="rb-workbench-roster-head">
                <strong>角色资料 {draft.characters.length}</strong>
                <Button size="small" type="default" disabled={busy} onClick={addCharacter}>新增</Button>
                <Button size="small" danger disabled={busy || !draft.characters.length} onClick={() => setConfirm('remove-all')}>{t('workbench_remove_all_characters')}</Button>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 8 }}>
                <Button size="small" disabled={busy || loading || !snapshot || dirty} title={dirty ? t('workbench_import_dirty') : undefined} onClick={() => setImportSource('worldbook')}>{t('workbench_from_worldbook')}</Button>
                <Button size="small" disabled={busy || loading || !snapshot || dirty} title={dirty ? t('workbench_import_dirty') : undefined} onClick={() => setImportSource('glossary')}>{t('workbench_from_glossary')}</Button>
                <Button size="small" disabled={busy || loading || !snapshot || dirty} title={dirty ? t('workbench_import_dirty') : undefined} onClick={() => setImportSource('file')}>{t('workbench_import_file')}</Button>
                {dirty ? <span className="rb-workbench-status-hint">{t('workbench_import_dirty')}</span> : null}
              </div>
              <Input aria-label={t('workbench_search')} placeholder={t('workbench_search_placeholder')} value={search} onChange={(event) => setSearch(event.target.value)} />
              <div className="rb-workbench-roster-list">
                {visibleCharacters.map((card) => (
                  <button key={card.id} type="button" className="rb-workbench-character" aria-pressed={selectedId === card.id} onClick={() => setSelectedId(card.id)}>
                    <span>{(card.name || '?').slice(0, 2)}</span>
                    <span><strong>{card.name || '未命名角色'}</strong><small>{card.name_translation || (card.enabled ? '已启用' : '未启用')}</small></span>
                  </button>
                ))}
                {!draft.characters.length ? <Empty>新增第一位角色，记录身份与说话风格。</Empty> : !visibleCharacters.length ? (
                  <Empty><span>{t('workbench_search_empty')}</span><Button type="text" size="small" onClick={() => setSearch('')}>{t('workbench_clear_search')}</Button></Empty>
                ) : null}
              </div>
            </aside>
            {selected ? (
              <section className="rb-workbench-editor">
                <div className="rb-workbench-editor-head">
                  <div>
                    <h2>{selected.name || '未命名角色'}</h2>
                    <p>正式角色卡 · 保存后用于后续翻译</p>
                  </div>
                  <Button type="default" disabled={busy} onClick={() => setConfirm('delete')}>删除角色</Button>
                </div>
                <div className="workbench-form-grid">
                  {CHARACTER_FIELDS.map(([key, label], index) => index < 2 ? (
                    <Form.Item key={key} className="workbench-field" label={label} style={{ marginBottom: 0 }}>
                      <Input
                        value={String(selected[key])}
                        disabled={busy}
                        onChange={(event) => updateCharacter(key, event.target.value)}
                      />
                    </Form.Item>
                  ) : (
                    <Form.Item
                      key={key}
                      className="workbench-field workbench-field-wide"
                      label={label}
                      extra={LIST_FIELDS.has(key) ? '每行一项' : undefined}
                      style={{ marginBottom: 0 }}
                    >
                      <Input.TextArea
                        autoSize={{ minRows: 3 }}
                        value={Array.isArray(selected[key]) ? (selected[key] as string[]).join('\n') : String(selected[key])}
                        disabled={busy}
                        onChange={(event) => updateCharacter(key, LIST_FIELDS.has(key) ? event.target.value.split('\n') : event.target.value)}
                      />
                    </Form.Item>
                  ))}
                </div>
                <div className="rb-workbench-switch"><span>启用此角色</span><Switch checked={selected.enabled} label="启用此角色" disabled={busy} onChange={(value) => updateCharacter('enabled', value)} /></div>
                <div className="rb-workbench-switch"><span>主要角色（优先匹配）</span><Switch checked={selected.is_primary} label="主要角色" disabled={busy} onChange={(value) => updateCharacter('is_primary', value)} /></div>
              </section>
            ) : <Empty>选择一位角色，或新增角色资料。</Empty>}
          </div>
        ) : tab === 'graph' ? (
          <>
            {liveRunning || aiThink ? (
              <details className="rb-ai-think" open={liveRunning}>
                <summary>
                  {liveRunning
                    ? `模型正在思考 · 已 ${liveElapsed} 秒 · ${liveThink.length} 字${liveIdle > 6 ? ' · 正在等下一段' : ''}`
                    : `AI 思考过程（${aiThink.length} 字，点开看它怎么判断的）`}
                </summary>
                <pre>{liveRunning ? (liveThink || liveContent || '还没有输出，模型可能还在排队或没有开思考档位…') : aiThink}</pre>
              </details>
            ) : null}
          <RelationGraphTab
            characters={graphCharacters}
            readiness={readiness}
            canScan={canAnalyze}
            onScan={() => void startAnalysis('scan')}
            onNavigate={onNavigate}
            disabled={busy || loading || analysisActive}
            reviewing={busy}
            reviewable={ruleEdgePairs}
            onReview={() => setConfirm('relations')}
            cleanable={draftPendingCount}
            onClean={() => setConfirm('clean')}
            inferable={inferablePairs}
            onInfer={() => setConfirm('infer')}
            onChange={(characters) => {
              // 图谱里也能看到还没应用的角色草稿，但草稿不属于这份可编辑资料：
              // 只把正式角色卡写回去，避免在图谱上随手一改就把草稿悄悄转正。
              const saved = new Set(draft.characters.map((card) => card.id));
              setDraft({ ...draft, characters: characters.filter((card) => saved.has(card.id)) });
              setPreview(null);
            }}
          />
          </>
        ) : (
          <>
            <SettingsGroup title="试一段原文，检查上下文" description="检查已保存资料的角色命中和背景片段；预览不会调用 AI，也不会产生费用。">
              <Form.Item label="原文样例" style={{ marginBottom: 0 }}>
                <Input.TextArea
                  autoSize={{ minRows: 5 }}
                  value={sample}
                  disabled={busy}
                  placeholder="输入包含角色名或关键词的原文…"
                  onChange={(event) => { setSample(event.target.value); setPreview(null); }}
                />
              </Form.Item>
              <div className="rb-workbench-preview-actions">
                <span>{dirty ? '先保存修改，再查看最新上下文。' : '匹配遵循实际翻译规则。'}</span>
                <Button disabled={dirty || mutationBlocked} onClick={() => void previewPrompt()}>生成预览</Button>
              </div>
            </SettingsGroup>
            {preview ? (
              <SettingsGroup title={`命中角色：${preview.matched_names.join('、') || '无'}`}>
                <pre className="rb-workbench-preview">{preview.context || '未产生上下文。请检查资产开关、内容或匹配关键词。'}</pre>
              </SettingsGroup>
            ) : null}
          </>
        )}
      </div>
      {confirm === 'analysis' ? <Dialog title={t('workbench_confirm_analysis')} confirmText={t('workbench_confirm_generate')} cancelText={t('workbench_cancel')} onCancel={() => setConfirm(null)} onConfirm={() => void startAnalysis(analysisAction)}>
        <p>{t('workbench_analysis_cost')}</p>
        <dl className="rb-workbench-draft-fields">
          <div><dt>{t('workbench_analysis_platform')}</dt><dd>{String(activePlatform?.name || t('workbench_current_platform'))}</dd></div>
          <div><dt>{t('workbench_analysis_scope')}</dt><dd>{scopeLabels[analysisScope]}</dd></div>
          <div><dt>{t('workbench_analysis_content')}</dt><dd>{analysisLabels[analysisAction]}</dd></div>
        </dl>
        <p>{t('workbench_analysis_confirm_hint')}</p>
      </Dialog> : null}
      {confirm === 'remove-all' ? <Dialog title={t('workbench_remove_all_characters_title')} confirmText={t('workbench_remove_all_characters')} onCancel={() => setConfirm(null)} onConfirm={() => { if (!draft) return; setDraft({ ...draft, characters: [] }); setSelectedId(''); setPreview(null); setConfirm(null); }}>{t('workbench_remove_all_characters_body')}</Dialog> : null}
      {confirm === 'delete' && selected ? <Dialog title="删除角色资料" confirmText="删除" onCancel={() => setConfirm(null)} onConfirm={() => { if (!draft) return; const cards = draft.characters.filter((card) => card.id !== selected.id); setDraft({ ...draft, characters: cards }); setSelectedId(cards[0]?.id ?? ''); setConfirm(null); setPreview(null); }}>删除「{selected.name}」？点击保存后，删除才会写入当前项目。</Dialog> : null}
      {confirm === 'reload' ? <Dialog title="重新加载项目资料" confirmText="丢弃并重新加载" onCancel={() => setConfirm(null)} onConfirm={() => { setConfirm(null); void reload(); }}>当前未保存的修改将被丢弃。</Dialog> : null}
      {confirm === 'clean' ? <Dialog title="用 AI 清洗扫描出来的角色" confirmText="开始清洗" cancelText={t('workbench_cancel')} onCancel={() => setConfirm(null)} onConfirm={() => void cleanCharacters()}>
        <p>扫描是机械的：每句台词的说话人都会被收进来，所以名单里混着 A Cat 这样的动物、报幕员、音效、没解析出来的占位符和群戏标签。这一步让模型判断「谁是人」。</p>
        <dl className="rb-workbench-draft-fields">
          <div><dt>待清洗</dt><dd>{`${draftPendingCount} 个草稿角色`}</dd></div>
          <div><dt>预计用量</dt><dd>{`约 ${(draftPendingCount * 0.09).toFixed(1)} 千 token`}</dd></div>
          <div><dt>写回位置</dt><dd>只改「待审核草稿」，正式资料不动</dd></div>
        </dl>
        <p>判为「不是人」的会从草稿里移除；人类角色会补上阵营标签、标出主角、写一句备注。只升不降：已经标成主角的不会被改回去。这一步不会改动任何一条关系。</p>
      </Dialog> : null}
      {confirm === 'relations' ? <Dialog title="用 AI 复核规则挖出的关系" confirmText="开始复核" cancelText={t('workbench_cancel')} onCancel={() => setConfirm(null)} onConfirm={() => void reviewRelations()}>
        <p>把每条边连同证据台词一起发给模型，由它判断这条关系对不对、关系词怎么写、归入哪个类别。模型不能新增人物对，也不会删除任何角色。</p>
        <dl className="rb-workbench-draft-fields">
          <div><dt>待复核</dt><dd>{`${ruleEdgePairs} 对人`}</dd></div>
          <div><dt>预计用量</dt><dd>{`约 ${(ruleEdgePairs * 0.16).toFixed(1)} 千 token`}</dd></div>
          <div><dt>写回规则</dt><dd>人工改过的边不会被覆盖</dd></div>
        </dl>
        <p>模型判为不对的边不会消失：它们会标记成「已否决」，图谱默认不画，可以在图谱页的「已否决」里逐条查看并恢复成人工关系。</p>
      </Dialog> : null}
      {confirm === 'infer' ? <Dialog title="用 AI 推断角色关系" confirmText="开始推断" cancelText={t('workbench_cancel')} onCancel={() => setConfirm(null)} onConfirm={() => void inferRelations()}>
        <p>规则关系靠「称谓词 + 同场景角色变量名」挖掘，你这版游戏的 Character 变量名是 s、p 这样的短名，规则一条都挖不到。这一步改用「同场共现次数 + 双方人设」当证据，让模型判断两人是什么关系。</p>
        <dl className="rb-workbench-draft-fields">
          <div><dt>可推断</dt><dd>{`${inferablePairs} 对角色`}</dd></div>
          <div><dt>预计用量</dt><dd>{`约 ${(Math.min(inferablePairs, 12) * 0.5).toFixed(1)} 千 token`}</dd></div>
          <div><dt>写回规则</dt><dd>只写 AI 边；人工改过和已否决的边不会被覆盖</dd></div>
        </dl>
        <p>推断出的边会同时写到两个人的卡上，证据强度就是同场次数，备注里会写「AI 推断（同场 N 次）」。资料不足的人物对不会写进卡里。</p>
      </Dialog> : null}
      {confirm === 'apply' ? <Dialog title="应用已有草稿" confirmText="应用草稿" onCancel={() => setConfirm(null)} onConfirm={() => void applyDrafts()}>草稿将合并到正式世界观和角色资料中，并启用对应上下文。正式资料中的同名字段可能更新。</Dialog> : null}
      <LlmTraceModal traceId={traceModalId} onClose={() => setTraceModalId(null)} t={t} />
      <CharacterImportModal
        source={importSource}
        onClose={() => setImportSource(null)}
        onImported={reload}
        onToast={(tone, text) => state.pushToast(tone, text)}
        t={t}
      />
    </div>
  );
}
