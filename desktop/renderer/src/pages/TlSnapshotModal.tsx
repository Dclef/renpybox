import { Button, Modal, Tag } from 'antd';
import type { TlSnapshotEntry } from '../api';
import { formatSnapshotLocalTime, snapshotReasonLabel } from '../snapshotView.mjs';
import { Dialog } from '../ui';
import type { TextKey } from '../i18n';

export function TlSnapshotModal({
  open,
  loading,
  snapshots,
  restoringId,
  engineBusy,
  confirmSnapId,
  t,
  onClose,
  onAskRestore,
  onCancelConfirm,
  onConfirmRestore,
}: {
  open: boolean;
  loading: boolean;
  snapshots: TlSnapshotEntry[];
  restoringId: string;
  engineBusy: boolean;
  confirmSnapId: string;
  t: (key: TextKey) => string;
  onClose: () => void;
  onAskRestore: (snapshotId: string) => void;
  onCancelConfirm: () => void;
  onConfirmRestore: (snapshotId: string) => void;
}) {
  return (
    <>
      <Modal open={open} onCancel={() => { if (!restoringId) onClose(); }} footer={null} title={t('extract_tl_snapshots_title')} width={680}>
        {loading ? <p>…</p> : !snapshots.length ? <p>{t('extract_tl_snapshots_empty')}</p> : (
          <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
            {snapshots.map((snap) => {
              const rawBytes = Number(snap.total_bytes ?? snap.size_bytes ?? 0);
              const sizeKb = Number.isFinite(rawBytes) && rawBytes > 0 ? Math.max(1, Math.round(rawBytes / 1024)) : 0;
              const meta = t('extract_tl_snapshot_meta')
                .replace('{time}', formatSnapshotLocalTime(snap.created_at))
                .replace('{files}', String(snap.file_count))
                .replace('{kb}', String(sizeKb));
              return (
                <li key={snap.snapshot_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '8px 10px', borderRadius: 6, background: 'var(--rb-surface-subtle)' }}>
                  <div>
                    <div><strong>{snap.snapshot_id}</strong> <Tag>{snapshotReasonLabel(snap.reason, (key) => t(key as TextKey))}</Tag></div>
                    <small>{meta}</small>
                  </div>
                  <Button size="small" loading={restoringId === snap.snapshot_id} disabled={Boolean(restoringId) || engineBusy} onClick={() => onAskRestore(snap.snapshot_id)}>
                    {t('extract_tl_snapshot_restore')}
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
      </Modal>
      {confirmSnapId ? (
        <Dialog
          title={t('extract_tl_snapshot_restore_confirm_title')}
          confirmText={t('extract_tl_snapshot_restore')}
          onCancel={onCancelConfirm}
          onConfirm={() => {
            if (engineBusy) return;
            onConfirmRestore(confirmSnapId);
          }}
        >
          {t('extract_tl_snapshot_restore_confirm_body').replace('{id}', confirmSnapId)}
        </Dialog>
      ) : null}
    </>
  );
}
