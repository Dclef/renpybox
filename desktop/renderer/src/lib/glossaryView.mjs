// 独立术语/人名扫描任务的展示决策：不依赖 React，便于 node:test 覆盖。

/**
 * 把一次扫描任务的后端结果翻译成 UI 动作。
 *
 * - written===false 表示后端没有落盘：零候选空 payload 或重复候选都不得覆盖
 *   现有 UI 草稿、快照或候选标记（A 的中间版曾出现 entries=[] 清空表格）；
 * - 模型部分失败 / coverage 不全 / warnings 必须持久展示为警告；
 * - 零候选成功（completed 且无警告）正常显示，不升级为警告；
 * - 取消不标脏、不写表格。
 */
export function glossaryScanOutcome(result, status, partialFallback = '') {
  const r = result && typeof result === 'object' ? result : {};
  const jobStatus = String(status ?? '').trim().toLowerCase();
  const warnings = (Array.isArray(r.warnings) ? r.warnings : [])
    .map((item) => String(item ?? '').trim())
    .filter(Boolean);
  const stepStatus = String(r.status ?? '').trim().toLowerCase();
  const partial =
    stepStatus === 'partial' ||
    stepStatus === 'failed' ||
    r.coverage_complete === false;
  const cancelled = jobStatus === 'cancelled';
  const entries = Array.isArray(r.entries) ? r.entries : null;
  // 只有明确 written===true 才把后端 rows 应用到 UI；false/缺省都保留当前草稿。
  const written = r.written === true;
  const applyRows = !cancelled && written && entries !== null;
  const applyIds = applyRows;
  const warningLines = [];
  if (partial) {
    const message = String(r.message ?? '').trim();
    warningLines.push(message || String(partialFallback || '').trim());
  }
  warningLines.push(...warnings);
  const warning = warningLines.join('\n');
  return {
    applyRows,
    applyIds,
    markDirty: applyRows,
    warning,
    hasWarning: Boolean(warning),
    cancelled,
    partial,
    zeroSuccess: !cancelled && !partial && !warning && !written && entries !== null && entries.length === 0,
  };
}

const MAX_ACTIVE_CHUNKS = 8;
const MAX_RECENT_CHUNKS = 30;
const MAX_REASONING_CHARS = 4000;
const MAX_PREVIEW_CANDIDATES = 20;
const MAX_SOURCES = 3;
const WARNING_PREVIEW_LIMIT = 3;
const WARNING_COLLAPSE_THRESHOLD = 8;

const safeNonNegInt = (value) => {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? Math.floor(n) : 0;
};
const safeNonNegNumber = (value) => {
  const n = Number(value);
  return Number.isFinite(n) && n > 0 ? n : 0;
};
const safeText = (value, max = 200) => String(value ?? '').trim().slice(0, max);
const hasFiniteCount = (value) => value != null && value !== '' && Number.isFinite(Number(value));

/** 待处理块数优先读后端 pending；缺省时只用执行集 total-completed，不用 planned-completed。 */
function pendingFromSnapshot(raw, total, completed) {
  if (hasFiniteCount(raw?.pending_chunks)) return safeNonNegInt(raw.pending_chunks);
  return Math.max(0, total - completed);
}

function pendingFromResult(result, executedTotal) {
  if (hasFiniteCount(result?.llm_chunks_pending)) return safeNonNegInt(result.llm_chunks_pending);
  const completed = hasFiniteCount(result?.llm_chunks_completed)
    ? safeNonNegInt(result.llm_chunks_completed)
    : safeNonNegInt(result?.llm_chunks_success) + safeNonNegInt(result?.llm_chunks_failed);
  return Math.max(0, executedTotal - completed);
}

/**
 * 把 0..1 的任务进度安全地转成 0..100 的整数百分比。
 * 0.14 / 14.000000000000002% 都必须得到 14；NaN/Infinity/缺值/越界全部安全。
 */
export function jobProgressPercent(fraction) {
  const value = Number(fraction);
  if (Number.isNaN(value)) return 0;
  if (!Number.isFinite(value)) return value > 0 ? 100 : 0;
  return Math.round(Math.min(1, Math.max(0, value)) * 100);
}

/** 模板填充；缺失值渲染为空串，不抛错。 */
export function fillTemplate(text, vars) {
  return String(text ?? '').replace(/\{([^{}]+)\}/g, (_match, key) => String(vars?.[key] ?? ''));
}

