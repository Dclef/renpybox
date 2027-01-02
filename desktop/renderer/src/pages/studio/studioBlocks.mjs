/**
 * Ren'Py 可视化创作引擎（纯函数层）：
 * 1. 无损双向转换：Ren'Py 8 `.rpy` 文本 <-> 剧情段落与可视化积木卡片（sceneGraph）
 * 2. 蓝图画布布局：基于 BFS 的章节分层自动排版与贝塞尔分支连线
 * 3. 积木级实时舞台步进状态：支持按任意积木卡片预览画面、立绘位置与分支选项
 */

import { computeStagePreviewState, resolveImageAsset, stripRenpyTextTags } from './studioView.mjs';

let nextBlockSeq = 1;

export function makeBlockId(prefix = 'blk') {
  const id = `${prefix}_${nextBlockSeq}`;
  nextBlockSeq += 1;
  return id;
}

const RE_LABEL_DEF = /^([ \t]*)label[ \t]+([A-Za-z_][A-Za-z0-9_.]*)(\([^)]*\))?[ \t]*:[ \t]*$/;
const RE_SCENE = /^[ \t]*scene[ \t]+(.+?)(?:[ \t]+with[ \t]+([A-Za-z0-9_().]+))?[ \t]*:?[ \t]*$/;
const RE_SHOW = /^[ \t]*show[ \t]+(.+?)(?:[ \t]+with[ \t]+([A-Za-z0-9_().]+))?[ \t]*:?[ \t]*$/;
const RE_HIDE = /^[ \t]*hide[ \t]+([A-Za-z0-9_-]+)[ \t]*$/;
const RE_PLAY_MUSIC = /^[ \t]*play[ \t]+music[ \t]+["']([^"']+)["'](?:[ \t]+fadein[ \t]+([0-9.]+))?[ \t]*$/;
const RE_STOP_MUSIC = /^[ \t]*stop[ \t]+music(?:[ \t]+fadeout[ \t]+([0-9.]+))?[ \t]*$/;
const RE_JUMP = /^[ \t]*jump[ \t]+([A-Za-z_][A-Za-z0-9_.]*)[ \t]*$/;
const RE_CALL = /^[ \t]*call[ \t]+([A-Za-z_][A-Za-z0-9_.]*)[ \t]*$/;
const RE_PAUSE = /^[ \t]*pause(?:[ \t]+([0-9.]+))?[ \t]*$/;
const RE_RETURN = /^[ \t]*return(?:[ \t]+(.+))?[ \t]*$/;
const RE_MENU = /^([ \t]*)menu(?:\s+[A-Za-z0-9_]+)?[ \t]*:[ \t]*$/;
const RE_CHOICE = /^([ \t]*)["']((?:\\.|[^"'\\])*)["'][ \t]*:[ \t]*$/;
const RE_SPEAKER_SAY = /^[ \t]*([A-Za-z_][A-Za-z0-9_]*)[ \t]+"((?:\\.|[^"\\])*)"[ \t]*$/;
const RE_NARRATOR_SAY = /^[ \t]*"((?:\\.|[^"\\])*)"[ \t]*$/;

const NON_SAY_KEYWORDS = new Set([
  'label', 'jump', 'call', 'return', 'menu', 'scene', 'show', 'hide',
  'play', 'stop', 'queue', 'pause', 'with', 'if', 'elif', 'else', 'pass',
  'define', 'default', 'init', 'python', 'screen', 'image', 'transform',
  'style', 'window', 'voice', 'nvl', 'translate', 'old', 'new', 'while',
  'for', 'try', 'except', 'finally', 'import', 'from', 'class', 'def',
]);

