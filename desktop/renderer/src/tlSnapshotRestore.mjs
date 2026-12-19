/** 快照回档 job 的进度与错误文案，供页面轮询与测试共用。 */

const TERMINAL = new Set(['done', 'failed', 'cancelled']);

export function isTerminalRestoreStatus(status) {
  return TERMINAL.has(String(status ?? '').trim().toLowerCase());
}

export function stripRestoreErrorPrefix(text) {
  return String(text ?? '').replace(/^(RuntimeError|TlBackupError|Exception):\s*/i, '').trim();
}

export function restoreJobResult(job) {
  return job?.result && typeof job.result === 'object' && !Array.isArray(job.result) ? job.result : {};
}

export function restoreJobProgress(job, snapshotId) {
  const result = restoreJobResult(job);
  const done = Number(job?.done);
  const total = Number(job?.total);
  const fraction = Number(job?.progress);
  const safeDone = Number.isFinite(done) && done > 0 ? Math.floor(done) : 0;
  const safeTotal = Number.isFinite(total) && total > 0 ? Math.floor(total) : 0;
  let percent = 0;
  if (Number.isFinite(fraction)) {
    percent = Math.round(Math.min(1, Math.max(0, fraction)) * 100);
  } else if (safeTotal > 0) {
    percent = Math.round((safeDone / safeTotal) * 100);
  }
  return {
    snapshotId: String(snapshotId ?? result.snapshot_id ?? ''),
    message: String(result.message ?? '').trim(),
    done: safeDone,
    total: safeTotal,
    percent,
  };
}

export function restoreJobErrorText(job, fallback = '') {
  const result = restoreJobResult(job);
  const raw = String(job?.error || result.message || fallback || '').trim();
  return stripRestoreErrorPrefix(raw) || String(fallback ?? '').trim();
}