/** 秒数保留一位小数，负数/NaN/Infinity 归零。 */
export function formatSeconds(seconds) {
  return Math.round(safeNonNegNumber(seconds) * 10) / 10;
}

/** 旧 job 时间戳以秒计；只显示最近快照的已知耗时，不猜测未知开始时间。 */
export function jobElapsedSeconds(createdAt, updatedAt) {
  const start = Number(createdAt);
  const end = Number(updatedAt);
  if (!Number.isFinite(start) || !Number.isFinite(end) || start <= 0 || end < start) return null;
  return formatSeconds(end - start);
}

/**
 * 把后端 extraction_progress 规范化成只读展示模型。
 * 旧 job 无该字段（或不是对象）时返回 null，调用方回退到 message + 整数进度。
 * 不修改输入，也不产生 rows / candidate_ids / entries：候选预览绝不写回草稿。
 */
export function normalizeExtractionProgress(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  if (!['phase', 'total_chunks', 'completed_chunks', 'active_chunks', 'candidate_count', 'candidates'].some((key) => key in raw)) return null;
  const activeRaw = Array.isArray(raw.active_chunks) ? raw.active_chunks : [];
  const activeChunks = activeRaw.slice(0, MAX_ACTIVE_CHUNKS).map((chunk, i) => {
    const item = chunk && typeof chunk === 'object' ? chunk : {};
    const sourcesRaw = Array.isArray(item.sources) ? item.sources : [];
    return {
      index: safeNonNegInt(item.index) || i + 1,
      sources: sourcesRaw.slice(0, MAX_SOURCES).map((s) => safeText(s, 160)).filter(Boolean),
      elapsedSeconds: safeNonNegNumber(item.elapsed_seconds),
      reasoning: safeText(item.reasoning, MAX_REASONING_CHARS),
    };
  });
  const recentRaw = Array.isArray(raw.recent_chunks) ? raw.recent_chunks : [];
  const recentChunks = recentRaw.slice(0, MAX_RECENT_CHUNKS).map((chunk, i) => {
    const item = chunk && typeof chunk === 'object' ? chunk : {};
    const sourcesRaw = Array.isArray(item.sources) ? item.sources : [];
    return {
      index: safeNonNegInt(item.index) || i + 1,
      traceId: safeText(item.trace_id, 64),
      status: safeText(item.status, 24) || 'ok',
      sources: sourcesRaw.slice(0, MAX_SOURCES).map((s) => safeText(s, 160)).filter(Boolean),
      elapsedSeconds: safeNonNegNumber(item.elapsed_seconds),
      reasoningExcerpt: safeText(item.reasoning_excerpt ?? item.reasoning, 600),
      outputCount: safeNonNegInt(item.candidate_count ?? item.output_count),
      warningReason: safeText(item.warning_reason, 200),
    };
  });
  const candidatesRaw = Array.isArray(raw.candidates) ? raw.candidates : [];
  const candidates = candidatesRaw.slice(0, MAX_PREVIEW_CANDIDATES).map((candidate) => {
    const item = candidate && typeof candidate === 'object' ? candidate : {};
    return {
      src: safeText(item.src, 120),
      type: safeText(item.type, 60),
      evidence: safeText(item.evidence, 160),
      source: safeText(item.source, 160),
      line: safeNonNegInt(item.line),
    };
  }).filter((item) => item.src);
  const totalChunks = safeNonNegInt(raw.total_chunks);
  const completedChunks = safeNonNegInt(raw.completed_chunks);
  return {
    phase: safeText(raw.phase, 40) || 'extracting',
    plannedTotal: safeNonNegInt(raw.planned_chunks ?? raw.planned_total),
    truncatedChunks: safeNonNegInt(raw.truncated_chunks),
    totalChunks,
    completedChunks,
    successfulChunks: safeNonNegInt(raw.successful_chunks),
    failedChunks: safeNonNegInt(raw.failed_chunks),
    pendingChunks: pendingFromSnapshot(raw, totalChunks, completedChunks),
    elapsedSeconds: safeNonNegNumber(raw.elapsed_seconds),
    activeChunks,
    recentChunks,
    candidateCount: safeNonNegInt(raw.candidate_count),
    candidates,
    candidatesTruncated: candidatesRaw.length > MAX_PREVIEW_CANDIDATES || safeNonNegInt(raw.candidate_count) > candidates.length,
  };
}

/**
 * 紧凑警告模型：默认折叠，全部明细仍保留在 items 里供受限滚动区访问。
 * 兼容两种来源：结构化 warnings 数组，或旧版把警告拼成多行文本。
 */
