/** 角色卡导入弹窗的纯函数：列映射、草稿勾选与提交载荷。 */

export const DEFAULT_IMPORT_FIELDS = [
  'name',
  'name_translation',
  'aliases',
  'identity',
  'personality',
  'speech_style',
  'faction',
  'relationship_notes',
  'prompt_notes',
];

export const IMPORT_FIELD_LABEL_KEYS = {
  name: 'workbench_character_name',
  name_translation: 'workbench_character_name_translation',
  aliases: 'workbench_character_aliases',
  identity: 'workbench_character_identity',
  personality: 'workbench_character_personality',
  speech_style: 'workbench_character_speech_style',
  faction: 'workbench_character_faction',
  relationship_notes: 'workbench_character_relationship_notes',
  prompt_notes: 'workbench_character_prompt_notes',
};

export const WORLDBOOK_EDIT_FIELDS = [
  'name',
  'name_translation',
  'aliases',
  'identity',
  'personality',
  'speech_style',
  'faction',
  'relationship_notes',
  'prompt_notes',
];

const LIST_EDIT_FIELDS = new Set(['aliases']);

export function asStringRecord(value) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return {};
  const out = {};
  for (const [key, item] of Object.entries(value)) {
    out[String(key)] = String(item ?? '');
  }
  return out;
}

export function initialMappingFromPreview(preview) {
  const mapping = asStringRecord(preview?.mapping);
  if (Object.keys(mapping).length) return mapping;
  return asStringRecord(preview?.suggested_mapping);
}

/** 提交给后端的完整表头映射；未导入列保留空串。 */
export function mappingPayload(headers, mapping) {
  const source = asStringRecord(mapping);
  const out = {};
  for (const header of Array.isArray(headers) ? headers : []) {
    const key = String(header ?? '');
    if (!key) continue;
    out[key] = String(source[key] ?? '');
  }
  return out;
}

export function mappingJson(headers, mapping) {
  return JSON.stringify(mappingPayload(headers, mapping));
}

export function supportedImportFields(preview) {
  const raw = Array.isArray(preview?.supported_fields) ? preview.supported_fields : DEFAULT_IMPORT_FIELDS;
  const fields = raw.map((item) => String(item ?? '').trim()).filter(Boolean);
  return fields.length ? fields : [...DEFAULT_IMPORT_FIELDS];
}

export function usedImportFields(mapping, exceptHeader = '') {
  const used = new Set();
  for (const [header, field] of Object.entries(asStringRecord(mapping))) {
    if (header === exceptHeader) continue;
    if (field) used.add(field);
  }
  return used;
}

export function draftKey(card, index) {
  const item = card && typeof card === 'object' ? card : {};
  const id = String(item.id ?? '').trim();
  return id ? `${index}:${id}` : `idx:${index}`;
}

export function cardFieldText(card, field) {
  const value = card && typeof card === 'object' ? card[field] : '';
  if (Array.isArray(value)) return value.map((item) => String(item ?? '').trim()).filter(Boolean).join(', ');
  return String(value ?? '');
}

export function applyCardField(card, field, text) {
  const next = { ...(card && typeof card === 'object' ? card : {}) };
  const raw = String(text ?? '');
  if (LIST_EDIT_FIELDS.has(field)) {
    next[field] = raw.split(/[,，;；]/).map((item) => item.trim()).filter(Boolean);
  } else {
    next[field] = raw;
  }
  return next;
}

export function selectedDraftCards(drafts, selectedKeys) {
  const selected = selectedKeys instanceof Set ? selectedKeys : new Set(selectedKeys ?? []);
  return (Array.isArray(drafts) ? drafts : []).filter((card, index) => selected.has(draftKey(card, index)));
}

export function namedDraftCards(cards) {
  return (Array.isArray(cards) ? cards : []).filter((card) => String(card?.name ?? '').trim());
}

export function allDraftKeys(drafts) {
  return (Array.isArray(drafts) ? drafts : []).map((card, index) => draftKey(card, index));
}
