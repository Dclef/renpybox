// 日志只通过受限 preload 读取。着色用文本节点，不把日志当 HTML 解析。
(function () {
  const $ = (id) => document.getElementById(id);
  const bridge = window.shellBridge;
  const output = $('log-output');
  const status = $('status');
  const sourceSelect = $('source');
  const autoRefresh = $('auto-refresh');
  const exportButton = $('export');
  const revealButton = $('reveal');
  const levelIds = ['level-info', 'level-warning', 'level-error', 'level-debug'];
  let source = 'app';
  let loading = false;
  let copying = false;
  let exporting = false;
  let revealing = false;
  let disposed = false;
  let firstRead = true;
  let text = '';
  let requestId = 0;
  let timer;
  let noticeUntil = 0;

  function setStatus(message, error = false, hold = false) {
    status.textContent = message;
    status.dataset.error = String(error);
    noticeUntil = hold ? Date.now() + 5000 : 0;
  }

  // 同时兼容 app.log（[时间] [WARNING]）与 desktop.log（2026-12-17T...Z [WARN]）两种记录头。
  const RECORD_START_RE = /^(?:\[[^\]]*\]\s+|\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^\s]*\s+)?\[(DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL)\]/i;

  function isRecordStart(line) {
    return RECORD_START_RE.test(line);
  }

  function levelOf(line) {
    const match = line.match(RECORD_START_RE);
    if (!match) return '';
    const level = match[1].toUpperCase();
    return level === 'WARN' ? 'WARNING' : level;
  }

  function groupLog(raw) {
    const ends = raw.endsWith('\n');
    const body = ends ? raw.slice(0, -1) : raw;
    if (body === '') return [];
    const groups = [];
    for (const line of body.split('\n')) {
      const normalized = line.replace(/\r$/, '');
      if (groups.length === 0 || isRecordStart(normalized)) {
        groups.push({ lines: [line], level: levelOf(normalized) });
      } else {
        groups[groups.length - 1].lines.push(line);
      }
    }
    return groups.map((group) => {
      const joined = group.lines.join('\n');
      return {
        lines: group.lines,
        level: group.level,
        text: joined,
        llm: joined.includes('[LLM]'),
        think: joined.includes('[LLM][THINK]'),
      };
    });
  }

  function levelEnabled(level) {
    if ($('level-all').checked) return true;
    if (!level || level === 'INFO') return $('level-info').checked;
    if (level === 'WARNING') return $('level-warning').checked;
    if (level === 'ERROR' || level === 'CRITICAL') return $('level-error').checked;
    if (level === 'DEBUG') return $('level-debug').checked;
    return $('level-info').checked;
  }

  function entryVisible(entry) {
    if (!levelEnabled(entry.level)) return false;
    if ($('only-llm').checked && !entry.llm) return false;
    if (!$('show-think').checked && entry.think) return false;
    return true;
  }

  function entryClass(entry) {
    const classes = ['log-entry'];
    if (entry.think) classes.push('log-think');
    else if (entry.level === 'ERROR' || entry.level === 'CRITICAL') classes.push('log-error');
    else if (entry.level === 'WARNING' || entry.text.includes('[LLM][WARN]')) classes.push('log-warning');
    else if (entry.level === 'DEBUG') classes.push('log-debug');
    else if (entry.llm) classes.push('log-llm');
    return classes.join(' ');
  }

  function renderOutput() {
    if (!text) {
      output.textContent = '暂无日志';
      output.dataset.empty = 'true';
      return;
    }
    const visible = groupLog(text).filter(entryVisible);
    if (!visible.length) {
      output.textContent = '当前筛选下没有日志';
      output.dataset.empty = 'true';
      return;
    }
    output.dataset.empty = 'false';
    const keepTrailing = text.endsWith('\n');
    const frag = document.createDocumentFragment();
    visible.forEach((entry, index) => {
      const span = document.createElement('span');
      span.className = entryClass(entry);
      const last = index === visible.length - 1;
      span.textContent = entry.lines.join('\n') + (last && !keepTrailing ? '' : '\n');
      frag.appendChild(span);
    });
    output.replaceChildren(frag);
  }

  async function refresh(manual = false) {
    if (disposed || loading || !bridge?.logs?.read) return;
    const id = ++requestId;
    loading = true;
    $('refresh').disabled = true;
    if (manual || firstRead) setStatus('读取中…');
    try {
      const result = await bridge.logs.read(source);
      if (disposed || id !== requestId) return;
      if (typeof result?.text !== 'string') throw new Error('日志内容读取异常');
      // 更新文本前计算，读取期间用户往上滚动也不会被拉回底部。
      const followTail = firstRead || output.scrollHeight - output.clientHeight - output.scrollTop <= 32;
      const previousTop = output.scrollTop;
      if (firstRead || text !== result.text) {
        text = result.text;
        renderOutput();
        output.scrollTop = followTail ? output.scrollHeight : previousTop;
      }
      firstRead = false;
      $('copy').disabled = copying || !text;
      exportButton.disabled = exporting || !text;
      $('truncation').hidden = result.truncated !== true;
      if (manual || Date.now() >= noticeUntil) {
        const time = new Date().toLocaleTimeString('zh-CN', { hour12: false });
        setStatus(text ? '已刷新 · ' + time : '暂无日志');
      }
    } catch (error) {
      if (!disposed && id === requestId) {
        setStatus('读取失败：' + (error?.message || error), true);
        if (firstRead) output.textContent = '暂无可显示的日志，请重试。';
      }
    } finally {
      if (id === requestId) {
        loading = false;
        if (!disposed) $('refresh').disabled = false;
      }
    }
  }

  function syncAutoRefresh() {
    clearInterval(timer);
    timer = undefined;
    if (autoRefresh.checked && !disposed) timer = setInterval(() => void refresh(), 2000);
  }

  $('refresh').addEventListener('click', () => void refresh(true));
  autoRefresh.addEventListener('change', syncAutoRefresh);
  document.querySelector('.log-filters').addEventListener('change', (event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement)) return;
    if (target.id === 'level-all') {
      levelIds.forEach((id) => { $(id).checked = target.checked; });
    } else if (target.id.startsWith('level-')) {
      $('level-all').checked = levelIds.every((id) => $(id).checked);
    }
    const stick = output.scrollHeight - output.clientHeight - output.scrollTop <= 32;
    const previousTop = output.scrollTop;
    renderOutput();
    if (target.id === 'show-think' && target.checked) {
      const nodes = output.querySelectorAll('.log-think');
      const tail = nodes[nodes.length - 1];
      if (tail) {
        tail.scrollIntoView({ block: 'nearest' });
        return;
      }
    }
    output.scrollTop = stick ? output.scrollHeight : previousTop;
  });
  sourceSelect.addEventListener('change', () => {
    source = sourceSelect.value === 'desktop' ? 'desktop' : 'app';
    ++requestId;
    loading = false;
    firstRead = true;
    text = '';
    noticeUntil = 0;
    output.textContent = '正在读取日志…';
    output.dataset.empty = 'true';
    output.scrollTop = 0;
    $('truncation').hidden = true;
    $('copy').disabled = true;
    exportButton.disabled = true;
    void refresh(true);
  });
  $('copy').addEventListener('click', async () => {
    if (copying || !text || !bridge?.logs?.copy) return;
    const copiedSource = source;
    copying = true;
    $('copy').disabled = true;
    try {
      await bridge.logs.copy(text);
      if (!disposed && source === copiedSource) setStatus('已复制当前显示的日志', false, true);
    } catch (error) {
      if (!disposed && source === copiedSource) setStatus('复制失败：' + (error?.message || error), true, true);
    } finally {
      copying = false;
      if (!disposed) $('copy').disabled = !text;
    }
  });
  exportButton.addEventListener('click', async () => {
    if (exporting || !text || !bridge?.logs?.export) return;
    const exportedSource = source;
    exporting = true;
    exportButton.disabled = true;
    try {
      const result = await bridge.logs.export(exportedSource, text);
      if (disposed || source !== exportedSource) return;
      if (result?.canceled) setStatus('已取消导出', false, true);
      else if (result?.written === false) setStatus('日志还没有内容，暂无可导出的文件', true, true);
      else setStatus('已导出日志 · ' + (result?.path || ''), false, true);
    } catch (error) {
      if (!disposed && source === exportedSource) setStatus('导出失败：' + (error?.message || error), true, true);
    } finally {
      exporting = false;
      if (!disposed) exportButton.disabled = !text;
    }
  });
  revealButton.addEventListener('click', async () => {
    if (revealing || !bridge?.logs?.reveal) return;
    const revealedSource = source;
    revealing = true;
    revealButton.disabled = true;
    try {
      const result = await bridge.logs.reveal(revealedSource);
      if (disposed || source !== revealedSource) return;
      setStatus(result?.kind === 'file' ? '已在文件管理器中定位日志文件' : '日志文件尚未生成，已打开日志目录', false, true);
    } catch (error) {
      if (!disposed && source === revealedSource) setStatus('打开日志失败：' + (error?.message || error), true, true);
    } finally {
      revealing = false;
      if (!disposed) revealButton.disabled = false;
    }
  });
  $('close').addEventListener('click', () => bridge?.close ? bridge.close() : window.close());
  window.addEventListener('unload', () => { disposed = true; clearInterval(timer); }, { once: true });

  if (!bridge?.logs?.read || !bridge?.logs?.copy || !bridge?.logs?.export || !bridge?.logs?.reveal) {
    setStatus('日志接口不可用，请重新打开应用。', true);
    output.textContent = '暂无可显示的日志';
    $('refresh').disabled = true;
    $('copy').disabled = true;
    exportButton.disabled = true;
    revealButton.disabled = true;
    sourceSelect.disabled = true;
    autoRefresh.disabled = true;
    ['level-all', ...levelIds, 'only-llm', 'show-think'].forEach((id) => { $(id).disabled = true; });
    return;
  }
  syncAutoRefresh();
  void refresh();
})();