export function warningDigest(warnings, warningText = '') {
  const raw = Array.isArray(warnings) ? warnings : [];
  // 明细保留完整原因：通过布局限制高度，不截断或合并不同的长错误。
  const lines = raw.map((item) => String(item ?? '').trim()).filter(Boolean);
  const extra = String(warningText ?? '').split('\n').map((line) => line.trim()).filter(Boolean);
  const merged = [];
  const seen = new Set();
  for (const line of [...lines, ...extra]) {
    if (seen.has(line)) continue;
    seen.add(line);
    merged.push(line);
  }
  const total = merged.length;
  return {
    total,
    items: merged,
    preview: merged.slice(0, WARNING_PREVIEW_LIMIT),
    hasMore: total > WARNING_PREVIEW_LIMIT,
    collapsed: total > WARNING_COLLAPSE_THRESHOLD,
  };
}

/** 汇总行的纯数据（不产生文案），供组件用本地化模板填充。 */
export function warningHeadline(view, digest, result = {}) {
  const warningCount = digest?.total ?? 0;
  const r = result && typeof result === 'object' ? result : {};
  const reportedIncomplete = r.coverage_complete === false || r.status === 'partial' || r.status === 'failed';
  if (!view || view.totalChunks <= 0) {
    const executed = safeNonNegInt(r.llm_chunks_total);
    const planned = safeNonNegInt(r.llm_chunks_planned);
    const total = executed > 0 ? executed : planned;
    return {
      hasChunkSummary: total > 0 && r.llm_chunks_success != null,
      successful: safeNonNegInt(r.llm_chunks_success), total,
      failed: safeNonNegInt(r.llm_chunks_failed), pending: pendingFromResult(r, total),
      warningCount, coverageIncomplete: reportedIncomplete,
    };
  }
  return {
    hasChunkSummary: true,
    successful: view.successfulChunks,
    total: view.totalChunks,
    failed: view.failedChunks,
    pending: view.pendingChunks,
    warningCount,
    coverageIncomplete: reportedIncomplete || view.failedChunks > 0 || (view.phase === 'completed' && view.successfulChunks < view.totalChunks),
  };
}

const CHECKPOINT_SCAN_PATHS = new Set([
  '/api/lexicon/glossary/scan-candidates',
  '/api/lexicon/glossary/scan-characters',
]);
const CHECKPOINT_STATUSES = new Set(['new', 'resumed', 'complete', 'corrupt', 'incompatible', 'unavailable', 'superseded']);

export function isCheckpointScanPath(path) {
  return CHECKPOINT_SCAN_PATHS.has(path);
}

export function hasCheckpointResumeCapability(response) {
  return response?.extraction_capabilities?.checkpoint_resume === true;
}

/** Keep non-scan requests unchanged; strip optional flags when talking to an older API. */
export function checkpointScanRequestBody(path, body, capabilities, mode) {
  const original = body && typeof body === 'object' ? body : {};
  if (!isCheckpointScanPath(path)) return { ...original };
  // scan-characters 的 ExtractionBody 禁止多余字段；character_only 只给预估接口用。
  const { resume: _resume, force: _force, character_only: _characterOnly, ...legacy } = original;
  if (!hasCheckpointResumeCapability(capabilities)) return legacy;
  const force = mode === 'restart' || original.force === true;
  const resume = !force && (mode === 'resume' || original.resume !== false);
  return { ...legacy, resume, force };
}

/** Optional server facts only: never infer checkpoints from percent or candidate previews. */
export function checkpointFeedback(result) {
  const r = result && typeof result === 'object' ? result : {};
  const progress = r.extraction_progress && typeof r.extraction_progress === 'object' ? r.extraction_progress : {};
  const count = (value) => typeof value === 'number' && Number.isFinite(value) && value >= 0 ? Math.floor(value) : null;
  const status = String(progress.checkpoint_status ?? r.checkpoint_status ?? '');
  const knownStatus = CHECKPOINT_STATUSES.has(status) ? status : '';
  return {
    reusedChunks: count(progress.reused_chunks ?? r.reused_chunks),
    requestedChunks: count(progress.requested_chunks ?? r.requested_chunks),
    status: knownStatus,
    resumeAvailable: ['new', 'resumed'].includes(knownStatus) && (progress.resume_available ?? r.resume_available) === true,
  };
}

