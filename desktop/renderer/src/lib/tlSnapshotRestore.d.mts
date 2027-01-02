import type { JobSnapshot } from '../types';

export interface TlRestoreProgress {
  snapshotId: string;
  message: string;
  done: number;
  total: number;
  percent: number;
}

export function isTerminalRestoreStatus(status?: unknown): boolean;
export function stripRestoreErrorPrefix(text?: unknown): string;
export function restoreJobResult(job?: JobSnapshot | null): Record<string, unknown>;
export function restoreJobProgress(job?: JobSnapshot | null, snapshotId?: string): TlRestoreProgress;
export function restoreJobErrorText(job?: JobSnapshot | null, fallback?: string): string;
