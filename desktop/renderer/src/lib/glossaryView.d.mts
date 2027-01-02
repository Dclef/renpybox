export interface GlossaryScanOutcome {
  applyRows: boolean;
  applyIds: boolean;
  markDirty: boolean;
  warning: string;
  hasWarning: boolean;
  cancelled: boolean;
  partial: boolean;
  zeroSuccess: boolean;
}

export function glossaryScanOutcome(
  result?: Record<string, unknown> | null,
  status?: string | null,
  partialFallback?: string,
): GlossaryScanOutcome;

export interface RecentChunkView {
  index: number;
  traceId: string;
  status: string;
  sources: string[];
  elapsedSeconds: number;
  reasoningExcerpt: string;
  outputCount: number;
  warningReason: string;
}

export interface ExtractionProgressView {
  phase: string;
  plannedTotal: number;
  truncatedChunks: number;
  totalChunks: number;
  completedChunks: number;
  successfulChunks: number;
  failedChunks: number;
  pendingChunks: number;
  elapsedSeconds: number;
  activeChunks: Array<{ index: number; sources: string[]; elapsedSeconds: number; reasoning: string }>;
  recentChunks: RecentChunkView[];
  candidateCount: number;
  candidates: Array<{ src: string; type: string; evidence: string; source: string; line: number }>;
  candidatesTruncated: boolean;
}

export interface WarningDigest {
  total: number;
  items: string[];
  preview: string[];
  hasMore: boolean;
  collapsed: boolean;
}

export interface WarningHeadline {
  hasChunkSummary: boolean;
  successful: number;
  total: number;
  failed: number;
  pending: number;
  warningCount: number;
  coverageIncomplete: boolean;
}

export function jobProgressPercent(fraction?: unknown): number;
export function fillTemplate(text?: unknown, vars?: Record<string, string | number>): string;
export function formatSeconds(seconds?: unknown): number;
export function jobElapsedSeconds(createdAt?: unknown, updatedAt?: unknown): number | null;
export function normalizeExtractionProgress(raw?: unknown): ExtractionProgressView | null;
export function warningDigest(warnings?: unknown, warningText?: string | null): WarningDigest;
export function warningHeadline(view?: ExtractionProgressView | null, digest?: WarningDigest | null, result?: unknown): WarningHeadline;

export interface CheckpointFeedback {
  reusedChunks: number | null;
  requestedChunks: number | null;
  status: '' | 'new' | 'resumed' | 'complete' | 'corrupt' | 'incompatible' | 'unavailable' | 'superseded';
  resumeAvailable: boolean;
}
export function isCheckpointScanPath(path?: unknown): boolean;
export function hasCheckpointResumeCapability(response?: unknown): boolean;
export function checkpointScanRequestBody(path: string, body: Record<string, unknown>, capabilities?: unknown, mode?: 'resume' | 'restart'): Record<string, unknown>;
export function checkpointFeedback(result?: unknown): CheckpointFeedback;
export function readApiError(error?: unknown): { status: number; message: string };
export function estimateDialogActions(input?: { checking?: boolean; estimating?: boolean; errorStatus?: number }): {
  confirmDisabled: boolean;
  skipDisabled: boolean;
  showSkip: boolean;
  showRetry: boolean;
  clientError: boolean;
};
export function glossaryConvertDoneMessage(doneTemplate?: unknown, extraTemplate?: unknown, result?: Record<string, unknown> | null): string;
export function glossaryCaseConflictIndexes(rows: readonly { src?: string; dst?: string; case_sensitive?: boolean }[] | null | undefined): Set<number>;
export const CHARACTER_SCAN_PATH: '/api/lexicon/glossary/scan-characters';
export const CHARACTER_SCAN_KIND: 'lexicon_scan_characters';
export function characterScanDialogBody(rows?: unknown): { confirm: true; character_only: true; rows: Record<string, unknown>[] };
export function glossaryRowsForScan(rows?: unknown): Record<string, unknown>[];
export function lexiconJobRunning(job?: { status?: string; result?: unknown } | null): boolean;
export function acceptLexiconJob<T extends { kind?: string; result?: unknown }>(
  job: T | null | undefined,
  kind: string,
  projectKey: string,
  outputFolder: string,
): T | null;

