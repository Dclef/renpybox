import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildSnippet,
  findActiveLabelAtLine,
  formatFileSize,
  insertAtRange,
  lineNumberAtOffset,
  lineOffsetForLineNumber,
  normalizeLintFilePath,
  parseLabelsFromText,
} from '../renderer/src/studioView.mjs';

test('parseLabelsFromText extracts top-level and parameterized labels with 1-based lines', () => {
  const script = [
    'define e = Character("Eileen")',
    '',
    'label start:',
    '    e "Hello"',
    'label chapter_one(route="a"):',
    '    label .sub_branch:',
    '        return',
  ].join('\r\n');

  assert.deepEqual(parseLabelsFromText(script), [
    { id: 'start', line: 3 },
    { id: 'chapter_one', line: 5 },
    { id: '.sub_branch', line: 6 },
  ]);
});

test('findActiveLabelAtLine locates enclosing label for cursor position', () => {
  const labels = [
    { id: 'start', line: 3 },
    { id: 'ch1', line: 12 },
    { id: 'ending', line: 40 },
  ];
  assert.equal(findActiveLabelAtLine(labels, 1), null);
  assert.deepEqual(findActiveLabelAtLine(labels, 3), { id: 'start', line: 3 });
  assert.deepEqual(findActiveLabelAtLine(labels, 11), { id: 'start', line: 3 });
  assert.deepEqual(findActiveLabelAtLine(labels, 25), { id: 'ch1', line: 12 });
  assert.deepEqual(findActiveLabelAtLine(labels, 99), { id: 'ending', line: 40 });
});

test('lineNumberAtOffset and lineOffsetForLineNumber round-trip accurately', () => {
  const text = 'line1\nline2\nline3';
  assert.equal(lineNumberAtOffset(text, 0), 1);
  assert.equal(lineNumberAtOffset(text, 6), 2);
  assert.equal(lineNumberAtOffset(text, 12), 3);

  assert.deepEqual(lineOffsetForLineNumber(text, 1), { start: 0, end: 5 });
  assert.deepEqual(lineOffsetForLineNumber(text, 2), { start: 6, end: 11 });
  assert.deepEqual(lineOffsetForLineNumber(text, 3), { start: 12, end: 17 });
  assert.deepEqual(lineOffsetForLineNumber(text, 99), { start: 17, end: 17 });
});

test('buildSnippet produces valid Ren\'Py statements', () => {
  assert.equal(buildSnippet('dialogue', { speaker: 'guide', text: 'Hi "there"' }), 'guide "Hi \\"there\\""');
  assert.equal(buildSnippet('dialogue', { text: 'Narration' }), '"Narration"');
  assert.equal(buildSnippet('scene', { tag: 'bg_sky' }), 'scene bg_sky with fade');
  assert.equal(buildSnippet('show', { tag: 'alice happy' }), 'show alice happy at center');
  assert.equal(buildSnippet('music', { path: 'audio/bgm.ogg' }), 'play music "audio/bgm.ogg" fadein 1.0');
  assert.equal(buildSnippet('font', { path: 'fonts/noto.ttf' }), 'define gui.text_font = "fonts/noto.ttf"');
  assert.match(buildSnippet('label', { name: '123 intro!' }), /^label scene_123_intro:/);
  assert.match(buildSnippet('menu'), /^menu:\n {4}"/);
});

test('insertAtRange handles top-level labels and indentation-aware block snippets', () => {
  const base = 'label start:\n    "Hi"\n';
  const topLevel = insertAtRange(base, base.length, base.length, buildSnippet('label', { name: 'next_part' }));
  assert.equal(topLevel.content, 'label start:\n    "Hi"\n\nlabel next_part:\n    "新剧情段落。"\n    return');

  // Cursor right after `label start:` colon should indent +4 spaces on next line
  const colonPos = 'label start:'.length;
  const afterColon = insertAtRange('label start:\n    return\n', colonPos, colonPos, 'scene bg room with fade');
  assert.equal(afterColon.content, 'label start:\n    scene bg room with fade\n    return\n');

  // Cursor on blank line directly under `label start:` inherits 4-space block indent
  const blankText = 'label start:\n\n    return\n';
  const blankPos = 'label start:\n'.length;
  const onBlank = insertAtRange(blankText, blankPos, blankPos, 'e "Hello"');
  assert.equal(onBlank.content, 'label start:\n    e "Hello"\n    return\n');
});

test('normalizeLintFilePath extracts game-relative .rpy paths and ignores tl/ or rpyc', () => {
  assert.equal(normalizeLintFilePath('game/script.rpy'), 'script.rpy');
  assert.equal(normalizeLintFilePath('./game/scenes/ch1.rpy'), 'scenes/ch1.rpy');
  assert.equal(normalizeLintFilePath('C:\\Projects\\MyVN\\game\\characters.rpy'), 'characters.rpy');
  assert.equal(normalizeLintFilePath('game/tl/chinese/script.rpy'), null);
  assert.equal(normalizeLintFilePath('game/script.rpyc'), null);
  assert.equal(normalizeLintFilePath(''), null);
});

test('formatFileSize formats bytes cleanly', () => {
  assert.equal(formatFileSize(0), '0 B');
  assert.equal(formatFileSize(512), '512 B');
  assert.equal(formatFileSize(2560), '2.5 KB');
  assert.equal(formatFileSize(1.5 * 1024 * 1024), '1.5 MB');
});
