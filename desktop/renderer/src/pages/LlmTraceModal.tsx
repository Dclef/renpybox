import { useEffect, useState } from 'react';
import { Modal, Spin, Tag, Tabs } from 'antd';
import { getLlmTrace, type LlmTraceDetail } from '../api';
import type { TextKey } from '../i18n';

export function LlmTraceModal({
  traceId,
  onClose,
  t,
}: {
  traceId: string | null;
  onClose: () => void;
  t: (key: TextKey) => string;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [detail, setDetail] = useState<LlmTraceDetail | null>(null);

  useEffect(() => {
    if (!traceId) {
      setDetail(null);
      setError('');
      return;
    }
    let alive = true;
    setLoading(true);
    setError('');
    void getLlmTrace(traceId)
      .then((data) => { if (alive) setDetail(data); })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : String(err)); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [traceId]);

  const statusColor =
    detail?.status === 'ok' ? 'green' : detail?.status === 'warning' ? 'orange' : detail?.status === 'error' ? 'red' : 'blue';
  const preStyle = { maxHeight: 380, overflow: 'auto' as const, whiteSpace: 'pre-wrap' as const, wordBreak: 'break-word' as const, fontSize: 12, padding: 10, background: 'rgba(0,0,0,0.04)', borderRadius: 6 };

  return (
    <Modal
      open={Boolean(traceId)}
      onCancel={onClose}
      footer={null}
      width={820}
      title={detail ? [t('llm_trace_modal_title'), detail.label || detail.trace_id].join(' · ') : t('llm_trace_modal_title')}
    >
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
      ) : null}
    </Modal>
  );
}