function unescapeRenpyString(str) {
  return String(str || '').replace(/\\([\\"n])/g, (_, ch) => (ch === 'n' ? '\n' : ch));
}

function escapeRenpyString(str) {
  return String(str ?? '').replace(/\\/g, '\\\\').replace(/"/g, '\\"').replace(/\r?\n/g, '\\n');
}

function lineIndent(line) {
  let count = 0;
  for (let i = 0; i < line.length; i += 1) {
    const ch = line.charCodeAt(i);
    if (ch === 32) count += 1;
    else if (ch === 9) count += 4;
    else break;
  }
  return count;
}

function stripOneIndent(line, baseIndent) {
  let removed = 0;
  let i = 0;
  while (i < line.length && removed < baseIndent) {
    const ch = line.charCodeAt(i);
    if (ch === 32) {
      removed += 1;
      i += 1;
    } else if (ch === 9) {
      removed += 4;
      i += 1;
    } else {
      break;
    }
  }
  return line.slice(i);
}

const RE_UNSUPPORTED_SCENE_CLAUSE = /\s+(?:at|as|behind|onlayer|zorder)\b/i;
const RE_UNSUPPORTED_SHOW_CLAUSE = /\s+(?:as|behind|onlayer|zorder)\b/i;
const RE_SHOW_AT_CLAUSE = /\s+at\s+([A-Za-z0-9_().]+)(?:\s+.*)?$/i;

function parsePositionToken(clause) {
  const m = /\bat\s+([A-Za-z0-9_]+)/i.exec(clause);
  if (!m) return '';
  const pos = m[1].toLowerCase();
  if (pos === 'left' || pos === 'center' || pos === 'right') return pos;
  return m[1];
}

function parseTagToken(clause) {
  return String(clause || '')
    .split(/\s+(?:at|as|behind|onlayer|zorder|with)\b/i)[0]
    .replace(/:$/, '')
    .trim();
}

function parseMenuChoices(lines, startIdx, menuIndent, blockKey) {
  const choices = [];
  let i = startIdx;
  let choiceIndent = -1;

  while (i < lines.length) {
    const rawLine = lines[i];
    const trimmed = rawLine.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }
    const ind = lineIndent(rawLine);
    if (ind <= menuIndent) break;

    const cm = RE_CHOICE.exec(rawLine);
    if (cm && (choiceIndent === -1 || ind === choiceIndent)) {
      if (choiceIndent === -1) choiceIndent = ind;
      const choiceText = unescapeRenpyString(cm[2]);
      const bodyLines = [];
      let j = i + 1;
      while (j < lines.length) {
        const bLine = lines[j];
        const bTrim = bLine.trim();
        if (!bTrim) {
          bodyLines.push('');
          j += 1;
          continue;
        }
        const bInd = lineIndent(bLine);
        if (bInd <= choiceIndent) break;
        bodyLines.push(stripOneIndent(bLine, choiceIndent + 4));
        j += 1;
      }
      while (bodyLines.length > 0 && bodyLines[bodyLines.length - 1] === '') {
        bodyLines.pop();
      }
      const nonEmpty = bodyLines.filter((l) => l.trim() && !l.trim().startsWith('#'));
      let action = 'raw';
      let target = '';
      let replyText = '';
      if (nonEmpty.length === 1) {
        const only = nonEmpty[0].trim();
        const jm = RE_JUMP.exec(only);
        const clm = RE_CALL.exec(only);
        const rm = RE_RETURN.exec(only);
        const nm = RE_NARRATOR_SAY.exec(only);
        if (jm) {
          action = 'jump';
          target = jm[1];
        } else if (clm) {
          action = 'call';
          target = clm[1];
        } else if (rm && !rm[1]) {
          action = 'return';
        } else if (nm) {
          action = 'say';
          replyText = unescapeRenpyString(nm[1]);
        }
      }
      choices.push({
        id: `${blockKey}:c${choices.length}`,
        text: choiceText,
        action,
        target,
        replyText,
        rawLines: action === 'raw' ? bodyLines : [],
      });
      i = j;
      continue;
    }

    // menu 内部存在带条件选项或复杂结构时交回 raw
    return null;
  }

  return { choices, nextIdx: i };
}

function parseSingleBodyLines(bodyLines, baseIndent = 4, sceneId = 'scene') {
  const blocks = [];
  const nextStableId = (type) => `${sceneId}::b${blocks.length}:${type}`;
  let i = 0;

  while (i < bodyLines.length) {
    const rawLine = bodyLines[i];
    const trimmed = rawLine.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }

    const ind = lineIndent(rawLine);
    // 顶层 label 内只把标准缩进的单行语句解析成积木；带嵌套控制流（if/while/python/screen）整体保留到 raw 积木
    if (ind > baseIndent) {
      const rawChunk = [];
      while (i < bodyLines.length && (bodyLines[i].trim() === '' || lineIndent(bodyLines[i]) > baseIndent)) {
        rawChunk.push(stripOneIndent(bodyLines[i], baseIndent));
        i += 1;
      }
      while (rawChunk.length > 0 && rawChunk[rawChunk.length - 1] === '') rawChunk.pop();
      if (rawChunk.length > 0) {
        blocks.push({ id: nextStableId('raw'), type: 'raw', code: rawChunk.join('\n') });
      }
      continue;
    }

    const relLine = stripOneIndent(rawLine, baseIndent);
    const relTrim = relLine.trim();

    if (relTrim.startsWith('#')) {
      blocks.push({ id: nextStableId('raw'), type: 'raw', code: relLine });
      i += 1;
      continue;
    }

    const menuMatch = RE_MENU.exec(rawLine);
    if (menuMatch) {
      const menuKey = nextStableId('menu');
      const parsedMenu = parseMenuChoices(bodyLines, i + 1, ind, menuKey);
      if (parsedMenu && parsedMenu.choices.length > 0) {
        blocks.push({
          id: menuKey,
          type: 'menu',
          choices: parsedMenu.choices,
        });
        i = parsedMenu.nextIdx;
        continue;
      }
      // 无法无损结构化的 menu: 整块保留到 raw
      const rawChunk = [relLine];
      let j = i + 1;
      while (j < bodyLines.length) {
        const b = bodyLines[j];
        if (b.trim() && lineIndent(b) <= ind) break;
        rawChunk.push(b.trim() ? stripOneIndent(b, baseIndent) : '');
        j += 1;
      }
      while (rawChunk.length > 0 && rawChunk[rawChunk.length - 1] === '') rawChunk.pop();
      blocks.push({ id: nextStableId('raw'), type: 'raw', code: rawChunk.join('\n') });
      i = j;
      continue;
    }

    const sceneMatch = RE_SCENE.exec(relLine);
    if (sceneMatch && !relTrim.endsWith(':') && !RE_UNSUPPORTED_SCENE_CLAUSE.test(sceneMatch[1])) {
      blocks.push({
        id: nextStableId('scene'),
        type: 'scene',
        tag: parseTagToken(sceneMatch[1]),
        transition: sceneMatch[2] || '',
      });
      i += 1;
      continue;
    }

    const showMatch = RE_SHOW.exec(relLine);
    if (showMatch && !relTrim.endsWith(':') && !RE_UNSUPPORTED_SHOW_CLAUSE.test(showMatch[1])) {
      const atMatch = RE_SHOW_AT_CLAUSE.exec(showMatch[1]);
      const rawPos = atMatch ? atMatch[1].toLowerCase() : '';
      const hasComplexAt = Boolean(atMatch) && rawPos !== 'left' && rawPos !== 'center' && rawPos !== 'right';
      const hasTrailingAfterAt = Boolean(atMatch) && /\s+at\s+[A-Za-z0-9_]+\s+\S/i.test(showMatch[1]);
      if (!hasComplexAt && !hasTrailingAfterAt) {
        blocks.push({
          id: nextStableId('show'),
          type: 'show',
          tag: parseTagToken(showMatch[1]),
          position: parsePositionToken(showMatch[1]) || '',
          transition: showMatch[2] || '',
        });
        i += 1;
        continue;
      }
    }

    const hideMatch = RE_HIDE.exec(relLine);
    if (hideMatch) {
      blocks.push({
        id: nextStableId('hide'),
        type: 'hide',
        tag: hideMatch[1],
      });
      i += 1;
      continue;
    }

    const playMatch = RE_PLAY_MUSIC.exec(relLine);
    if (playMatch) {
      blocks.push({
        id: nextStableId('music'),
        type: 'music',
        path: playMatch[1],
        fadein: playMatch[2] || '',
      });
      i += 1;
      continue;
    }

    const stopMatch = RE_STOP_MUSIC.exec(relLine);
    if (stopMatch) {
      blocks.push({
        id: nextStableId('stop_music'),
        type: 'stop_music',
        fadeout: stopMatch[1] || '',
      });
      i += 1;
      continue;
    }

    const jumpMatch = RE_JUMP.exec(relLine);
    if (jumpMatch) {
      blocks.push({ id: nextStableId('jump'), type: 'jump', target: jumpMatch[1] });
      i += 1;
      continue;
    }

    const callMatch = RE_CALL.exec(relLine);
    if (callMatch) {
      blocks.push({ id: nextStableId('call'), type: 'call', target: callMatch[1] });
      i += 1;
      continue;
    }

    const pauseMatch = RE_PAUSE.exec(relLine);
    if (pauseMatch) {
      blocks.push({ id: nextStableId('pause'), type: 'pause', duration: pauseMatch[1] || '' });
      i += 1;
      continue;
    }

    const returnMatch = RE_RETURN.exec(relLine);
    if (returnMatch && !returnMatch[1]) {
      blocks.push({ id: nextStableId('return'), type: 'return' });
      i += 1;
      continue;
    }

    const speakerMatch = RE_SPEAKER_SAY.exec(relLine);
    if (speakerMatch && !NON_SAY_KEYWORDS.has(speakerMatch[1].toLowerCase())) {
      blocks.push({
        id: nextStableId('dialogue'),
        type: 'dialogue',
        speaker: speakerMatch[1],
        text: unescapeRenpyString(speakerMatch[2]),
      });
      i += 1;
      continue;
    }

    const narratorMatch = RE_NARRATOR_SAY.exec(relLine);
    if (narratorMatch) {
      blocks.push({
        id: nextStableId('dialogue'),
        type: 'dialogue',
        speaker: '',
        text: unescapeRenpyString(narratorMatch[1]),
      });
      i += 1;
      continue;
    }

    // 复杂语句（如 if / while / python: / $ var = 1 / screen）及其子块原样保留到 raw 积木
    const rawChunk = [relLine];
    let j = i + 1;
    if (relTrim.endsWith(':')) {
      while (j < bodyLines.length) {
        const b = bodyLines[j];
        if (b.trim() && lineIndent(b) <= ind) break;
        rawChunk.push(b.trim() ? stripOneIndent(b, baseIndent) : '');
        j += 1;
      }
      while (rawChunk.length > 0 && rawChunk[rawChunk.length - 1] === '') rawChunk.pop();
    }
    blocks.push({ id: nextStableId('raw'), type: 'raw', code: rawChunk.join('\n') });
    i = j;
  }

  return blocks;
}

/**
 * 将 `.rpy` 脚本无损解析为 `{ preamble, scenes }` 剧情图模型。
 * preamble 保留所有顶层注释 / define / default / init 代码；每个顶层 label 解析为一个 scene。
 */
export function parseScriptToSceneGraph(content) {
  const source = typeof content === 'string' ? content : '';
  const lines = source.split(/\r?\n/);
  const preambleLines = [];
  const scenes = [];

  let i = 0;
  let seenFirstLabel = false;

  while (i < lines.length) {
    const line = lines[i];
    const m = RE_LABEL_DEF.exec(line);
    if (m && lineIndent(line) === 0) {
      seenFirstLabel = true;
      const labelId = m[2];
      const params = m[3] || '';
      const startLine = i + 1;
      const bodyLines = [];
      let j = i + 1;
      while (j < lines.length) {
        const nextLine = lines[j];
        const nextLabel = RE_LABEL_DEF.exec(nextLine);
        if (nextLabel && lineIndent(nextLine) === 0) break;
        // 遇到顶格的非空非注释语句（如 init python:）停止当前 label 收集，作为 trailing raw 保留
        if (nextLine.trim() && !nextLine.trim().startsWith('#') && lineIndent(nextLine) === 0) {
          break;
        }
        bodyLines.push(nextLine);
        j += 1;
      }
      while (bodyLines.length > 0 && bodyLines[bodyLines.length - 1].trim() === '') {
        bodyLines.pop();
      }
      // 探测该 label 主体首行有效缩进，兼容 2/4/8 空格
      let bodyIndent = 4;
      for (const b of bodyLines) {
        if (b.trim() && !b.trim().startsWith('#')) {
          bodyIndent = Math.max(1, lineIndent(b));
          break;
        }
      }
      scenes.push({
        id: labelId,
        params,
        line: startLine,
        blocks: parseSingleBodyLines(bodyLines, bodyIndent, labelId),
        trailingLines: [],
      });
      i = j;
      continue;
    }

    if (!seenFirstLabel) {
      preambleLines.push(line);
    } else if (scenes.length > 0) {
      scenes[scenes.length - 1].trailingLines.push(line);
    } else {
      preambleLines.push(line);
    }
    i += 1;
  }

  while (preambleLines.length > 0 && preambleLines[preambleLines.length - 1].trim() === '') {
    preambleLines.pop();
  }

  return {
    preamble: preambleLines.join('\n'),
    scenes,
  };
}

/**
 * 将单个可视化积木序列化为标准 4 空格缩进的 Ren'Py 8 语句。
 */
export function serializeBlock(block) {
  if (!block || typeof block !== 'object') return [];
  switch (block.type) {
    case 'scene': {
      const tag = String(block.tag || 'black').trim() || 'black';
      const trans = String(block.transition || '').trim();
      return [`scene ${tag}${trans ? ` with ${trans}` : ''}`];
    }
    case 'show': {
      const tag = String(block.tag || 'character').trim() || 'character';
      const pos = String(block.position || '').trim();
      const trans = String(block.transition || '').trim();
      return [`show ${tag}${pos ? ` at ${pos}` : ''}${trans ? ` with ${trans}` : ''}`];
    }
    case 'hide': {
      const tag = String(block.tag || '').trim();
      return tag ? [`hide ${tag}`] : [];
    }
    case 'music': {
      const path = String(block.path || '').trim();
      if (!path) return [];
      const fadein = String(block.fadein || '').trim();
      return [`play music ${JSON.stringify(path)}${fadein ? ` fadein ${fadein}` : ''}`];
    }
    case 'stop_music': {
      const fadeout = String(block.fadeout || '').trim();
      return [`stop music${fadeout ? ` fadeout ${fadeout}` : ''}`];
    }
    case 'dialogue': {
      const speaker = String(block.speaker || '').trim();
      const text = escapeRenpyString(block.text ?? '');
      return [speaker ? `${speaker} "${text}"` : `"${text}"`];
    }
    case 'menu': {
      const choices = Array.isArray(block.choices) ? block.choices : [];
      if (choices.length === 0) return [];
      const out = ['menu:'];
      for (const ch of choices) {
        const label = escapeRenpyString(ch.text ?? '');
        out.push(`    "${label}":`);
        if (ch.action === 'jump' && String(ch.target || '').trim()) {
          out.push(`        jump ${String(ch.target).trim()}`);
        } else if (ch.action === 'call' && String(ch.target || '').trim()) {
          out.push(`        call ${String(ch.target).trim()}`);
        } else if (ch.action === 'return') {
          out.push('        return');
        } else if (ch.action === 'say') {
          out.push(`        "${escapeRenpyString(ch.replyText ?? '')}"`);
        } else if (Array.isArray(ch.rawLines) && ch.rawLines.length > 0) {
          for (const rl of ch.rawLines) {
            out.push(rl ? `        ${rl}` : '');
          }
        } else {
          out.push('        pass');
        }
      }
      return out;
    }
    case 'jump': {
      const target = String(block.target || '').trim();
      return target ? [`jump ${target}`] : [];
    }
    case 'call': {
      const target = String(block.target || '').trim();
      return target ? [`call ${target}`] : [];
    }
    case 'pause': {
      const dur = String(block.duration || '').trim();
      return [`pause${dur ? ` ${dur}` : ''}`];
    }
    case 'return':
      return ['return'];
    case 'raw': {
      const code = String(block.code ?? '');
      return code ? code.split(/\r?\n/) : [];
    }
    default:
      return [];
  }
}

/**
 * 将剧情图序列化为干净规范的 Ren'Py 8 `.rpy` 文本。
 */
export function serializeSceneGraphToScript(graph) {
  const parts = [];
  const preamble = String(graph?.preamble || '').trimEnd();
  if (preamble) {
    parts.push(preamble);
  }
  const scenes = Array.isArray(graph?.scenes) ? graph.scenes : [];
  for (const scene of scenes) {
    const lines = [`label ${scene.id}${scene.params || ''}:`];
    const bodyLines = [];
    const blocks = Array.isArray(scene.blocks) ? scene.blocks : [];
    for (const block of blocks) {
      const serialized = serializeBlock(block);
      if (serialized.length === 0) continue;
      if (block.type === 'menu' && bodyLines.length > 0 && bodyLines[bodyLines.length - 1] !== '') {
        bodyLines.push('');
      }
      for (const sLine of serialized) {
        bodyLines.push(sLine ? `    ${sLine}` : '');
      }
    }
    if (bodyLines.length === 0) {
      lines.push('    pass');
    } else {
      lines.push(...bodyLines);
    }
    if (Array.isArray(scene.trailingLines) && scene.trailingLines.some((l) => l.trim())) {
      const trailing = [...scene.trailingLines];
      while (trailing.length > 0 && trailing[trailing.length - 1].trim() === '') trailing.pop();
      lines.push('', ...trailing);
    }
    parts.push(lines.join('\n'));
  }
  return parts.length > 0 ? `${parts.join('\n\n')}\n` : '';
}

/**
 * 创建指定类型的默认可视化积木卡片。
 */
export function createDefaultBlock(type, defaults = {}) {
  switch (type) {
    case 'dialogue':
      return {
        id: makeBlockId('dlg'),
        type: 'dialogue',
        speaker: defaults.speaker ?? '',
        text: defaults.text ?? '在这里输入角色对白。',
      };
    case 'scene':
      return {
        id: makeBlockId('scene'),
        type: 'scene',
        tag: defaults.tag || 'black',
        transition: defaults.transition ?? 'fade',
      };
    case 'show':
      return {
        id: makeBlockId('show'),
        type: 'show',
        tag: defaults.tag || 'character',
        position: defaults.position || 'center',
        transition: defaults.transition ?? 'dissolve',
      };
    case 'hide':
      return { id: makeBlockId('hide'), type: 'hide', tag: defaults.tag || 'character' };
    case 'music':
      return {
        id: makeBlockId('music'),
        type: 'music',
        path: defaults.path || 'audio/bgm.ogg',
        fadein: '1.0',
      };
    case 'stop_music':
      return { id: makeBlockId('stop'), type: 'stop_music', fadeout: '1.0' };
    case 'menu':
      return {
        id: makeBlockId('menu'),
        type: 'menu',
        choices: [
          { id: makeBlockId('ch'), text: '选项一', action: 'say', target: '', replyText: '你选择了第一个选项。', rawLines: [] },
          { id: makeBlockId('ch'), text: '选项二', action: 'return', target: '', replyText: '', rawLines: [] },
        ],
      };
    case 'jump':
      return { id: makeBlockId('jump'), type: 'jump', target: defaults.target || 'start' };
    case 'call':
      return { id: makeBlockId('call'), type: 'call', target: defaults.target || 'start' };
    case 'pause':
      return { id: makeBlockId('pause'), type: 'pause', duration: '1.0' };
    case 'return':
      return { id: makeBlockId('ret'), type: 'return' };
    default:
      return { id: makeBlockId('raw'), type: 'raw', code: defaults.code || '# 自定义 Ren\'Py 语句' };
  }
}

/**
 * 将积木列表模拟为指定积木索引处的 16:9 实时舞台预览状态（复用 computeStagePreviewState）。
 */
export function computeStageFromBlocks(blocks, activeIndex, characters = [], assets = null, sceneId = '') {
  const safeBlocks = Array.isArray(blocks) ? blocks : [];
  const header = `label ${sceneId || 'preview'}:`;
  const lines = [header];
  const limit = Math.max(-1, Math.min(safeBlocks.length - 1, Number(activeIndex)));
  let targetLine = 1;

  for (let i = 0; i < safeBlocks.length; i += 1) {
    const serialized = serializeBlock(safeBlocks[i]);
    if (serialized.length === 0) continue;
    for (const sLine of serialized) {
      lines.push(sLine ? `    ${sLine}` : '');
    }
    if (i <= limit) {
      targetLine = lines.length;
    }
  }
  if (limit >= 0 && safeBlocks[limit]?.type === 'menu') {
    // 指向 `menu:` 行以便 computeStagePreviewState 弹出全部选项按钮
    let lineCursor = 2;
    for (let i = 0; i < safeBlocks.length; i += 1) {
      const serialized = serializeBlock(safeBlocks[i]);
      if (i === limit) {
        targetLine = lineCursor;
        break;
      }
      lineCursor += serialized.length;
    }
  }

  return computeStagePreviewState(lines.join('\n'), targetLine, characters, assets);
}

export const BLUEPRINT_METRICS = Object.freeze({
  NODE_W: 272,
  HEADER_H: 30,
  BANNER_H: 68,
  PIN_PAD_Y: 8,
  PIN_ROW_H: 26,
  FOOTER_H: 34,
  GAP_X: 112,
  GAP_Y: 44,
  PAD: 56,
});

function resolveNodeRole(node, outCount) {
  if (node?.is_entry || node?.id === 'start') return 'entry';
  if (node?.is_orphan) return 'orphan';
  if (Number(node?.choice_count) > 0) return 'branch';
  if (node?.has_return && outCount === 0) return 'ending';
  return 'scene';
}

function cubicBezierPoint(t, p0, p1, p2, p3) {
  const mt = 1 - t;
  return mt * mt * mt * p0 + 3 * mt * mt * t * p1 + 3 * mt * t * t * p2 + t * t * t * p3;
}

/**
 * 计算虚幻 5 风格蓝图画布的 BFS 分层自动排版、引脚坐标与贝塞尔连线路径。
 * 所有引脚 Y 坐标与 DOM 渲染行严格共享 BLUEPRINT_METRICS，确保连线严丝合缝。
 */
export function layoutStudioBlueprint(nodes, edges, savedPositions = null) {
  const {
    NODE_W, HEADER_H, BANNER_H, PIN_PAD_Y, PIN_ROW_H, FOOTER_H, GAP_X, GAP_Y, PAD,
  } = BLUEPRINT_METRICS;

  const safeNodes = Array.isArray(nodes) ? nodes : [];
  const safeEdges = Array.isArray(edges) ? edges : [];
  const nodeMap = new Map(safeNodes.map((n) => [n.id, n]));
  const outgoingEdgesMap = new Map();
  for (const e of safeEdges) {
    if (!nodeMap.has(e.from) || !nodeMap.has(e.to)) continue;
    if (!outgoingEdgesMap.has(e.from)) outgoingEdgesMap.set(e.from, []);
    outgoingEdgesMap.get(e.from).push(e);
  }

  const levels = new Map();
  const entryIds = safeNodes.filter((n) => n.is_entry || n.id === 'start').map((n) => n.id);
  const queue = entryIds.length > 0 ? [...entryIds] : (safeNodes[0] ? [safeNodes[0].id] : []);
  for (const id of queue) levels.set(id, 0);

  let head = 0;
  while (head < queue.length) {
    const curr = queue[head];
    head += 1;
    const currLevel = levels.get(curr) ?? 0;
    const outList = outgoingEdgesMap.get(curr) || [];
    for (const edge of outList) {
      if (!levels.has(edge.to)) {
        levels.set(edge.to, currLevel + 1);
        queue.push(edge.to);
      }
    }
  }

  let maxConnectedLevel = -1;
  for (const lv of levels.values()) {
    if (lv > maxConnectedLevel) maxConnectedLevel = lv;
  }
  const orphanIds = [];
  for (const n of safeNodes) {
    if (!levels.has(n.id)) orphanIds.push(n.id);
  }

  const columns = new Map();
  for (const [id, lv] of levels.entries()) {
    if (!columns.has(lv)) columns.set(lv, []);
    columns.get(lv).push(id);
  }

  // 先计算每个节点的动态高度（随输出引脚数量自适应）
  const heightMap = new Map();
  const pinRowsMap = new Map();
  for (const n of safeNodes) {
    const outList = outgoingEdgesMap.get(n.id) || [];
    const pinRows = outList.map((edge, idx) => ({
      key: `${edge.from}->${edge.to}:${idx}:${edge.label || ''}`,
      index: idx,
      to: edge.to,
      kind: edge.kind,
      label: edge.label || '',
      yOffset: HEADER_H + BANNER_H + PIN_PAD_Y + idx * PIN_ROW_H + PIN_ROW_H / 2,
    }));
    const newPinYOffset = HEADER_H + BANNER_H + PIN_PAD_Y + outList.length * PIN_ROW_H + PIN_ROW_H / 2;
    const nodeH = HEADER_H + BANNER_H + PIN_PAD_Y + (outList.length + 1) * PIN_ROW_H + PIN_PAD_Y + FOOTER_H;
    heightMap.set(n.id, nodeH);
    pinRowsMap.set(n.id, { pinRows, newPinYOffset });
  }

  // 按列累积 Y 坐标，避免高分支节点与下方节点重叠
  const columnPosMap = new Map();
  for (const [lv, ids] of columns.entries()) {
    let cursorY = PAD;
    for (const id of ids) {
      columnPosMap.set(id, { x: PAD + lv * (NODE_W + GAP_X), y: cursorY });
      cursorY += (heightMap.get(id) || 174) + GAP_Y;
    }
  }
  const orphanBaseCol = Math.max(0, maxConnectedLevel + 1);
  const orphanColY = [PAD, PAD];
  for (let oIdx = 0; oIdx < orphanIds.length; oIdx += 1) {
    const id = orphanIds[oIdx];
    const subCol = oIdx % 2;
    const x = PAD + (orphanBaseCol + subCol) * (NODE_W + GAP_X);
    const y = orphanColY[subCol];
    columnPosMap.set(id, { x, y });
    orphanColY[subCol] += (heightMap.get(id) || 174) + GAP_Y;
  }

  const positionedNodes = [];
  const posMap = new Map();
  for (const n of safeNodes) {
    const manual = savedPositions && savedPositions[n.id];
    const fallback = columnPosMap.get(n.id) || { x: PAD, y: PAD };
    const x = manual && Number.isFinite(manual.x) ? manual.x : fallback.x;
    const y = manual && Number.isFinite(manual.y) ? manual.y : fallback.y;
    const height = heightMap.get(n.id) || 174;
    const outList = outgoingEdgesMap.get(n.id) || [];
    const { pinRows, newPinYOffset } = pinRowsMap.get(n.id);
    const inputPinYOffset = HEADER_H + BANNER_H + PIN_PAD_Y + PIN_ROW_H / 2;
    const item = {
      ...n,
      x,
      y,
      width: NODE_W,
      height,
      role: resolveNodeRole(n, outList.length),
      inputPinX: x,
      inputPinY: y + inputPinYOffset,
      inputPinYOffset,
      newPinX: x + NODE_W,
      newPinY: y + newPinYOffset,
      newPinYOffset,
      pinRows,
    };
    positionedNodes.push(item);
    posMap.set(n.id, item);
  }

  const laidEdges = [];
  const outCursor = new Map();
  for (const e of safeEdges) {
    const src = posMap.get(e.from);
    const dst = posMap.get(e.to);
    if (!src || !dst) continue;
    const pinIdx = outCursor.get(e.from) || 0;
    outCursor.set(e.from, pinIdx + 1);
    const pinRow = src.pinRows[pinIdx];

    const x1 = src.x + src.width;
    const y1 = src.y + (pinRow ? pinRow.yOffset : src.newPinYOffset);
    const x2 = dst.x;
    const y2 = dst.inputPinY;

    let d;
    let lx;
    let ly;
    if (x2 >= x1 - 12) {
      const dx = Math.max(52, (x2 - x1) * 0.48);
      d = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
      lx = cubicBezierPoint(0.5, x1, x1 + dx, x2 - dx, x2);
      ly = cubicBezierPoint(0.5, y1, y1, y2, y2);
    } else {
      // 回环/向左连线：像虚幻 5 一样从右侧优雅绕出，经下方回到目标左侧输入引脚
      const loopOut = Math.max(54, Math.min(96, Math.abs(x1 - x2) * 0.14 + 48));
      const loopY = Math.max(src.y + src.height, dst.y + dst.height) + 34 + (pinIdx % 3) * 16;
      const midX = (x1 + x2) / 2;
      d = [
        `M ${x1} ${y1}`,
        `C ${x1 + loopOut} ${y1}, ${x1 + loopOut} ${loopY}, ${midX} ${loopY}`,
        `C ${x2 - loopOut} ${loopY}, ${x2 - loopOut} ${y2}, ${x2} ${y2}`,
      ].join(' ');
      lx = midX;
      ly = loopY;
    }
    laidEdges.push({
      ...e,
      pinIndex: pinIdx,
      x1,
      y1,
      x2,
      y2,
      d,
      lx,
      ly,
      key: `${e.from}->${e.to}:${pinIdx}:${e.label || ''}`,
    });
  }

  let maxX = 860;
  let maxY = 540;
  for (const n of positionedNodes) {
    maxX = Math.max(maxX, n.x + n.width + PAD);
    maxY = Math.max(maxY, n.y + n.height + PAD);
  }
  for (const e of laidEdges) {
    maxY = Math.max(maxY, e.ly + 48);
  }

  return { nodes: positionedNodes, edges: laidEdges, width: maxX, height: maxY };
}

/**
 * 在来源节点的积木列表中插入一条指向 targetId 的 jump 或 menu 选项（自动放在末尾 return 之前）。
 */
export function connectNodeBlocks(blocks, targetId, kind = 'choice', choiceText = '') {
  const nextBlocks = Array.isArray(blocks) ? [...blocks] : [];
  let insertAt = nextBlocks.length;
  while (insertAt > 0 && nextBlocks[insertAt - 1].type === 'return') {
    insertAt -= 1;
  }
  if (kind === 'jump') {
    nextBlocks.splice(insertAt, 0, createDefaultBlock('jump', { target: targetId }));
    return nextBlocks;
  }
  const newChoice = {
    id: makeBlockId('ch'),
    text: String(choiceText || '').trim() || targetId,
    action: 'jump',
    target: targetId,
    replyText: '',
    rawLines: [],
  };
  const lastMenuIdx = [...nextBlocks].reverse().findIndex((b) => b.type === 'menu');
  if (lastMenuIdx !== -1) {
    const realIdx = nextBlocks.length - 1 - lastMenuIdx;
    const existingMenu = nextBlocks[realIdx];
    if (existingMenu.type === 'menu') {
      nextBlocks[realIdx] = { ...existingMenu, choices: [...existingMenu.choices, newChoice] };
      return nextBlocks;
    }
  }
  nextBlocks.splice(insertAt, 0, { id: makeBlockId('menu'), type: 'menu', choices: [newChoice] });
  return nextBlocks;
}

/**
 * 从来源节点的积木列表中断开一条蓝图连线（匹配 jump/call 或 menu 选项）。
 * 返回 `{ blocks, removed }`，若 menu 选项被全部删光则一并移除空 menu 积木。
 */
export function disconnectEdgeFromBlocks(blocks, edge) {
  const safeBlocks = Array.isArray(blocks) ? blocks : [];
  let removed = false;
  const nextBlocks = [];

  for (const blk of safeBlocks) {
    if (!removed && blk.type === 'jump' && edge.kind === 'jump' && blk.target === edge.to) {
      removed = true;
      continue;
    }
    if (!removed && blk.type === 'call' && edge.kind === 'call' && blk.target === edge.to) {
      removed = true;
      continue;
    }
    if (!removed && blk.type === 'menu' && (edge.kind === 'choice' || edge.kind === 'call')) {
      const idx = blk.choices.findIndex(
        (c) => (c.action === 'jump' || c.action === 'call')
          && c.target === edge.to
          && (!edge.label || c.text === edge.label),
      );
      if (idx !== -1) {
        removed = true;
        const remaining = blk.choices.filter((_, i) => i !== idx);
        if (remaining.length > 0) {
          nextBlocks.push({ ...blk, choices: remaining });
        }
        continue;
      }
    }
    nextBlocks.push(blk);
  }

  return { blocks: nextBlocks, removed };
}

/**
 * 便捷工具：将任意节点名规范化为合法 Ren'Py label 标识符。
 */
export function sanitizeLabelId(rawName) {
  const cleaned = String(rawName || '')
    .trim()
    .replace(/[^A-Za-z0-9_]+/g, '_')
    .replace(/^_+|_+$/g, '');
  if (!cleaned) return 'new_scene';
  return /^\d/.test(cleaned) ? `scene_${cleaned}` : cleaned;
}

export function previewTextForNode(node) {
  return stripRenpyTextTags(node?.preview_text || '');
}

export { resolveImageAsset };
