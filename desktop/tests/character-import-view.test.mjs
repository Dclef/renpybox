import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';

import {
  allDraftKeys,
  applyCardField,
  cardFieldText,
  draftKey,
  initialMappingFromPreview,
  mappingJson,
  mappingPayload,
  namedDraftCards,
  selectedDraftCards,
  supportedImportFields,
  usedImportFields,
} from '../renderer/src/pages/workbench/characterImportView.mjs';

test('预览映射优先用 mapping，缺省回退 suggested_mapping', () => {
  assert.deepEqual(
    initialMappingFromPreview({ mapping: { 姓名: 'name' }, suggested_mapping: { 姓名: 'name_translation' } }),
    { 姓名: 'name' },
  );
  assert.deepEqual(
    initialMappingFromPreview({ suggested_mapping: { name_cn: 'name_translation' } }),
    { name_cn: 'name_translation' },
  );
});

test('mapping_json 覆盖全部表头，未导入列保留空串', () => {
  const payload = mappingPayload(['角色', '译名', '备注'], { 角色: 'name', 译名: '' });
  assert.deepEqual(payload, { 角色: 'name', 译名: '', 备注: '' });
  assert.equal(mappingJson(['角色'], { 角色: 'name' }), '{"角色":"name"}');
});

test('supported_fields 缺省时回退内置字段，已占用字段可识别', () => {
  assert.deepEqual(supportedImportFields({}), [
    'name', 'name_translation', 'aliases', 'identity', 'personality', 'speech_style', 'faction', 'relationship_notes', 'prompt_notes',
  ]);
  assert.deepEqual(supportedImportFields({ supported_fields: ['name', 'faction'] }), ['name', 'faction']);
  assert.deepEqual([...usedImportFields({ 角色: 'name', 译名: 'name_translation' }, '译名')], ['name']);
});

test('世界观草稿勾选只提交选中且有名称的卡，改名不丢勾选键', () => {
  const drafts = [
    { id: 'a', name: '艾莉', aliases: ['A'] },
    { id: 'b', name: '' },
    { name: '无名氏' },
  ];
  const keys = allDraftKeys(drafts);
  assert.equal(draftKey(drafts[0], 0), '0:a');
  const selected = selectedDraftCards(drafts, [keys[0], keys[1]]);
  assert.equal(selected.length, 2);
  assert.deepEqual(namedDraftCards(selected).map((card) => card.id), ['a']);
  const renamed = applyCardField(drafts[0], 'name', '艾莉娅');
  assert.equal(draftKey(renamed, 0), '0:a');
  assert.equal(cardFieldText({ aliases: ['甲', '乙'] }, 'aliases'), '甲, 乙');
  assert.deepEqual(applyCardField({}, 'aliases', '甲，乙;丙').aliases, ['甲', '乙', '丙']);
});

test('导入弹窗源码包含列映射、skipped_no_name 与世界观勾选提交', () => {
  const source = readFileSync(new URL('../renderer/src/pages/workbench/CharacterImportModal.tsx', import.meta.url), 'utf8');
  assert.match(source, /mapping_json/);
  assert.match(source, /skipped_no_name|skippedNoName/);
  assert.match(source, /workbench_import_column_skip/);
  assert.match(source, /preview: false, cards/);
  assert.match(source, /Checkbox/);
  const api = readFileSync(new URL('../renderer/src/api.ts', import.meta.url), 'utf8');
  assert.match(api, /supported_fields/);
  assert.match(api, /suggested_mapping/);
  assert.match(api, /skipped_no_name/);
});
