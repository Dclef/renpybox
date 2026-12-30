/**
 * 接口管理「思考参数格式」的静态契约（不启动 Electron / 不 build）。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const page = fs.readFileSync(path.join(root, 'renderer/src/pages/PlatformPage.tsx'), 'utf8');
const zh = fs.readFileSync(path.join(root, 'renderer/src/i18n/zh.ts'), 'utf8');
const en = fs.readFileSync(path.join(root, 'renderer/src/i18n/en.ts'), 'utf8');

function textOf(source, key) {
  const match = source.match(new RegExp(`\\b${key}\\s*:\\s*(['"\`])([\\s\\S]*?)\\1`));
  assert.ok(match, `缺少 i18n 键：${key}`);
  return match[2];
}

test('OpenAI 协议编辑器提供思考参数格式选择并覆盖全部模式', () => {
  assert.match(page, /editor\.api_format === 'OpenAI'/);
  for (const mode of [
    'auto',
    'reasoning_effort',
    'reasoning',
    'enable_thinking',
    'chat_template_kwargs',
    'thinking',
    'none',
  ]) {
    assert.match(page, new RegExp(`value:\\s*'${mode}'`));
  }
});

test('思考参数格式中英文案成对存在', () => {
  const keys = [
    'platform_thinking_param',
    'platform_thinking_param_help',
    'platform_thinking_param_auto',
    'platform_thinking_param_reasoning_effort',
    'platform_thinking_param_reasoning',
    'platform_thinking_param_enable_thinking',
    'platform_thinking_param_chat_template_kwargs',
    'platform_thinking_param_thinking',
    'platform_thinking_param_none',
  ];
  for (const key of keys) {
    assert.ok(textOf(zh, key).length > 0, `${key} 中文文案为空`);
    assert.ok(textOf(en, key).length > 0, `${key} 英文文案为空`);
  }
});
