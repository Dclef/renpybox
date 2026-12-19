export type AgentToolTone = 'running' | 'done' | 'cancelled' | 'failed';

export type AgentToolStatusKey =
  | 'agent_page_tool_status_running'
  | 'agent_page_tool_status_done'
  | 'agent_page_tool_status_cancelled'
  | 'agent_page_tool_status_timeout'
  | 'agent_page_tool_status_stale'
  | 'agent_page_tool_status_failed';

export function contextCompactedCount(message: { context_compacted_count?: number } | null | undefined): number;

export function contextCompactedNotice(message: { context_compacted_count?: number } | null | undefined, template?: string): string;

export function isAskUserConfirmation(confirmation: { kind?: string; name?: string } | null | undefined): boolean;

export function askUserOptions(confirmation: { options?: unknown; arguments?: { options?: unknown } } | null | undefined): string[];

export function toolStatusInfo(tool: { status?: string; code?: string } | null | undefined): { key: AgentToolStatusKey; tone: AgentToolTone };

export type AgentPlanStatus = 'pending' | 'in_progress' | 'completed' | 'blocked' | 'skipped';

export interface AgentPlanStep {
  id: string;
  title: string;
  status: AgentPlanStatus;
  note: string;
}

export const PLAN_STATUSES: readonly AgentPlanStatus[];

export function planSteps(tool: {
  name?: string;
  status?: string;
  arguments?: Record<string, unknown>;
  data?: Record<string, unknown>;
} | null | undefined): AgentPlanStep[] | null;

export function planProgress(steps: readonly { status?: string }[] | null | undefined): { done: number; total: number };

export function planCurrentStep(steps: readonly { title?: string; status?: string }[] | null | undefined): AgentPlanStep | null;

export function latestPlanSteps(messages: readonly { tools?: unknown[] }[] | null | undefined): AgentPlanStep[] | null;

export function formatToolSeconds(seconds: unknown): string;

export function toolArgSummary(args: Record<string, unknown> | null | undefined, limit?: number): string;

export function latestAssistantMessage(messages: readonly { id?: string; role?: string; status?: string; error_code?: string }[] | null | undefined): { id?: string; role?: string; status?: string; error_code?: string } | null;

export function canContinueAfterMaxIterations(input?: {
  sessionStatus?: string;
  connected?: boolean;
  message?: { role?: string; status?: string; error_code?: string } | null;
}): boolean;

export interface AgentQueuedMessage {
  id: string;
  text: string;
  attachments: unknown[];
}

export function enqueueAgentMessage(queue: readonly AgentQueuedMessage[] | null | undefined, item: { id?: string; text?: string; attachments?: unknown[] }): AgentQueuedMessage[];
export function removeQueuedAgentMessage(queue: readonly AgentQueuedMessage[] | null | undefined, id: string): AgentQueuedMessage[];
export function dequeueAgentMessage(queue: readonly AgentQueuedMessage[] | null | undefined): { next: AgentQueuedMessage | null; rest: AgentQueuedMessage[] };
export function canAutoSendQueuedMessage(input?: {
  connected?: boolean;
  sessionStatus?: string;
  confirmation?: unknown;
  pending?: boolean;
  paused?: boolean;
  queueLength?: number;
}): boolean;

export function languageFromTlPath(path: string | null | undefined): string;

export const AGENT_API_FORMATS: readonly string[];
export const MACHINE_API_FORMATS: readonly string[];

export function isMachineApiFormat(apiFormat: string | null | undefined): boolean;
export function isAgentPlatform(platform: { api_format?: string } | null | undefined): boolean;
export function selectableAgentPlatforms(platforms: unknown): { id: number; name?: string; model?: string; api_format?: string }[];

export const PIPELINE_STAGES: readonly ['detect', 'unpack', 'decompile', 'extract', 'translate', 'apply', 'fallback', 'done'];

export function stageKey(stage: string | null | undefined): string;

export function formatTokenCount(n: number | null | undefined): string;

export function budgetParts(budget: {
  context_window?: number;
  usable_tokens?: number;
  max_output_tokens?: number;
  max_messages?: number;
  max_iterations?: number;
} | null | undefined): { context: string; usable: string; output: string; messages: string; iterations: string };

export interface AgentMetricsParts {
  rounds: number;
  steps: number;
  requests: number;
  tokensPerSecond: number;
  inputTokens: string;
  outputTokens: string;
  totalTokens: string;
  cacheHitPercent: number | null;
  contextPercent: number;
  lastRoundSeconds: number;
  generationSeconds: number;
  hasData: boolean;
}

export function metricsParts(metrics: {
  iterations?: number;
  steps?: number;
  requests?: number;
  tokens_per_second?: number;
  input_tokens?: number;
  output_tokens?: number;
  total_tokens?: number;
  cache_hit_rate?: number | null;
  context_percent?: number;
  generation_seconds?: number;
  rounds?: readonly { seconds?: number }[];
} | null | undefined): AgentMetricsParts;
