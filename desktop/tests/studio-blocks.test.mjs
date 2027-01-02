import test from 'node:test';
import assert from 'node:assert/strict';

import {
  BLUEPRINT_METRICS,
  computeStageFromBlocks,
  connectNodeBlocks,
  createDefaultBlock,
  disconnectEdgeFromBlocks,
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

test('parseScriptToSceneGraph produces deterministic IDs across edits to prevent input focus loss', () => {
  const before = [
    'label start:',
    '    a "你好"',
    '    menu:',
    '        "选项A":',
    '            "回应A"',
  ].join('\n');
  const after = [
    'label start:',
    '    a "你好，世界"',
    '    menu:',
    '        "选项A已改":',
    '            "回应A已改"',
  ].join('\n');

  const g1 = parseScriptToSceneGraph(before);
  const g2 = parseScriptToSceneGraph(after);
  assert.equal(g1.scenes[0].blocks[0].id, g2.scenes[0].blocks[0].id);
  assert.equal(g1.scenes[0].blocks[1].id, g2.scenes[0].blocks[1].id);
  assert.equal(g1.scenes[0].blocks[1].choices[0].id, g2.scenes[0].blocks[1].choices[0].id);
});

test('multi-line dialogue, backslashes, quotes, and empty choice labels round-trip without double-escaping', () => {
  const graph = parseScriptToSceneGraph([
    'label start:',
    '    a "第一行\\n第二行 \\\\ \\"引用\\""',
    '    menu:',
    '        "":',
    '            return',
  ].join('\n'));

  assert.equal(graph.scenes[0].blocks[0].text, '第一行\n第二行 \\ "引用"');
  assert.equal(graph.scenes[0].blocks[1].choices[0].text, '');

  const serialized = serializeSceneGraphToScript(graph);
  const reparsed = parseScriptToSceneGraph(serialized);
  assert.equal(reparsed.scenes[0].blocks[0].text, '第一行\n第二行 \\ "引用"');
  assert.equal(reparsed.scenes[0].blocks[1].choices[0].text, '');
});

test('lossless round-trip preserves omitted optional clauses and keeps advanced scene/show transforms in raw', () => {
  const source = [
    'label start:',
    '    scene bg hall',
    '    show alice',
    '    play music "audio/bgm.ogg"',
    '    stop music',
    '    scene bg hall at truecenter with fade',
    '    show alice at custom_transform with dissolve',
    '    show alice as hero behind bob',
  ].join('\n');

  const graph = parseScriptToSceneGraph(source);
  const blocks = graph.scenes[0].blocks;
  assert.deepEqual(blocks.map((b) => b.type), [
    'scene',
    'show',
    'music',
    'stop_music',
    'raw',
    'raw',
    'raw',
  ]);
  assert.equal(blocks[0].transition, '');
  assert.equal(blocks[1].position, '');
  assert.equal(blocks[2].fadein, '');
  assert.equal(blocks[3].fadeout, '');
  assert.equal(blocks[4].code, 'scene bg hall at truecenter with fade');
  assert.equal(blocks[5].code, 'show alice at custom_transform with dissolve');
  assert.equal(blocks[6].code, 'show alice as hero behind bob');

  const serialized = serializeSceneGraphToScript(graph);
  assert.equal(serialized.trim(), source);
});

test('layoutStudioBlueprint aligns exec pins to BLUEPRINT_METRICS and classifies node roles', () => {
  const nodes = [
    { id: 'start', file: 'script.rpy', line: 1, end_line: 10, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 1, choice_count: 2, has_return: false, is_entry: true, is_orphan: false },
    { id: 'mid', file: 'script.rpy', line: 11, end_line: 20, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 1, choice_count: 0, has_return: false, is_entry: false, is_orphan: false },
    { id: 'end_a', file: 'script.rpy', line: 21, end_line: 30, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 1, choice_count: 0, has_return: true, is_entry: false, is_orphan: false },
    { id: 'lone', file: 'script.rpy', line: 31, end_line: 40, background_tag: '', background_image: '', preview_speaker: '', preview_text: '', dialogue_count: 0, choice_count: 0, has_return: false, is_entry: false, is_orphan: true },
  ];
  const edges = [
    { from: 'start', to: 'mid', kind: 'choice', label: '去客厅' },
    { from: 'start', to: 'end_a', kind: 'choice', label: '去结局' },
    { from: 'mid', to: 'end_a', kind: 'jump', label: '' },
  ];

  const layout = layoutStudioBlueprint(nodes, edges);
  const byId = Object.fromEntries(layout.nodes.map((n) => [n.id, n]));
  assert.equal(byId.start.role, 'entry');
  assert.equal(byId.mid.role, 'scene');
  assert.equal(byId.end_a.role, 'ending');
  assert.equal(byId.lone.role, 'orphan');
  assert.equal(byId.start.pinRows.length, 2);
  assert.equal(byId.start.newPinYOffset - byId.start.pinRows[1].yOffset, BLUEPRINT_METRICS.PIN_ROW_H);
  assert.equal(layout.edges[0].y1, byId.start.y + byId.start.pinRows[0].yOffset);
  assert.equal(layout.edges[0].y2, byId.mid.inputPinY);
  assert.equal(layout.edges[1].y1, byId.start.y + byId.start.pinRows[1].yOffset);
});

test('connectNodeBlocks and disconnectEdgeFromBlocks mutate jump, call, and menu choices safely', () => {
  const initial = [
    createDefaultBlock('dialogue', { speaker: 'a', text: '选择去哪里' }),
    createDefaultBlock('return'),
  ];

  const withChoice1 = connectNodeBlocks(initial, 'lib', 'choice', '图书馆');
  assert.deepEqual(withChoice1.map((b) => b.type), ['dialogue', 'menu', 'return']);
  assert.equal(withChoice1[1].choices.length, 1);

  const withChoice2 = connectNodeBlocks(withChoice1, 'park', 'choice', '公园');
  assert.equal(withChoice2[1].choices.length, 2);

  const withJump = connectNodeBlocks(withChoice2, 'extra', 'jump');
  assert.deepEqual(withJump.map((b) => b.type), ['dialogue', 'menu', 'jump', 'return']);

  const afterDropJump = disconnectEdgeFromBlocks(withJump, { from: 'start', to: 'extra', kind: 'jump', label: '' });
  assert.equal(afterDropJump.removed, true);
  assert.deepEqual(afterDropJump.blocks.map((b) => b.type), ['dialogue', 'menu', 'return']);

  const afterDropChoice1 = disconnectEdgeFromBlocks(afterDropJump.blocks, { from: 'start', to: 'lib', kind: 'choice', label: '图书馆' });
  assert.equal(afterDropChoice1.removed, true);
  assert.equal(afterDropChoice1.blocks[1].choices.length, 1);

  const afterDropChoice2 = disconnectEdgeFromBlocks(afterDropChoice1.blocks, { from: 'start', to: 'park', kind: 'choice', label: '公园' });
  assert.equal(afterDropChoice2.removed, true);
  assert.deepEqual(afterDropChoice2.blocks.map((b) => b.type), ['dialogue', 'return']);

  const withCall = [createDefaultBlock('call', { target: 'sub' })];
  const afterDropCall = disconnectEdgeFromBlocks(withCall, { from: 'start', to: 'sub', kind: 'call', label: '' });
  assert.equal(afterDropCall.removed, true);
  assert.equal(afterDropCall.blocks.length, 0);
});
