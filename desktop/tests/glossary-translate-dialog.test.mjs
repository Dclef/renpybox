import assert from 'node:assert/strict';
import test from 'node:test';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { readFileSync } from 'node:fs';
import { buildSync } from 'esbuild';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const built = buildSync({
  stdin: {
    contents: "export { GlossaryTranslateDialog, GlossaryTranslateOptions } from './renderer/src/pages/GlossaryTranslateDialog'; export { zh } from './renderer/src/i18n/zh';",
    resolveDir: fileURLToPath(new URL('../', import.meta.url)),
    loader: 'ts',
  },
  bundle: true, write: false, platform: 'node', format: 'cjs', packages: 'external',
  jsx: 'automatic', loader: { '.css': 'empty' }, logLevel: 'silent',
});
const module = { exports: {} };
new Function('require', 'module', 'exports', built.outputFiles[0].text)(require, module, module.exports);
const { GlossaryTranslateOptions, zh } = module.exports;
const t = (key) => zh[key];
const pageSource = readFileSync(new URL('../renderer/src/pages/GlossaryPage.tsx', import.meta.url), 'utf8');
const dialogSource = readFileSync(new URL('../renderer/src/pages/GlossaryTranslateDialog.tsx', import.meta.url), 'utf8');

const htmlFor = (mode) => renderToStaticMarkup(createElement(GlossaryTranslateOptions, {
  count: 2, mode, useContext: true, onChange() {}, t,
}));

test('translate dialog offers context choices and disables them for quick translate', () => {
  const llm = htmlFor('llm');
  assert.match(llm, /本次将翻译 2 条词条。/);
  assert.match(llm, /带上词条出处原句（推荐）/);
  assert.match(llm, /只翻译词条本身/);
  assert.equal((llm.match(/type="radio"/g) || []).length, 2);
  assert.match(dialogSource, /confirmText=\{t\('lexicon_translate_confirm'\)\}/);
  assert.doesNotMatch(llm, /glossary-translate-fast-note/);
  const fast = htmlFor('fast');
  assert.match(fast, /data-testid="glossary-translate-fast-note"/);
  assert.match(fast, /快速翻译引擎不支持语境/);
  assert.match(fast, /disabled=""/);
  assert.match(dialogSource, /onConfirm\(fast \? false : useContext\)/);
});

test('glossary page opens the translate dialog before sending use_context', () => {
  const llmAt = pageSource.indexOf("setPendingTranslate({ mode: 'llm'");
  const llmButton = pageSource.slice(pageSource.lastIndexOf('<Button', llmAt), pageSource.indexOf('</Button>', llmAt));
  assert.match(llmButton, /setPendingTranslate\(/);
  assert.doesNotMatch(llmButton, /askJob\(/);
  assert.doesNotMatch(llmButton, /pendingTranslateIndices/);
  const confirmAt = pageSource.indexOf('pendingTranslateIndices.current = next.indices');
  const confirm = pageSource.slice(confirmAt, confirmAt + 500);
  assert.match(confirm, /askJob\('\/api\/lexicon\/glossary\/translate'/);
  assert.match(confirm, /use_context: useContext/);
  assert.match(pageSource, /onCancel=\{\(\) => setPendingTranslate\(null\)\}/);
});
