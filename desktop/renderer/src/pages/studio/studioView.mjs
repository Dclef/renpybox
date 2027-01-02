/**
 * Ren'Py 创作工作台（Studio）纯计算层：
 * 负责实时解析 label 大纲、定位光标所在行/段落、构造可插入代码片段、
 * 缩进对齐插入以及将 Lint 输出路径归一化到 game/ 相对路径。
 */

const RE_LABEL = /^[ \t]*label[ \t]+([A-Za-z_.][A-Za-z0-9_.]*)\b(?:\([^)]*\))?[ \t]*:/;

/**
 * 从 .rpy 脚本文本提取所有 label 及其 1-based 行号。
 */
export function parseLabelsFromText(content) {
  const text = typeof content === 'string' ? content : '';
  const labels = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const match = RE_LABEL.exec(lines[i]);
    if (match) {
      labels.push({ id: match[1], line: i + 1 });
    }
  }
  return labels;
}

/**
 * 给定按行号升序的 labels 与当前 1-based 行号，返回光标所处的最近 label。
 */
export function findActiveLabelAtLine(labels, lineNumber) {
  if (!Array.isArray(labels) || labels.length === 0) return null;
  const target = Math.max(1, Number(lineNumber) || 1);
  let active = null;
  for (const item of labels) {
    if (!item || typeof item.line !== 'number') continue;
    if (item.line <= target) {
      active = item;
    } else {
      break;
    }
  }
  return active;
}

/**
 * 将 textarea 的字符偏移量换算成 1-based 行号。
 */
export function lineNumberAtOffset(text, offset) {
  const source = typeof text === 'string' ? text : '';
  const clamped = Math.max(0, Math.min(source.length, Number(offset) || 0));
  let line = 1;
  for (let i = 0; i < clamped; i += 1) {
    if (source.charCodeAt(i) === 10) line += 1;
  }
  return line;
}

/**
 * 计算 1-based 目标行在文本中的起止偏移量，供大纲点击与 Lint 跳转定位使用。
 */
export function lineOffsetForLineNumber(text, lineNumber) {
  const source = typeof text === 'string' ? text : '';
  const target = Math.max(1, Math.floor(Number(lineNumber) || 1));
  if (target === 1) {
    const nl = source.indexOf('\n');
    return { start: 0, end: nl === -1 ? source.length : nl };
  }
  let currentLine = 1;
  let pos = 0;
  while (pos < source.length && currentLine < target) {
    const nextNl = source.indexOf('\n', pos);
    if (nextNl === -1) {
      return { start: source.length, end: source.length };
    }
    pos = nextNl + 1;
    currentLine += 1;
  }
  const endNl = source.indexOf('\n', pos);
  return { start: pos, end: endNl === -1 ? source.length : endNl };
}

/**
 * 生成常用 Ren'Py 剧本代码片段。
 */
