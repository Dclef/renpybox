import { useEffect, useRef, useState } from 'react';

import { getJob, startRestoreTlSnapshot } from '../api';
import type { TextKey } from '../i18n';
import {
  isTerminalRestoreStatus,
  restoreJobErrorText,
  restoreJobProgress,
  type TlRestoreProgress,
} from '../lib/tlSnapshotRestore.mjs';

const POLL_MS = 300;

export function useTlSnapshotRestore({
  language,
  engineBusy,
  t,
  pushToast,
  refreshSnapshots,
}: {
  language: string;
  engineBusy: boolean;
  t: (key: TextKey) => string;
  pushToast: (tone: 'success' | 'warning' | 'error' | 'info', text: string) => void;
  refreshSnapshots: () => Promise<void> | void;
}) {
  const [restoringId, setRestoringId] = useState('');
  const [progress, setProgress] = useState<TlRestoreProgress | null>(null);
  const gen = useRef(0);
  const timer = useRef<number | null>(null);

  function stopPolling() {
    gen.current += 1;
    if (timer.current != null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
  }

  useEffect(() => () => stopPolling(), []);

  function finish() {
    stopPolling();
    setRestoringId('');
    setProgress(null);
  }

  async function restore(snapshotId: string) {
    if (engineBusy) {
      pushToast('warning', t('extract_tl_snapshot_engine_busy'));
      return;
    }
    stopPolling();
    const token = gen.current;
    setRestoringId(snapshotId);
    setProgress({
      snapshotId,
      message: t('extract_tl_snapshot_restore_starting'),
      done: 0,
      total: 0,
      percent: 0,
    });
    try {
      const started = await startRestoreTlSnapshot(snapshotId, language.trim() || 'chinese');
      if (token !== gen.current) return;
      const jobId = String(started.job?.id ?? '');
      if (!jobId) throw new Error(t('extract_tl_snapshot_restore_failed'));
      setProgress(restoreJobProgress(started.job, snapshotId));

      const poll = async () => {
        if (token !== gen.current) return;
        try {
          const job = await getJob(jobId);
          if (token !== gen.current) return;
          setProgress(restoreJobProgress(job, snapshotId));
          if (!isTerminalRestoreStatus(job.status)) {
            timer.current = window.setTimeout(() => void poll(), POLL_MS);
            return;
          }
          if (job.status === 'done') {
            pushToast('success', t('extract_tl_snapshot_restored').replace('{id}', snapshotId));
            finish();
            await refreshSnapshots();
            return;
          }
          const fallback = job.status === 'cancelled'
            ? t('extract_tl_snapshot_restore_cancelled')
            : t('extract_tl_snapshot_restore_failed');
          pushToast(job.status === 'cancelled' ? 'warning' : 'error', restoreJobErrorText(job, fallback));
          finish();
        } catch {
          if (token !== gen.current) return;
          timer.current = window.setTimeout(() => void poll(), POLL_MS);
        }
      };
      void poll();
    } catch (failure) {
      if (token !== gen.current) return;
      pushToast('error', failure instanceof Error ? failure.message : String(failure));
      finish();
    }
  }

  return { restoringId, progress, restore };
}
