import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';

import {
  isTerminalRestoreStatus,
  restoreJobErrorText,
  restoreJobProgress,
  stripRestoreErrorPrefix,
} from '../renderer/src/lib/tlSnapshotRestore.mjs';

test('回档 job 进度读取 message / done / total / percent', () => {
  const progress = restoreJobProgress({
    id: 'j1', kind: 'tl_snapshot_restore', status: 'running',
    total: 10, done: 4, progress: 0.4, error: null, created_at: 1, updated_at: 2,
    result: { message: '正在恢复 4/10 个文件', snapshot_id: 'snap-1' },
  }, 'snap-1');
  assert.deepEqual(progress, {
    snapshotId: 'snap-1',
    message: '正在恢复 4/10 个文件',
    done: 4,
    total: 10,
    percent: 40,
  });
  assert.equal(isTerminalRestoreStatus('done'), true);
  assert.equal(isTerminalRestoreStatus('running'), false);
});

test('失败文案去掉 RuntimeError 前缀，缺 error 时回退 result.message', () => {
  assert.equal(stripRestoreErrorPrefix('RuntimeError: 快照不存在'), '快照不存在');
  assert.equal(
    restoreJobErrorText({ error: 'RuntimeError: 磁盘已满', result: { message: 'ignored' } }, '回档失败'),
    '磁盘已满',
  );
  assert.equal(
    restoreJobErrorText({ error: null, result: { message: 'TlBackupError: 语言不匹配' } }, '回档失败'),
    '语言不匹配',
  );
});

test('页面改走 restore-job，弹窗接收 progress', () => {
  const extract = readFileSync(new URL('../renderer/src/pages/ExtractToTlPage.tsx', import.meta.url), 'utf8');
  const onekey = readFileSync(new URL('../renderer/src/pages/OneKeyTranslatePage.tsx', import.meta.url), 'utf8');
  const modal = readFileSync(new URL('../renderer/src/pages/TlSnapshotModal.tsx', import.meta.url), 'utf8');
  const api = readFileSync(new URL('../renderer/src/api.ts', import.meta.url), 'utf8');
  const hook = readFileSync(new URL('../renderer/src/pages/useTlSnapshotRestore.ts', import.meta.url), 'utf8');
  assert.match(api, /startRestoreTlSnapshot/);
  assert.match(api, /\/api\/extract\/snapshots\/restore-job/);
  assert.match(api, /restoreTlSnapshot/);
  assert.doesNotMatch(extract, /restoreTlSnapshot/);
  assert.doesNotMatch(onekey, /restoreTlSnapshot/);
  assert.match(extract, /useTlSnapshotRestore/);
  assert.match(onekey, /useTlSnapshotRestore/);
  assert.match(extract, /progress=\{restoreProgress\}/);
  assert.match(onekey, /progress=\{restoreProgress\}/);
  assert.match(modal, /progress/);
  assert.match(modal, /tl-snapshot-restore-progress/);
  assert.match(modal, /extract_tl_snapshot_restore_progress/);
  assert.match(modal, /closable=\{!restoring\}/);
  assert.match(hook, /getJob/);
  assert.match(hook, /300/);
  const zh = readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
  const en = readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');
  for (const key of [
    'extract_tl_snapshot_restore_starting',
    'extract_tl_snapshot_restore_progress',
    'extract_tl_snapshot_restore_failed',
    'extract_tl_snapshot_restore_cancelled',
    'workbench_import_column_mapping',
    'workbench_import_skipped_no_name',
    'workbench_character_faction',
  ]) {
    assert.match(zh, new RegExp(`${key}:`));
    assert.match(en, new RegExp(`${key}:`));
  }
});