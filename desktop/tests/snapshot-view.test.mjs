import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';

import { formatSnapshotLocalTime, snapshotReasonLabel, SNAPSHOT_REASON_KEYS } from '../renderer/src/lib/snapshotView.mjs';

const zh = readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
const en = readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');

test('snapshot created_at is formatted in local time and invalid values stay raw', () => {
  const formatted = formatSnapshotLocalTime('2026-12-19T15:39:00.123456+00:00');
  assert.notEqual(formatted, '2026-12-19T15:39:00.123456+00:00');
  assert.ok(formatted.length > 0);
  assert.equal(formatSnapshotLocalTime(''), '');
  assert.equal(formatSnapshotLocalTime('not-a-date'), 'not-a-date');
});

test('known snapshot reasons map to i18n keys; unknown reasons stay raw', () => {
  const t = (key) => `label:${key}`;
  for (const [reason, key] of Object.entries(SNAPSHOT_REASON_KEYS)) {
    assert.equal(snapshotReasonLabel(reason, t), `label:${key}`);
    assert.match(zh, new RegExp(`${key}:`));
    assert.match(en, new RegExp(`${key}:`));
  }
  assert.equal(snapshotReasonLabel('custom_reason', t), 'custom_reason');
});
