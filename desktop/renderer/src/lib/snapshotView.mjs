/** tl 快照展示：本地时区时间与 reason 文案映射。未知 reason 原样返回。 */

export const SNAPSHOT_REASON_KEYS = {
  incremental_extract: 'extract_tl_snapshot_reason_incremental_extract',
  full_extract: 'extract_tl_snapshot_reason_full_extract',
  incremental_merge: 'extract_tl_snapshot_reason_incremental_merge',
  incremental_apply: 'extract_tl_snapshot_reason_incremental_apply',
  full_apply: 'extract_tl_snapshot_reason_full_apply',
  agent_edit: 'extract_tl_snapshot_reason_agent_edit',
  pre_restore: 'extract_tl_snapshot_reason_pre_restore',
  manual: 'extract_tl_snapshot_reason_manual',
  reinject: 'extract_tl_snapshot_reason_reinject',
  restore_suspicious: 'extract_tl_snapshot_reason_restore_suspicious',
};

export function formatSnapshotLocalTime(value) {
  const raw = String(value ?? '').trim();
  if (!raw) return '';
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw);
  const date = new Date(hasZone || !raw.includes('T') ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString();
}

export function snapshotReasonLabel(reason, t) {
  const raw = String(reason ?? '').trim();
  const key = SNAPSHOT_REASON_KEYS[raw];
  if (!key || typeof t !== 'function') return raw;
  const label = t(key);
  return label || raw;
}
