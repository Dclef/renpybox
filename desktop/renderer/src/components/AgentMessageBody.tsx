import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useT } from '../i18n';

function inline(text: string): ReactNode[] {
  return text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g).map((part, index) => {
    if (part.startsWith('`') && part.endsWith('`')) return <code key={index}>{part.slice(1, -1)}</code>;
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={index}>{part.slice(2, -2)}</strong>;
    return part;
  });
}

function CodeBlock(props: { code: string; language: string; onCopyError?: (message: string) => void }) {
  const t = useT();
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const timerRef = useRef<number | undefined>(undefined);

  useEffect(() => () => {
    if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
  }, []);

  const label = props.language
    ? t('agent_page_code_block_lang').replace('{lang}', props.language)
    : t('agent_page_code_block');

  const handleCopy = () => {
    const clearLater = (delay: number) => {
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => {
        timerRef.current = undefined;
        setCopyState('idle');
      }, delay);
    };
    const reportFailure = () => {
      const failure = t('agent_page_copy_failed');
      props.onCopyError?.(failure);
      setCopyState('failed');
      clearLater(2500);
    };
    if (!navigator.clipboard?.writeText) {
      reportFailure();
      return;
    }
    void navigator.clipboard.writeText(props.code)
      .then(() => {
        setCopyState('copied');
        clearLater(1800);
      })
      .catch(reportFailure);
  };

  return (
    <div className="agent-code-block">
      <div className="agent-code-toolbar">
        {props.language ? <span className="agent-code-lang">{props.language}</span> : <span />}
        <button
          type="button"
          className="agent-code-copy"
          data-state={copyState}
          onClick={handleCopy}
        >
          {copyState === 'copied'
            ? t('agent_page_code_copied')
            : copyState === 'failed'
              ? t('agent_page_copy_failed')
              : t('agent_page_code_copy')}
        </button>
      </div>
      <pre aria-label={label}><code>{props.code}</code></pre>
    </div>
  );
}

export function AgentMessageBody(props: { text: string; onCopyError?: (message: string) => void }) {
  const lines = props.text.split('\n');
  const blocks: ReactNode[] = [];
  let index = 0;
  while (index < lines.length) {
    const start = index;
    const line = lines[index];
    if (!line.trim()) { index += 1; continue; }
    if (line.trim().startsWith('```')) {
      const language = line.trim().slice(3).trim();
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !lines[index].trim().startsWith('```')) {
        code.push(lines[index]);
        index += 1;
      }
      index += 1;
      blocks.push(<CodeBlock key={start} code={code.join('\n')} language={language} onCopyError={props.onCopyError} />);
      continue;
    }
    const heading = line.match(/^#{1,3}\s+(.+)/);
    if (heading) {
      blocks.push(<h3 key={start}>{inline(heading[1])}</h3>);
      index += 1;
      continue;
    }
    const list = /^\s*(?:[-*]|\d+\.)\s+/;
    if (list.test(line)) {
      const items: ReactNode[] = [];
      const ordered = /^\s*\d+\./.test(line);
      while (index < lines.length && list.test(lines[index])) {
        items.push(<li key={index}>{inline(lines[index].replace(list, ''))}</li>);
        index += 1;
      }
      blocks.push(ordered ? <ol key={start}>{items}</ol> : <ul key={start}>{items}</ul>);
      continue;
    }
    const paragraph: string[] = [];
    while (index < lines.length && lines[index].trim() && !/^\s*(?:```|#{1,3}\s|[-*]\s|\d+\.\s)/.test(lines[index])) {
      paragraph.push(lines[index]);
      index += 1;
    }
    if (!paragraph.length) { paragraph.push(lines[index]); index += 1; }
    blocks.push(<p key={start}>{inline(paragraph.join('\n'))}</p>);
  }
  return <div className="agent-message-body">{blocks}</div>;
}
