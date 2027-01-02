import test from 'node:test';
import assert from 'node:assert/strict';

import {
  computeStageFromBlocks,
  createDefaultBlock,
  layoutStudioBlueprint,
  parseScriptToSceneGraph,
  sanitizeLabelId,
  serializeSceneGraphToScript,
} from '../renderer/src/pages/studio/studioBlocks.mjs';

test('parseScriptToSceneGraph and serializeSceneGraphToScript round-trip standard and raw blocks cleanly', () => {
  const source = [
    '# 序章脚本',
    'define a = Character("爱丽丝", color="#ff88cc")',
    '',
    'label start:',
    '    scene bg hall with fade',
    '    show alice happy at left with dissolve',
    '    play music "audio/theme.ogg" fadein 1.5',
    '    a "欢迎来到 \\"星光学院\\"！"',
    '    "旁白说明。"',
    '    if met_alice:',
    '        a "又见面了！"',
    '    pause 0.5',
    '    stop music fadeout 2.0',
    '    menu:',
    '        "去图书馆":',
    '            jump library',
    '        "结束":',
    '            return',
    '',
    'label library:',
    '    hide alice',
    '    a "这里很安静。"',
    '    return',
  ].join('\n');

  const graph = parseScriptToSceneGraph(source);
  assert.ok(graph.preamble.includes('define a = Character'));
  assert.equal(graph.scenes.length, 2);
  assert.equal(graph.scenes[0].id, 'start');
  assert.equal(graph.scenes[1].id, 'library');

  const types = graph.scenes[0].blocks.map((b) => b.type);
  assert.deepEqual(types, [
    'scene',
    'show',
    'music',
    'dialogue',
    'dialogue',
    'raw',
    'pause',
    'stop_music',
    'menu',
  ]);
  assert.equal(graph.scenes[0].blocks[1].position, 'left');
  assert.equal(graph.scenes[0].blocks[3].text, '欢迎来到 "星光学院"！');
  assert.equal(graph.scenes[0].blocks[5].code, 'if met_alice:\n    a "又见面了！"');
  assert.equal(graph.scenes[0].blocks[8].choices.length, 2);
  assert.equal(graph.scenes[0].blocks[8].choices[0].action, 'jump');
  assert.equal(graph.scenes[0].blocks[8].choices[0].target, 'library');
  assert.equal(graph.scenes[0].blocks[8].choices[1].action, 'return');

  const serialized = serializeSceneGraphToScript(graph);
  const reparsed = parseScriptToSceneGraph(serialized);
  assert.equal(reparsed.scenes.length, 2);
  assert.deepEqual(
    reparsed.scenes[0].blocks.map((b) => b.type),
    types,
  );
  assert.equal(reparsed.scenes[0].blocks[3].text, '欢迎来到 "星光学院"！');
  assert.equal(reparsed.scenes[0].blocks[5].code, 'if met_alice:\n    a "又见面了！"');
});

test('computeStageFromBlocks steps cleanly across scene, sprite, dialogue, and menu cards', () => {
  const blocks = [
    createDefaultBlock('scene', { tag: 'bg_room' }),
    createDefaultBlock('show', { tag: 'alice', position: 'left' }),
    createDefaultBlock('dialogue', { speaker: 'a', text: '第一句' }),
    createDefaultBlock('show', { tag: 'alice', position: 'right' }),
    createDefaultBlock('menu'),
  ];
  const characters = [{ var: 'a', name: '爱丽丝', color: '#ff88cc', image: 'alice', file: 'characters.rpy' }];
  const assets = {
    images: [
      { path: 'images/bg_room.png', name: 'bg_room.png', size: 10, ext: '.png', tag: 'bg_room' },
      { path: 'images/alice.png', name: 'alice.png', size: 10, ext: '.png', tag: 'alice' },
    ],
    audio: [],
    fonts: [],
  };

  const step2 = computeStageFromBlocks(blocks, 2, characters, assets, 'start');
  assert.equal(step2.background?.imagePath, 'images/bg_room.png');
  assert.equal(step2.sprites[0].position, 'left');
  assert.equal(step2.dialogue?.speakerName, '爱丽丝');
  assert.equal(step2.dialogue?.text, '第一句');
  assert.deepEqual(step2.choices, []);

  const step4 = computeStageFromBlocks(blocks, 4, characters, assets, 'start');
  assert.equal(step4.sprites[0].position, 'right');
  assert.deepEqual(step4.choices, ['选项一', '选项二']);
});

test('layoutStudioBlueprint places connected nodes in BFS columns, orphans right, and keeps manual drags', () => {
  const nodes = [
    { id: 'start', file: 'script.rpy', line: 1, end_line: 10, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 1, choice_count: 2, has_return: false, is_entry: true, is_orphan: false },
    { id: 'ch1', file: 'script.rpy', line: 11, end_line: 20, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 1, choice_count: 0, has_return: true, is_entry: false, is_orphan: false },
    { id: 'orphan', file: 'script.rpy', line: 21, end_line: 30, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 0, choice_count: 0, has_return: false, is_entry: false, is_orphan: true },
  ];
  const edges = [
    { from: 'start', to: 'ch1', kind: 'choice', label: '出发' },
    { from: 'ch1', to: 'start', kind: 'jump', label: '重来' },
  ];

  const auto = layoutStudioBlueprint(nodes, edges);
  const byId = Object.fromEntries(auto.nodes.map((n) => [n.id, n]));
  assert.ok(byId.ch1.x > byId.start.x);
  assert.ok(byId.orphan.x > byId.ch1.x);
  assert.equal(auto.edges.length, 2);
  assert.ok(auto.edges[0].d.startsWith('M '));

  const manual = layoutStudioBlueprint(nodes, edges, { ch1: { x: 500, y: 300 } });
  const ch1 = manual.nodes.find((n) => n.id === 'ch1');
  assert.equal(ch1?.x, 500);
  assert.equal(ch1?.y, 300);
});

test('sanitizeLabelId normalizes arbitrary names into valid Ren\'Py label identifiers', () => {
  assert.equal(sanitizeLabelId('library scene!'), 'library_scene');
  assert.equal(sanitizeLabelId('123intro'), 'scene_123intro');
  assert.equal(sanitizeLabelId('   '), 'new_scene');
});
