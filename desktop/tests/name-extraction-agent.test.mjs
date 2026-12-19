import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';

const page = readFileSync(new URL('../renderer/src/pages/NameExtractionPage.tsx', import.meta.url), 'utf8');
const glossary = readFileSync(new URL('../renderer/src/pages/GlossaryPage.tsx', import.meta.url), 'utf8');
const zh = readFileSync(new URL('../renderer/src/i18n/zh.ts', import.meta.url), 'utf8');
const en = readFileSync(new URL('../renderer/src/i18n/en.ts', import.meta.url), 'utf8');

const AGENT_KEYS = [
  'asset_names_extract_agent',
  'asset_names_extract_agent_title',
  'asset_names_extract_agent_body',
  'asset_names_extract_agent_review',
  'asset_names_extract_agent_cancelled',
  'asset_names_extract_agent_failed',
  'asset_names_extract_agent_project_changed',
  'asset_names_extract_agent_glossary_failed',
];

test('人名提取页规则提取与 Agent 提取入口并列，文案分开', () => {
  assert.match(page, /t\('asset_names_extract'\)/);
  assert.match(page, /t\('asset_names_extract_agent'\)/);
  assert.match(page, /data-testid="name-extract-agent"/);
  assert.match(page, /\/api\/asset-suite\/names\/extract/);
  assert.match(zh, /asset_names_extract: '规则提取'/);
  assert.match(en, /asset_names_extract: 'Extract with rules'/);
});

test('Agent 提取人名复用预估对话框，预估带 character_only，确认后走 scan-characters', () => {
  assert.match(page, /ExtractionScanDialog/);
  assert.match(page, /characterScanDialogBody\(agentScanRows\)/);
  assert.match(page, /CHARACTER_SCAN_PATH/);
  assert.match(page, /checkpointScanRequestBody\(CHARACTER_SCAN_PATH, body, status\)/);
  assert.match(page, /\/api\/workbench\/glossary/);
  assert.match(page, /project_key: key/);
  assert.match(page, /output_folder: status\.output_folder/);
  assert.doesNotMatch(page, /scan-characters[\s\S]{0,200}character_only:\s*true/);
});

test('Agent 提取进度复用 AgentExtractionFeedback，完成后提示去术语表审核', () => {
  assert.match(page, /AgentExtractionFeedback/);
  assert.match(page, /glossaryScanOutcome/);
  assert.match(page, /t\('asset_names_extract_agent_review'\)/);
  assert.match(page, /data-testid="name-extract-agent-stop"/);
  assert.match(page, /CHARACTER_SCAN_KIND/);
});

test('规则提取与 LLM 翻译入口仍在，术语表页 Agent 提取人名不受影响', () => {
  assert.match(page, /t\('asset_names_translate_llm'\)/);
  assert.match(page, /\/api\/lexicon\/glossary\/translate/);
  assert.match(glossary, /data-testid="glossary-extract-names"/);
  assert.match(glossary, /character_only: true/);
  assert.match(glossary, /\/api\/lexicon\/glossary\/scan-characters/);
});

test('新增 Agent 提取文案在 zh/en 同步', () => {
  for (const key of AGENT_KEYS) {
    assert.match(zh, new RegExp(`${key}:`));
    assert.match(en, new RegExp(`${key}:`));
  }
  assert.match(zh, /请到术语表页审核确认/);
  assert.match(en, /Review them on the Glossary page/);
  assert.match(zh, /合并基于已保存的术语表/);
  assert.match(zh, /若术语表页有未保存修改，请先保存/);
  assert.match(en, /Merging uses the saved glossary/);
  assert.match(en, /if the Glossary page has unsaved changes, save them first/);
});
