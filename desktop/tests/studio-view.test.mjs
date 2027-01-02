import test from 'node:test';
import assert from 'node:assert/strict';

import {
  buildSnippet,
  computeStagePreviewState,
  findActiveLabelAtLine,
  formatFileSize,
  insertAtRange,
  lineNumberAtOffset,
  lineOffsetForLineNumber,
  normalizeLintFilePath,
  parseLabelsFromText,
  resolveImageAsset,
  stripRenpyTextTags,
} from '../renderer/src/pages/studio/studioView.mjs';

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

test('stripRenpyTextTags cleans inline tags while preserving escaped braces and quotes', () => {
  assert.equal(
    stripRenpyTextTags('{b}重要{/b}{w=0.5} \\"台词\\"\\n{{保留} [[变量]'),
    '重要 "台词"\n{保留} [变量]',
  );
});

test('resolveImageAsset matches spaces, underscores, and prefix fallback', () => {
  const images = [
    { path: 'images/bg_classroom.png', name: 'bg_classroom.png', size: 100, ext: '.png', tag: 'bg_classroom' },
    { path: 'images/alice_happy.png', name: 'alice_happy.png', size: 100, ext: '.png', tag: 'alice_happy' },
  ];
  assert.equal(resolveImageAsset('bg classroom', images)?.path, 'images/bg_classroom.png');
  assert.equal(resolveImageAsset('alice happy', images)?.path, 'images/alice_happy.png');
  assert.equal(resolveImageAsset('alice', images)?.path, 'images/alice_happy.png');
  assert.equal(resolveImageAsset('nonexistent', images), null);
});

test('computeStagePreviewState tracks scene, sprites, position updates, music, speaker, and menu choices', () => {
  const script = [
    'define a = Character("爱丽丝", color="#ff88cc")',
    '',
    'label start:',
    '    play music "audio/theme.ogg" fadein 1.0',
    '    scene bg classroom with fade',
    '    show alice happy at left',
    '    show bob at right',
    '    a "欢迎来到教室！"',
    '    show alice sad',
    '    hide bob',
    '    menu:',
    '        "去图书馆":',
    '            jump lib',
    '        "留在教室":',
    '            "你决定留下来。"',
  ].join('\n');

  const assets = {
    images: [
      { path: 'images/bg_classroom.png', name: 'bg_classroom.png', size: 100, ext: '.png', tag: 'bg_classroom' },
      { path: 'images/alice_happy.png', name: 'alice_happy.png', size: 100, ext: '.png', tag: 'alice_happy' },
    ],
    audio: [],
    fonts: [],
  };

  // At line 8: both sprites visible, alice dialogue with color
  const atDialogue = computeStagePreviewState(script, 8, [], assets);
  assert.equal(atDialogue.activeLabel, 'start');
  assert.equal(atDialogue.background?.imagePath, 'images/bg_classroom.png');
  assert.equal(atDialogue.music, 'audio/theme.ogg');
  assert.equal(atDialogue.sprites.length, 2);
  assert.equal(atDialogue.sprites[0].position, 'left');
  assert.equal(atDialogue.sprites[1].position, 'right');
  assert.equal(atDialogue.dialogue?.speakerName, '爱丽丝');
  assert.equal(atDialogue.dialogue?.speakerColor, '#ff88cc');
  assert.equal(atDialogue.dialogue?.text, '欢迎来到教室！');
  assert.deepEqual(atDialogue.choices, []);

  // At line 11 (menu:): alice kept 'left' position after expression update, bob hidden, choices populated
  const atMenu = computeStagePreviewState(script, 11, [], assets);
  assert.equal(atMenu.sprites.length, 1);
  assert.equal(atMenu.sprites[0].tag, 'alice sad');
  assert.equal(atMenu.sprites[0].position, 'left');
  assert.deepEqual(atMenu.choices, ['去图书馆', '留在教室']);
});