/** 从 api.ts 抛出的错误对象取出可展示的 detail / status。 */
export function readApiError(error) {
  if (error && typeof error === 'object') {
    const status = Number(error.status);
    const message = String(error.message ?? error.detail ?? '').trim();
    return {
      status: Number.isFinite(status) ? status : 0,
      message: message || '请求失败',
    };
  }
  return { status: 0, message: String(error ?? '请求失败') };
}

/** 预估弹窗按钮状态：checking/estimating 挡住确认；400 禁止跳过。 */
export function estimateDialogActions({ checking = false, estimating = false, errorStatus = 0 } = {}) {
  const clientError = Number(errorStatus) === 400;
  return {
    confirmDisabled: Boolean(checking || estimating || clientError),
    skipDisabled: Boolean(checking || clientError),
    showSkip: !checking,
    showRetry: Boolean(errorStatus),
    clientError,
  };
}

function normalizeGlossarySrc(src) {
  return String(src ?? '').trim().replace(/\s+/g, ' ');
}

/**
 * 大小写冲突行下标。
 * 按 trim + 合并空白后的大小写不敏感 src 分组；同组多行且
 * case_sensitive 不一致，或不同大小写 src / 不同 dst 并存时视为冲突。
 * 空 src 不参与。
 */
export function glossaryCaseConflictIndexes(rows) {
  const groups = new Map();
  (Array.isArray(rows) ? rows : []).forEach((row, index) => {
    const src = normalizeGlossarySrc(row?.src);
    if (!src) return;
    const key = src.toLowerCase();
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({
      index,
      src,
      dst: String(row?.dst ?? ''),
      caseSensitive: row?.case_sensitive === true,
    });
  });
  const conflicts = new Set();
  for (const items of groups.values()) {
    if (items.length < 2) continue;
    const caseFlags = new Set(items.map((item) => item.caseSensitive));
    const srcs = new Set(items.map((item) => item.src));
    const dsts = new Set(items.map((item) => item.dst));
    if (caseFlags.size > 1 || srcs.size > 1 || dsts.size > 1) {
      for (const item of items) conflicts.add(item.index);
    }
  }
  return conflicts;
}

export const CHARACTER_SCAN_PATH = '/api/lexicon/glossary/scan-characters';
export const CHARACTER_SCAN_KIND = 'lexicon_scan_characters';

/** Agent 提取人名的确认框 body：预估需要 character_only，真正扫描前由 checkpointScanRequestBody 剥掉。 */
export function characterScanDialogBody(rows) {
  return {
    confirm: true,
    character_only: true,
    rows: glossaryRowsForScan(rows),
  };
}

/** 把术语表行收成 scan-characters 可合并的草稿；缺 rows 时不要传空数组，以免覆盖现有词库。 */
export function glossaryRowsForScan(rows) {
  return (Array.isArray(rows) ? rows : []).map((row) => {
    const comment = String(row?.info ?? row?.comment ?? '');
    return {
      ...row,
      src: String(row?.src ?? ''),
      dst: String(row?.dst ?? ''),
      type: String(row?.type ?? ''),
      comment,
      info: comment,
      case_sensitive: row?.case_sensitive === true,
      candidate: row?.candidate === true,
      candidate_confirmed: row?.candidate_confirmed === true,
      record_id: row?.record_id ?? '',
    };
  });
}

export function lexiconJobRunning(job) {
  const result = job?.result && typeof job.result === 'object' ? job.result : null;
  return Boolean(job && (job.status === 'pending' || job.status === 'running' || result?.worker_active));
}

/** 只接受当前项目、当前输出目录下的指定词库任务。 */
export function acceptLexiconJob(job, kind, projectKey, outputFolder) {
  const result = job?.result && typeof job.result === 'object' ? job.result : null;
  if (!job || job.kind !== kind || !result) return null;
  return result.project_key === projectKey && result.output_folder === outputFolder ? job : null;
}

/** 术语表转角色卡结果文案；非角色选中数 > 0 时追加提示。 */
export function glossaryConvertDoneMessage(doneTemplate, extraTemplate, result = {}) {
  const r = result && typeof result === 'object' ? result : {};
  const done = fillTemplate(doneTemplate, {
    added: r.added ?? 0,
    updated: r.updated ?? 0,
    skipped: r.skipped ?? 0,
  });
  const extraCount = safeNonNegInt(r.non_character_selected);
  if (extraCount <= 0) return done;
  const extra = fillTemplate(extraTemplate, { count: extraCount });
  return extra ? `${done} ${extra}` : done;
}