export function buildSnippet(kind, options = {}) {
  const opts = options && typeof options === 'object' ? options : {};
  switch (kind) {
    case 'dialogue': {
      const speaker = String(opts.speaker || '').trim();
      const lineText = String(opts.text || '在这里输入台词。').replace(/"/g, '\\"');
      return speaker ? `${speaker} "${lineText}"` : `"${lineText}"`;
    }
    case 'menu':
      return [
        'menu:',
        '    "选项一":',
        '        "你选择了第一个分支。"',
        '    "选项二":',
        '        "你选择了第二个分支。"',
      ].join('\n');
    case 'scene': {
      const tag = String(opts.tag || 'bg room').trim() || 'bg room';
      return `scene ${tag} with fade`;
    }
    case 'show': {
      const tag = String(opts.tag || 'character').trim() || 'character';
      return `show ${tag} at center`;
    }
    case 'label': {
      const rawName = String(opts.name || 'new_scene').trim();
      const clean = rawName.replace(/[^A-Za-z0-9_]+/g, '_').replace(/^_+|_+$/g, '') || 'new_scene';
      const safeName = /^\d/.test(clean) ? `scene_${clean}` : clean;
      return `label ${safeName}:\n    "新剧情段落。"\n    return`;
    }
    case 'music': {
      const path = String(opts.path || 'audio/bgm.ogg').trim() || 'audio/bgm.ogg';
      return `play music ${JSON.stringify(path)} fadein 1.0`;
    }
    case 'font': {
      const path = String(opts.path || 'fonts/font.ttf').trim() || 'fonts/font.ttf';
      return `define gui.text_font = ${JSON.stringify(path)}`;
    }
    default:
      return '';
  }
}

/**
 * 在 [start, end] 区间插入片段并自动匹配当前行缩进；
 * 对顶层语句（label / define）自动另起顶格行插入。
 */
export function insertAtRange(text, start, end, snippet) {
  const source = typeof text === 'string' ? text : '';
  const body = typeof snippet === 'string' ? snippet : '';
  const s = Math.max(0, Math.min(source.length, Number(start) || 0));
  const e = Math.max(s, Math.min(source.length, Number(end) || s));
  if (!body) {
    return { content: source, selectionStart: s, selectionEnd: e };
  }

  const isTopLevel = /^(label|define|default|init|screen|transform|style)\b/.test(body.trimStart());
  const before = source.slice(0, s);
  const after = source.slice(e);

  if (isTopLevel) {
    const prefix = before.length === 0
      ? ''
      : before.endsWith('\n\n')
        ? ''
        : before.endsWith('\n')
          ? '\n'
          : '\n\n';
    const suffix = after.length === 0 || after.startsWith('\n') ? '' : '\n';
    const inserted = `${prefix}${body}${suffix}`;
    const nextContent = `${before}${inserted}${after}`;
    const caret = before.length + prefix.length + body.length;
    return { content: nextContent, selectionStart: caret, selectionEnd: caret };
  }

  const lineStart = before.lastIndexOf('\n') + 1;
  const linePrefix = before.slice(lineStart);
  const indentMatch = /^[ \t]*/.exec(linePrefix);
  const currentIndent = indentMatch ? indentMatch[0] : '';
  const onWhitespaceOnlyPrefix = linePrefix.trim().length === 0;
  // 若光标位于某行中间且前面已有代码，自动换行并沿用当前缩进（或进入 4 空格块缩进）
  const trimmedLinePrefix = linePrefix.trim();
  const blockIndent = trimmedLinePrefix.endsWith(':') ? `${currentIndent}    ` : (currentIndent || '    ');

  let prefix = '';
  let targetIndent = currentIndent;
  if (!onWhitespaceOnlyPrefix) {
    prefix = '\n';
    targetIndent = blockIndent;
  } else if (!currentIndent) {
    // 空行处若前一行是 label:/menu:/if: 结尾，补 4 空格缩进
    const prevBlock = before.slice(0, Math.max(0, lineStart - 1));
    const prevLine = prevBlock.slice(prevBlock.lastIndexOf('\n') + 1);
    const prevIndentMatch = /^[ \t]*/.exec(prevLine);
    const prevIndent = prevIndentMatch ? prevIndentMatch[0] : '';
    if (prevLine.trim().endsWith(':')) {
      targetIndent = `${prevIndent}    `;
    } else if (prevIndent) {
      targetIndent = prevIndent;
    }
  }

  const snippetLines = body.split('\n');
  const indented = snippetLines
    .map((line, index) => {
      if (!line) return '';
      if (index === 0 && onWhitespaceOnlyPrefix) {
        const extra = targetIndent.startsWith(linePrefix) ? targetIndent.slice(linePrefix.length) : '';
        return `${extra}${line}`;
      }
      return `${targetIndent}${line}`;
    })
    .join('\n');

  const suffix = after.length > 0 && !after.startsWith('\n') ? '\n' : '';
  const inserted = `${prefix}${indented}${suffix}`;
  const nextContent = `${before}${inserted}${after}`;
  const caret = before.length + prefix.length + indented.length;
  return { content: nextContent, selectionStart: caret, selectionEnd: caret };
}

/**
 * 将 Ren'Py Lint 报告里的文件路径归一化为相对 game/ 的 POSIX 路径。
 * 若不属于 game/ 下的普通 .rpy（或属于 tl/），返回 null。
 */
export function normalizeLintFilePath(filePath) {
  const raw = String(filePath || '').trim().replace(/\\/g, '/').replace(/^\.\//, '');
  if (!raw) return null;
  let rel = raw;
  const gameIdx = rel.toLowerCase().lastIndexOf('/game/');
  if (gameIdx !== -1) {
    rel = rel.slice(gameIdx + '/game/'.length);
  } else if (rel.toLowerCase().startsWith('game/')) {
    rel = rel.slice('game/'.length);
  }
  if (!rel || !rel.toLowerCase().endsWith('.rpy')) return null;
  if (rel.toLowerCase().startsWith('tl/')) return null;
  return rel;
}

/**
 * 格式化文件大小显示。
 */
export function formatFileSize(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n < 0) return '0 B';
  if (n < 1024) return `${Math.round(n)} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

// ---------- 实时舞台预览引擎（纯函数） ----------

const NAMED_STAGE_COLORS = {
  black: '#101216',
  white: '#f4f4f5',
  gray: '#52525b',
  grey: '#52525b',
};

const NON_SAY_KEYWORDS = new Set([
  'label', 'jump', 'call', 'return', 'menu', 'scene', 'show', 'hide',
  'play', 'stop', 'queue', 'pause', 'with', 'if', 'elif', 'else', 'pass',
  'define', 'default', 'init', 'python', 'screen', 'image', 'transform',
  'style', 'window', 'voice', 'nvl', 'translate', 'old', 'new', 'while',
  'for', 'try', 'except', 'finally', 'import', 'from', 'class', 'def',
]);

const RE_INLINE_CHAR = /^[ \t]*define[ \t]+(?:\d+[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*=[ \t]*Character\((.*)\)[ \t]*$/;
const RE_INLINE_CHAR_NAME = /^\s*(?:_\(\s*)?(["'])(.*?)\1/;
const RE_INLINE_CHAR_COLOR = /\bcolor\s*=\s*(["'])(#[0-9a-fA-F]{3,8})\1/;
const RE_SCENE = /^[ \t]*scene[ \t]+(.+?)(?:[ \t]+with[ \t]+([A-Za-z0-9_().]+))?[ \t]*:?[ \t]*$/;
const RE_SHOW = /^[ \t]*show[ \t]+(.+?)(?:[ \t]+with[ \t]+([A-Za-z0-9_().]+))?[ \t]*:?[ \t]*$/;
const RE_HIDE = /^[ \t]*hide[ \t]+([A-Za-z0-9_-]+)/;
const RE_PLAY_MUSIC = /^[ \t]*play[ \t]+music[ \t]+["']([^"']+)["']/;
const RE_STOP_MUSIC = /^[ \t]*stop[ \t]+music\b/;
const RE_MENU = /^([ \t]*)menu(?:\s+[A-Za-z0-9_]+)?[ \t]*:/;
const RE_CHOICE = /^([ \t]*)["']((?:\\.|[^"'\\])*)["'](?:\s+if\b[^:]*)?[ \t]*:/;
const RE_SPEAKER_SAY = /^[ \t]*([A-Za-z_][A-Za-z0-9_]*)[ \t]+(?:[A-Za-z0-9_@]+[ \t]+)*"((?:\\.|[^"\\])*)"/;
const RE_NARRATOR_SAY = /^[ \t]*"((?:\\.|[^"\\])*)"/;

/**
 * 清理 Ren'Py 对白中的文本标签与转义序列，用于舞台预览展示。
 */
export function stripRenpyTextTags(text) {
  return String(text || '')
    .replace(/\\([\\"n])/g, (_, ch) => (ch === 'n' ? '\n' : ch))
    .replace(/\{\{/g, '\u0000LBRACE\u0000')
    .replace(/\[\[/g, '\u0000LBRACK\u0000')
    .replace(/\{[^}]*\}/g, '')
    .replace(/\u0000LBRACE\u0000/g, '{')
    .replace(/\u0000LBRACK\u0000/g, '[')
    .trim();
}

function normalizeTagKey(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ');
}

/**
 * 将 Ren'Py 图像 tag 匹配到工程中的图片素材（支持空格/下划线互换及前缀回退）。
 */
export function resolveImageAsset(tag, images) {
  if (!tag || !Array.isArray(images) || images.length === 0) return null;
  const target = normalizeTagKey(tag);
  if (!target) return null;
  const targetUnderscore = target.replace(/\s+/g, '_');

  for (const img of images) {
    if (!img) continue;
    const imgTag = normalizeTagKey(img.tag || String(img.name || '').replace(/\.[^.]+$/, ''));
    if (imgTag === target || imgTag.replace(/\s+/g, '_') === targetUnderscore) {
      return img;
    }
  }
  for (const img of images) {
    if (!img || !img.path) continue;
    const rel = String(img.path).replace(/^images\//i, '').replace(/\.[^.]+$/, '').replace(/\//g, ' ');
    if (normalizeTagKey(rel) === target) {
      return img;
    }
  }
  const firstToken = target.split(' ')[0];
  if (firstToken) {
    for (const img of images) {
      if (!img) continue;
      const imgTag = normalizeTagKey(img.tag || String(img.name || '').replace(/\.[^.]+$/, ''));
      if (imgTag === firstToken || imgTag.startsWith(`${firstToken} `)) {
        return img;
      }
    }
  }
  return null;
}

function parsePositionFromClause(clause) {
  const match = /\bat\s+([A-Za-z0-9_]+)/i.exec(clause);
  if (!match) return null;
  const pos = match[1].toLowerCase();
  if (pos.includes('left')) return 'left';
  if (pos.includes('right')) return 'right';
  return 'center';
}

function extractImageTagFromClause(clause) {
  return String(clause || '')
    .split(/\s+(?:at|as|behind|onlayer|zorder|with)\b/i)[0]
    .replace(/:$/, '')
    .trim();
}

function resolveStageColor(tag) {
  const clean = String(tag || '').trim().toLowerCase();
  if (NAMED_STAGE_COLORS[clean]) return NAMED_STAGE_COLORS[clean];
  if (/^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i.test(clean)) return clean;
  return null;
}

/**
 * 依据当前脚本文本与光标所在行，模拟 Ren'Py 实时舞台状态（背景、立绘位置、BGM、对白与分支选项）。
 */
export function computeStagePreviewState(scriptContent, cursorLine, characters = [], assets = null) {
  const text = typeof scriptContent === 'string' ? scriptContent : '';
  const lines = text.split(/\r?\n/);
  const clampedLine = Math.max(1, Math.min(lines.length || 1, Math.floor(Number(cursorLine) || 1)));
  const images = Array.isArray(assets?.images) ? assets.images : [];

  // 合并工程角色表与当前脚本内临时定义
  const charMap = new Map();
  if (Array.isArray(characters)) {
    for (const ch of characters) {
      if (ch && ch.var) {
        charMap.set(ch.var, { name: ch.name || ch.var, color: ch.color || '' });
      }
    }
  }
  for (const line of lines) {
    const m = RE_INLINE_CHAR.exec(line);
    if (!m) continue;
    const varName = m[1];
    if (charMap.has(varName)) continue;
    const args = m[2];
    const nameMatch = RE_INLINE_CHAR_NAME.exec(args);
    const colorMatch = RE_INLINE_CHAR_COLOR.exec(args);
    charMap.set(varName, {
      name: nameMatch ? nameMatch[2] : varName,
      color: colorMatch ? colorMatch[2] : '',
    });
  }

  const labels = parseLabelsFromText(text);
  const activeLabel = findActiveLabelAtLine(labels, clampedLine);
  const startLine = activeLabel ? activeLabel.line : 1;

  let background = null;
  const spriteMap = new Map();
  let music = null;
  let dialogue = null;
  let transition = null;
  let activeMenuStart = -1;
  let activeMenuIndent = -1;

  for (let lineNo = startLine; lineNo <= clampedLine; lineNo += 1) {
    const rawLine = lines[lineNo - 1] ?? '';
    const trimmed = rawLine.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;

    const indent = rawLine.length - rawLine.trimStart().length;
    if (activeMenuStart !== -1 && indent <= activeMenuIndent && lineNo > activeMenuStart) {
      activeMenuStart = -1;
      activeMenuIndent = -1;
    }

    const menuMatch = RE_MENU.exec(rawLine);
    if (menuMatch) {
      activeMenuStart = lineNo;
      activeMenuIndent = menuMatch[1].length;
      continue;
    }

    const sceneMatch = RE_SCENE.exec(rawLine);
    if (sceneMatch) {
      const tag = extractImageTagFromClause(sceneMatch[1]);
      const img = resolveImageAsset(tag, images);
      const color = img ? null : resolveStageColor(tag);
      background = tag ? { tag, imagePath: img ? img.path : null, color } : null;
      spriteMap.clear();
      if (sceneMatch[2]) transition = sceneMatch[2];
      continue;
    }

    const showMatch = RE_SHOW.exec(rawLine);
    if (showMatch) {
      const clause = showMatch[1];
      const tag = extractImageTagFromClause(clause);
      if (tag) {
        const baseTag = tag.split(/\s+/)[0].toLowerCase();
        const prev = spriteMap.get(baseTag);
        const explicitPos = parsePositionFromClause(clause);
        const position = explicitPos || prev?.position || 'center';
        const img = resolveImageAsset(tag, images);
        spriteMap.set(baseTag, {
          baseTag,
          tag,
          position,
          imagePath: img ? img.path : null,
        });
      }
      if (showMatch[2]) transition = showMatch[2];
      continue;
    }

    const hideMatch = RE_HIDE.exec(rawLine);
    if (hideMatch) {
      spriteMap.delete(hideMatch[1].toLowerCase());
      continue;
    }

    const playMatch = RE_PLAY_MUSIC.exec(rawLine);
    if (playMatch) {
      music = playMatch[1];
      continue;
    }

    if (RE_STOP_MUSIC.test(rawLine)) {
      music = null;
      continue;
    }

    // 分支选项标题本身不算旁白对白
    if (activeMenuStart !== -1 && RE_CHOICE.test(rawLine)) {
      continue;
    }

    const speakerMatch = RE_SPEAKER_SAY.exec(rawLine);
    if (speakerMatch && !NON_SAY_KEYWORDS.has(speakerMatch[1].toLowerCase())) {
      const speakerVar = speakerMatch[1];
      const info = charMap.get(speakerVar);
      dialogue = {
        speakerVar,
        speakerName: info ? info.name : speakerVar,
        speakerColor: info ? info.color : '',
        text: stripRenpyTextTags(speakerMatch[2]),
      };
      continue;
    }

    const narratorMatch = RE_NARRATOR_SAY.exec(rawLine);
    if (narratorMatch) {
      dialogue = {
        speakerVar: null,
        speakerName: null,
        speakerColor: null,
        text: stripRenpyTextTags(narratorMatch[1]),
      };
    }
  }

  // 若光标正位于某个 menu: 块中，向前扫描出该 menu 的全部选项，方便实时预览按钮效果
  const choices = [];
  if (activeMenuStart !== -1) {
    let choiceIndent = -1;
    for (let i = activeMenuStart; i < lines.length; i += 1) {
      const rawLine = lines[i] ?? '';
      const trimmed = rawLine.trim();
      if (!trimmed || trimmed.startsWith('#')) continue;
      const indent = rawLine.length - rawLine.trimStart().length;
      if (indent <= activeMenuIndent) break;
      const m = RE_CHOICE.exec(rawLine);
      if (m) {
        if (choiceIndent === -1) choiceIndent = indent;
        if (indent === choiceIndent) {
          choices.push(stripRenpyTextTags(m[2]));
        }
      }
    }
  }

  return {
    activeLabel: activeLabel ? activeLabel.id : null,
    background,
    sprites: Array.from(spriteMap.values()),
    music,
    dialogue,
    choices,
    transition,
  };
}

