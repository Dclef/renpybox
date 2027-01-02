/**
 * Ren'Py 创作工作台 Phase 2 弹窗：
 * 1. StudioAiModal — AI 剧本续写 / 分支生成 / 文风润色 / Lint 自动修复
 * 2. StudioExportModal — 一键抽取多语言 tl/ 进入翻译流水线 & Ren'Py SDK 分发打包（PC/Android）
 */

import { useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Checkbox,
  Input,
  Modal,
  Progress,
  Segmented,
  Select,
  Tag,
} from 'antd';
import {
  FolderOpen,
  Languages,
  Package,
  Smartphone,
  Sparkles,
  Wand2,
} from 'lucide-react';

import * as api from '../../api';
import { useT, type TextKey } from '../../i18n';
import type { PageKey } from '../../nav';
import type {
  JobSnapshot,
  SdkLintIssue,
  StudioAiAssistResponse,
  StudioAiMode,
  StudioAiPlatform,
  StudioDistributePackage,
  StudioPrepareTlResponse,
} from '../../types';
import type { AppState } from '../../useAppState';

const { TextArea } = Input;

const TL_LANGUAGE_PRESETS = ['english', 'japanese', 'chinese', 'korean', 'spanish'] as const;

const DISTRIBUTE_OPTIONS: { label: string; value: StudioDistributePackage }[] = [
  { label: 'PC (Windows + Linux)', value: 'pc' },
  { label: 'Windows', value: 'win' },
  { label: 'macOS', value: 'mac' },
  { label: 'Web', value: 'web' },
  { label: 'Market (Windows/Linux/Mac)', value: 'market' },
  { label: 'All Packages', value: 'all' },
];

function formatText(template: string, vars: Record<string, string | number>): string {
  return Object.entries(vars).reduce(
    (acc, [key, value]) => acc.replaceAll(`{${key}}`, String(value)),
    template,
  );
}

// ---------- 1. AI 剧本与分支助手弹窗 ----------

