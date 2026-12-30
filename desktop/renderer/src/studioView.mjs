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
