import { useEffect, useState } from 'react';
import { Button, Modal, Spin, Tag, Tabs } from 'antd';
import { getLlmTrace, listLlmTraces, type LlmTraceDetail, type LlmTraceSummary } from '../api';
import type { TextKey } from '../i18n';

export function LlmTraceModal({
  traceId,
  onClose,
  t,
  browse = false,
  caller = '',
}: {
  traceId: string | null;
  onClose: () => void;
  t: (key: TextKey) => string;
  browse?: boolean;
  caller?: string;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [detail, setDetail] = useState<LlmTraceDetail | null>(null);
  const [list, setList] = useState<LlmTraceSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(traceId);
  const open = Boolean(traceId) || browse;
  const activeId = traceId || selectedId;

  useEffect(() => {
    setSelectedId(traceId);
  }, [traceId]);

  useEffect(() => {
    if (!open) {
      setDetail(null);
      setError('');
      setList([]);
      setSelectedId(null);
      return;
    }
    if (activeId) return;
    if (!browse) return;
    let alive = true;
    setLoading(true);
    setError('');
    void listLlmTraces({ limit: 20, caller: caller || undefined })
      .then((data) => { if (alive) setList(Array.isArray(data.traces) ? data.traces : []); })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : String(err)); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [open, browse, caller, activeId]);

  useEffect(() => {
    if (!activeId) {
      setDetail(null);
      return;
    }
    let alive = true;
    setLoading(true);
    setError('');
    void getLlmTrace(activeId)
      .then((data) => { if (alive) setDetail(data); })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : String(err)); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [activeId]);

  const statusColor =
    detail?.status === 'ok' ? 'green' : detail?.status === 'warning' ? 'orange' : detail?.status === 'error' ? 'red' : 'blue';
  const preStyle = { maxHeight: 380, overflow: 'auto' as const, whiteSpace: 'pre-wrap' as const, wordBreak: 'break-word' as const, fontSize: 12, padding: 10, background: 'rgba(0,0,0,0.04)', borderRadius: 6 };

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      width={820}
      title={detail ? [t('llm_trace_modal_title'), detail.label || detail.trace_id].join(' · ') : (browse && !activeId ? t('llm_trace_recent_title') : t('llm_trace_modal_title'))}
    >
      {browse && activeId ? (
        <Button size="small" style={{ marginBottom: 8 }} onClick={() => { setSelectedId(null); setDetail(null); }}>{t('llm_trace_back_to_list')}</Button>
      ) : null}
      {loading ? (
        <div style={{ padding: 24, textAlign: 'center' }}><Spin /></div>
      ) : error ? (
        <p style={{ color: '#cf1322' }}>{error}</p>
      ) : detail ? (
        <div className="rb-llm-trace-detail">
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 12, alignItems: 'center' }}>
            <Tag color={statusColor}>{detail.status}</Tag>
            <Tag>{detail.caller}</Tag>
            {detail.model ? <Tag>{detail.model}</Tag> : null}
            <span>{detail.elapsed_s}s</span>
            {detail.input_tokens != null || detail.output_tokens != null ? (
              <span>tokens: {detail.input_tokens ?? '-'} / {detail.output_tokens ?? '-'}</span>
            ) : null}
            <span>think: {detail.think_chars}</span>
            <span>id: {detail.trace_id}</span>
          </div>
          {detail.warning_reason ? (
            <div style={{ marginBottom: 8, padding: '6px 10px', background: 'rgba(250, 173, 20, 0.12)', borderRadius: 6 }}>
              <strong>{t('llm_trace_warning')}: </strong>{detail.warning_reason}
            </div>
          ) : null}
          {detail.error_message ? (
            <div style={{ marginBottom: 8, padding: '6px 10px', background: 'rgba(255, 77, 79, 0.12)', borderRadius: 6 }}>
              <strong>{t('llm_trace_error')}: </strong>{detail.error_message}
            </div>
          ) : null}
          <Tabs
            defaultActiveKey={detail.think ? 'think' : 'response'}
            items={[
              {
                key: 'think',
                label: t('llm_trace_tab_think') + ' (' + detail.think.length + ')',
                children: <pre style={preStyle}>{detail.think || t('llm_trace_empty')}</pre>,
              },
              {
                key: 'chunk',
                label: t('llm_trace_tab_chunk') + ' (' + detail.chunk_preview.length + ')',
                children: <pre style={preStyle}>{detail.chunk_preview || t('llm_trace_empty')}</pre>,
              },
              {
                key: 'response',
                label: t('llm_trace_tab_response') + ' (' + detail.response_text.length + ')',
                children: <pre style={preStyle}>{detail.response_text || t('llm_trace_empty')}</pre>,
              },
            ]}
          />
        </div>
      ) : browse ? (
        !list.length ? <p>{t('llm_trace_recent_empty')}</p> : (
          <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 8 }}>
            {list.map((item) => (
              <li key={item.trace_id}>
                <Button block style={{ textAlign: 'left', height: 'auto', padding: '8px 10px' }} onClick={() => setSelectedId(item.trace_id)}>
                  <div><strong>{item.label || item.trace_id}</strong> <Tag>{item.caller}</Tag> <Tag>{item.status}</Tag></div>
                  <small>{item.model || ''} {item.elapsed_s}s</small>
                </Button>
              </li>
            ))}
          </ul>
        )
      ) : null}
    </Modal>
  );
}