export function StudioAiModal(props: {
  open: boolean;
  initialMode: StudioAiMode;
  scriptPath: string;
  scriptContent: string;
  cursorLine: number;
  selection: string;
  lintIssues: SdkLintIssue[];
  pushToast: AppState['pushToast'];
  onClose: () => void;
  onNavigate?: (page: PageKey) => void;
  onApplyInsert: (code: string) => void;
  onApplyReplaceSelection: (code: string) => void;
  onApplyReplaceAll: (code: string) => void;
}) {
  const {
    open,
    initialMode,
    scriptPath,
    scriptContent,
    cursorLine,
    selection,
    lintIssues,
    pushToast,
    onClose,
    onNavigate,
    onApplyInsert,
    onApplyReplaceSelection,
    onApplyReplaceAll,
  } = props;
  const t = useT();
  const tf = (key: TextKey, vars: Record<string, string | number>) => formatText(t(key), vars);

  const [mode, setMode] = useState<StudioAiMode>(initialMode);
  const [platforms, setPlatforms] = useState<StudioAiPlatform[]>([]);
  const [platformId, setPlatformId] = useState<number | null>(null);
  const [instruction, setInstruction] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<StudioAiAssistResponse | null>(null);

  useEffect(() => {
    if (!open) return;
    setMode(initialMode);
    setResult(null);
    let active = true;
    void api.getStudioAiPlatforms()
      .then((res) => {
        if (!active) return;
        const list = res.platforms || [];
        setPlatforms(list);
        const preferred = list.find((p) => p.active) ?? list[0] ?? null;
        setPlatformId(preferred ? preferred.id : null);
      })
      .catch(() => {
        if (active) setPlatforms([]);
      });
    return () => { active = false; };
  }, [initialMode, open]);

  const handleGenerate = async () => {
    if (!scriptPath) return;
    setBusy(true);
    try {
      const res = await api.runStudioAiAssist({
        mode,
        script_path: scriptPath,
        script_content: scriptContent,
        cursor_line: cursorLine,
        selection,
        instruction: instruction.trim(),
        lint_issues: lintIssues as unknown as Array<Record<string, unknown>>,
        platform_id: platformId,
      });
      setResult(res);
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      width={680}
      title={t('studio_ai_title')}
      footer={null}
      onCancel={onClose}
    >
      <div className="rb-studio-form">
        <Segmented
          block
          value={mode}
          onChange={(val) => setMode(val as StudioAiMode)}
          options={[
            { label: t('studio_ai_mode_continue'), value: 'continue' },
            { label: t('studio_ai_mode_branch'), value: 'branch' },
            { label: t('studio_ai_mode_polish'), value: 'polish' },
            { label: t('studio_ai_mode_fix_lint'), value: 'fix_lint' },
          ]}
        />

        {platforms.length === 0 ? (
          <Alert
            type="warning"
            showIcon
            title={t('studio_ai_no_platform')}
            action={(
              <Button
                size="small"
                onClick={() => {
                  onClose();
                  onNavigate?.('platform');
                }}
              >
                {t('studio_ai_open_platforms')}
              </Button>
            )}
          />
        ) : (
          <div className="rb-studio-field">
            <label>{t('studio_ai_platform_label')}</label>
            <Select
              value={platformId ?? undefined}
              onChange={(val) => setPlatformId(val)}
              options={platforms.map((p) => ({
                value: p.id,
                label: `${p.name} (${p.model || p.api_format})`,
              }))}
            />
          </div>
        )}

        {selection.trim().length > 0 ? (
          <Tag color="blue" style={{ alignSelf: 'flex-start' }}>
            {tf('studio_ai_selection_hint', { chars: selection.length })}
          </Tag>
        ) : null}

        <div className="rb-studio-field">
          <label htmlFor="studio-ai-instruction">{t('studio_ai_instruction_label')}</label>
          <TextArea
            id="studio-ai-instruction"
            rows={3}
            value={instruction}
            placeholder={t('studio_ai_instruction_placeholder')}
            onChange={(e) => setInstruction(e.target.value)}
          />
        </div>

        <div className="rb-studio-field-row" style={{ justifyContent: 'flex-end' }}>
          <Button onClick={onClose}>{t('studio_cancel')}</Button>
          <Button
            type="primary"
            icon={<Wand2 size={14} />}
            loading={busy}
            disabled={!scriptPath || platforms.length === 0}
            onClick={() => void handleGenerate()}
          >
            {busy ? t('studio_ai_generating') : t('studio_ai_generate')}
          </Button>
        </div>

        {result ? (
          <div className="rb-studio-ai-result">
            <div className="rb-studio-ai-result-head">
              <span>{t('studio_ai_result_label')}</span>
              <div className="rb-studio-editor-controls">
                <Tag style={{ marginInlineEnd: 0 }}>{result.model || result.platform_name}</Tag>
                <span className="rb-studio-cursor-meta">
                  {result.elapsed_s}s · {result.output_tokens} tok
                </span>
              </div>
            </div>
            <pre className="rb-studio-ai-code">{result.code}</pre>
            <div className="rb-studio-ai-apply-row">
              {mode !== 'fix_lint' ? (
                <Button
                  type="primary"
                  size="small"
                  icon={<Sparkles size={13} />}
                  onClick={() => {
                    onApplyInsert(result.code);
                    pushToast('success', t('studio_ai_applied'));
                    onClose();
                  }}
                >
                  {t('studio_ai_insert_cursor')}
                </Button>
              ) : null}
              {selection.trim().length > 0 && mode !== 'fix_lint' ? (
                <Button
                  size="small"
                  onClick={() => {
                    onApplyReplaceSelection(result.code);
                    pushToast('success', t('studio_ai_applied'));
                    onClose();
                  }}
                >
                  {t('studio_ai_replace_selection')}
                </Button>
              ) : null}
              <Button
                type={mode === 'fix_lint' ? 'primary' : 'default'}
                size="small"
                onClick={() => {
                  onApplyReplaceAll(result.code);
                  pushToast('success', t('studio_ai_applied'));
                  onClose();
                }}
              >
                {t('studio_ai_replace_file')}
              </Button>
            </div>
          </div>
        ) : null}
      </div>
    </Modal>
  );
}

// ---------- 2. 多语言本地化 & 分发打包弹窗 ----------

export function StudioExportModal(props: {
  open: boolean;
  state: AppState;
  sdkValid: boolean;
  onClose: () => void;
  onNavigate?: (page: PageKey) => void;
  onOpenSdkModal: () => void;
}) {
  const { open, state, sdkValid, onClose, onNavigate, onOpenSdkModal } = props;
  const t = useT();
  const tf = (key: TextKey, vars: Record<string, string | number>) => formatText(t(key), vars);
  const { pushToast, reloadProject } = state;

  const [tab, setTab] = useState<'tl' | 'dist'>('tl');

  // TL 抽取状态（默认不覆盖汉化模式当前项目，由用户显式勾选交接）
  const [tlLang, setTlLang] = useState('english');
  const [tlUseOfficial, setTlUseOfficial] = useState(true);
  const [tlHandoff, setTlHandoff] = useState(false);
  const [tlBusy, setTlBusy] = useState(false);
  const [tlResult, setTlResult] = useState<StudioPrepareTlResponse | null>(null);

  // 分发打包状态
  const [packages, setPackages] = useState<StudioDistributePackage[]>(['pc']);
  const [destination, setDestination] = useState('');
  const [distJobId, setDistJobId] = useState('');
  const [distJob, setDistJob] = useState<JobSnapshot | null>(null);
  const [distBusy, setDistBusy] = useState(false);
  const notifiedJobRef = useRef('');

  const notifyTerminalJob = (snap: JobSnapshot) => {
    if (notifiedJobRef.current === snap.id) return;
    if (snap.status === 'done') {
      notifiedJobRef.current = snap.id;
      const dest = String((snap.result as Record<string, unknown> | undefined)?.destination || '');
      pushToast('success', tf('studio_dist_done', { dest }));
    } else if (snap.status === 'failed') {
      notifiedJobRef.current = snap.id;
      pushToast('error', tf('studio_dist_failed', { error: snap.error || 'Unknown error' }));
    }
  };

  // 同步 state.jobs 或按需轮询，实时展示后台打包日志
  useEffect(() => {
    if (!distJobId) return;
    const fromState = state.jobs.find((j) => j.id === distJobId);
    if (fromState) {
      setDistJob(fromState);
      notifyTerminalJob(fromState);
    }
  }, [distJobId, state.jobs]);

  useEffect(() => {
    if (!open || !distJobId) return;
    const status = distJob?.status;
    if (status === 'done' || status === 'failed' || status === 'cancelled') return;
    let active = true;
    const timer = window.setInterval(() => {
      void api.getJob(distJobId).then((snap) => {
        if (!active) return;
        setDistJob(snap);
        notifyTerminalJob(snap);
      }).catch(() => {});
    }, 1000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [distJob?.status, distJobId, open, pushToast]);

  const handlePrepareTl = async () => {
    const lang = tlLang.trim();
    if (!lang) return;
    setTlBusy(true);
    try {
      const res = await api.prepareStudioTl({
        language: lang,
        use_official: tlUseOfficial,
        bind_for_translation: tlHandoff,
      });
      setTlResult(res);
      pushToast('success', tf('studio_tl_done', { count: res.file_count, method: res.method }));
      if (tlHandoff) {
        await reloadProject();
      }
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setTlBusy(false);
    }
  };

  const handleStartDistribute = async () => {
    if (!sdkValid) {
      onClose();
      onOpenSdkModal();
      return;
    }
    setDistBusy(true);
    try {
      const res = await api.startStudioDistribute({
        packages: packages.length > 0 ? packages : ['pc'],
        destination: destination.trim(),
      });
      setDistJobId(res.job.id);
      setDistJob(res.job);
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    } finally {
      setDistBusy(false);
    }
  };

  const handleCancelDistribute = async () => {
    if (!distJobId) return;
    try {
      const snap = await api.cancelJob(distJobId);
      setDistJob(snap);
      pushToast('info', t('studio_dist_cancelled'));
    } catch (err) {
      pushToast('error', String(err instanceof Error ? err.message : err));
    }
  };

  const jobResult = (distJob?.result ?? {}) as {
    destination?: string;
    logs?: string[];
    artifacts?: string[];
  };
  const jobRunning = distJob?.status === 'pending' || distJob?.status === 'running';

  return (
    <Modal
      open={open}
      width={620}
      title={t('studio_export_modal_title')}
      footer={null}
      onCancel={onClose}
    >
      <div className="rb-studio-form">
        <Segmented
          block
          value={tab}
          onChange={(val) => setTab(val as 'tl' | 'dist')}
          options={[
            { label: t('studio_export_tab_tl'), value: 'tl' },
            { label: t('studio_export_tab_dist'), value: 'dist' },
          ]}
        />

        {tab === 'tl' ? (
          <>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--rb-text-secondary)' }}>
              {t('studio_tl_desc')}
            </p>

            <div className="rb-studio-field">
              <label htmlFor="studio-tl-lang">{t('studio_tl_language_label')}</label>
              <Input
                id="studio-tl-lang"
                value={tlLang}
                onChange={(e) => setTlLang(e.target.value)}
                placeholder="english / japanese / chinese"
              />
              <div className="rb-studio-stage-controls">
                {TL_LANGUAGE_PRESETS.map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    className="rb-studio-snippet-btn"
                    onClick={() => setTlLang(lang)}
                  >
                    {lang}
                  </button>
                ))}
              </div>
            </div>

            <Checkbox
              checked={tlUseOfficial}
              onChange={(e) => setTlUseOfficial(e.target.checked)}
            >
              {t('studio_tl_use_official')}
            </Checkbox>

            <Checkbox
              checked={tlHandoff}
              onChange={(e) => setTlHandoff(e.target.checked)}
            >
              {t('studio_tl_handoff_checkbox')}
            </Checkbox>

            <div className="rb-studio-field-row" style={{ justifyContent: 'flex-end' }}>
              <Button onClick={onClose}>{t('studio_cancel')}</Button>
              <Button
                type="primary"
                icon={<Languages size={14} />}
                loading={tlBusy}
                disabled={!tlLang.trim()}
                onClick={() => void handlePrepareTl()}
              >
                {t('studio_tl_run')}
              </Button>
            </div>

            {tlResult ? (
              <div className="rb-studio-sdk-meta">
                <div>
                  <strong>{tf('studio_tl_done', { count: tlResult.file_count, method: tlResult.method })}</strong>
                </div>
                <div>{tlResult.tl_dir}</div>
                {tlResult.message ? <div>{tlResult.message}</div> : null}
                <div className="rb-studio-ai-apply-row" style={{ marginTop: 6 }}>
                  <Button
                    type="primary"
                    size="small"
                    onClick={() => {
                      onClose();
                      onNavigate?.('translation');
                    }}
                  >
                    {t('studio_tl_go_translate')}
                  </Button>
                  <Button
                    size="small"
                    onClick={() => {
                      onClose();
                      onNavigate?.('proofreading');
                    }}
                  >
                    {t('studio_tl_go_proofread')}
                  </Button>
                </div>
              </div>
            ) : null}
          </>
        ) : (
          <>
            <p style={{ margin: 0, fontSize: 13, color: 'var(--rb-text-secondary)' }}>
              {t('studio_dist_desc')}
            </p>

            {!sdkValid ? (
              <Alert
                type="warning"
                showIcon
                title={t('studio_sdk_unset')}
                action={(
                  <Button size="small" onClick={() => { onClose(); onOpenSdkModal(); }}>
                    {t('studio_sdk_modal_title')}
                  </Button>
                )}
              />
            ) : null}

            <div className="rb-studio-field">
              <label>{t('studio_dist_packages_label')}</label>
              <Checkbox.Group
                value={packages}
                options={DISTRIBUTE_OPTIONS}
                onChange={(vals) => setPackages(vals as StudioDistributePackage[])}
              />
            </div>

            <div className="rb-studio-field">
              <label htmlFor="studio-dist-dest">{t('studio_dist_dest_label')}</label>
              <div className="rb-studio-field-row">
                <Input
                  id="studio-dist-dest"
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                />
                {window.renpy?.pickFolder ? (
                  <Button
                    onClick={async () => {
                      const picked = await window.renpy?.pickFolder(destination || undefined);
                      if (picked) setDestination(picked);
                    }}
                  >
                    {t('studio_sdk_browse')}
                  </Button>
                ) : null}
              </div>
            </div>

            <div className="rb-studio-field-row" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
              <Button
                icon={<Smartphone size={14} />}
                onClick={() => {
                  onClose();
                  onNavigate?.('android-build');
                }}
              >
                {t('studio_dist_open_android')}
              </Button>
              <div className="rb-studio-editor-controls">
                {jobRunning ? (
                  <Button danger onClick={() => void handleCancelDistribute()}>
                    {t('studio_dist_cancel')}
                  </Button>
                ) : null}
                <Button
                  type="primary"
                  icon={<Package size={14} />}
                  loading={distBusy || jobRunning}
                  disabled={!sdkValid || packages.length === 0}
                  onClick={() => void handleStartDistribute()}
                >
                  {t('studio_dist_start')}
                </Button>
              </div>
            </div>

            {distJob ? (
              <div className="rb-studio-sdk-meta">
                <div className="rb-studio-field-row" style={{ justifyContent: 'space-between' }}>
                  <span>
                    {jobRunning
                      ? t('studio_dist_running')
                      : distJob.status === 'done'
                        ? tf('studio_dist_done', { dest: jobResult.destination || '' })
                        : distJob.status === 'cancelled'
                          ? t('studio_dist_cancelled')
                          : tf('studio_dist_failed', { error: distJob.error || '' })}
                  </span>
                  <Tag
                    color={
                      distJob.status === 'done'
                        ? 'success'
                        : distJob.status === 'failed'
                          ? 'error'
                          : 'processing'
                    }
                  >
                    {distJob.status}
                  </Tag>
                </div>
                <Progress
                  percent={Math.round((distJob.progress || 0) * 100)}
                  size="small"
                  status={
                    distJob.status === 'failed'
                      ? 'exception'
                      : distJob.status === 'done'
                        ? 'success'
                        : 'active'
                  }
                />
                {Array.isArray(jobResult.logs) && jobResult.logs.length > 0 ? (
                  <pre className="rb-studio-ai-code" style={{ maxHeight: 150 }}>
                    {jobResult.logs.slice(-40).join('\n')}
                  </pre>
                ) : null}
                {distJob.status === 'done' && jobResult.destination && window.renpy?.openPath ? (
                  <div>
                    <Button
                      size="small"
                      icon={<FolderOpen size={13} />}
                      onClick={() => void window.renpy?.openPath(jobResult.destination!)}
                    >
                      {t('studio_dist_open_output')}
                    </Button>
                  </div>
                ) : null}
              </div>
            ) : null}
          </>
        )}
      </div>
    </Modal>
  );
}
