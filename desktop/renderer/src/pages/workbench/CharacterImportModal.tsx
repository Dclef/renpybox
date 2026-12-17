import { useRef, useState } from 'react';
import { Button, Modal, Select, Spin, Tag } from 'antd';
import { charactersFromGlossary, charactersFromWorldbook, importCharactersFile } from '../../api';
import type { TextKey } from '../../i18n';

export type CharacterImportSource = 'worldbook' | 'glossary' | 'file' | null;
type Strategy = 'merge' | 'skip' | 'overwrite';

export function CharacterImportModal({
  source,
  onClose,
  onImported,
  onToast,
  t,
}: {
  source: CharacterImportSource;
  onClose: () => void;
  onImported: () => Promise<void> | void;
  onToast: (tone: 'success' | 'warning' | 'error' | 'info', text: string) => void;
  t: (key: TextKey) => string;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [strategy, setStrategy] = useState<Strategy>('merge');
  const [loading, setLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState('');
  const [drafts, setDrafts] = useState<Array<Record<string, unknown>>>([]);
  const [skippedExisting, setSkippedExisting] = useState<string[]>([]);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileHeaders, setFileHeaders] = useState<string[]>([]);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [totalRows, setTotalRows] = useState(0);
  const [loadedKey, setLoadedKey] = useState<string>('');

  async function loadPreview(kind: 'worldbook' | 'glossary') {
    setLoading(true);
    setError('');
    setDrafts([]);
    setSkippedExisting([]);
    try {
      const res = kind === 'worldbook'
        ? await charactersFromWorldbook({ preview: true, strategy })
        : await charactersFromGlossary({ preview: true, strategy });
      setDrafts(Array.isArray(res.drafts) ? (res.drafts as Array<Record<string, unknown>>) : []);
      setSkippedExisting(Array.isArray(res.skipped_existing) ? (res.skipped_existing as string[]) : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleFilePick(file: File | undefined) {
    if (!file) return;
    setSelectedFile(file);
    setLoading(true);
    setError('');
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('preview', 'true');
      const res = await importCharactersFile(form);
      setFileHeaders(Array.isArray(res.headers) ? (res.headers as string[]) : []);
      setMapping((res.suggested_mapping as Record<string, string>) || {});
      setTotalRows(Number(res.total_rows || 0));
      setDrafts(Array.isArray(res.cards_preview) ? (res.cards_preview as Array<Record<string, unknown>>) : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  if (source && source !== 'file' && loadedKey !== source) {
    setLoadedKey(source);
    void loadPreview(source);
  }
  if (!source && loadedKey) {
    setLoadedKey('');
  }

  async function handleConfirm() {
    if (!source) return;
    setCommitting(true);
    setError('');
    try {
      let res: Record<string, unknown>;
      if (source === 'worldbook') {
        res = await charactersFromWorldbook({ preview: false, cards: drafts, strategy });
      } else if (source === 'glossary') {
        res = await charactersFromGlossary({ preview: false, strategy });
      } else {
        if (!selectedFile) return;
        const form = new FormData();
        form.append('file', selectedFile);
        form.append('preview', 'false');
        form.append('strategy', strategy);
        form.append('mapping_json', JSON.stringify(mapping));
        res = await importCharactersFile(form);
      }
      const added = Number(res.added ?? 0);
      const updated = Number(res.updated ?? 0);
      const skipped = Number(res.skipped ?? 0);
      onToast('success', '+' + added + ' / ~' + updated + ' / -' + skipped);
      await onImported();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setCommitting(false);
    }
  }

  const title = source === 'worldbook'
    ? t('workbench_from_worldbook')
    : source === 'glossary'
      ? t('workbench_from_glossary')
      : t('workbench_import_file');

  const canCommit = source === 'file' ? Boolean(selectedFile && !loading && totalRows > 0) : Boolean(!loading && drafts.length > 0);

  return (
    <Modal
      open={Boolean(source)}
      onCancel={() => { setSelectedFile(null); setDrafts([]); setError(''); onClose(); }}
      title={title}
      width={680}
      okButtonProps={{ disabled: !canCommit, loading: committing }}
      onOk={() => void handleConfirm()}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12 }}>
        <span>{t('workbench_import_strategy')}:</span>
        <Select<Strategy>
          value={strategy}
          onChange={setStrategy}
          style={{ width: 220 }}
          options={[
            { value: 'merge', label: t('workbench_strategy_merge') },
            { value: 'skip', label: t('workbench_strategy_skip') },
            { value: 'overwrite', label: t('workbench_strategy_overwrite') },
          ]}
        />
        {source === 'file' ? (
          <>
            <Button onClick={() => fileRef.current?.click()}>{t('workbench_import_file')}</Button>
            <input ref={fileRef} type="file" accept=".xlsx,.csv,.tsv" hidden onChange={(e) => void handleFilePick(e.target.files?.[0])} />
          </>
        ) : (
          <Button size="small" loading={loading} onClick={() => source && void loadPreview(source)}>刷新预览</Button>
        )}
      </div>
      {error ? <p style={{ color: '#cf1322' }}>{error}</p> : null}
      {loading ? <div style={{ padding: 20, textAlign: 'center' }}><Spin /></div> : null}
      {source === 'file' && selectedFile && !loading ? (
        <p style={{ fontSize: 12, marginBottom: 8 }}>{selectedFile.name} · {totalRows} rows · {fileHeaders.join(', ')}</p>
      ) : null}
      {!loading && skippedExisting.length ? (
        <p style={{ fontSize: 12, opacity: 0.75 }}>已存在跳过: {skippedExisting.join(', ')}</p>
      ) : null}
      {!loading && drafts.length ? (
        <ul style={{ maxHeight: 300, overflowY: 'auto', listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 6 }}>
          {drafts.map((card, idx) => (
            <li key={String(card.id ?? idx)} style={{ padding: '6px 10px', borderRadius: 6, background: 'rgba(0,0,0,0.03)', fontSize: 12 }}>
              <strong>{String(card.name ?? '')}</strong>
              {card.name_translation ? <Tag style={{ marginLeft: 6 }}>{String(card.name_translation)}</Tag> : null}
              {card.identity ? <span style={{ marginLeft: 6 }}>{String(card.identity)}</span> : null}
              {card.faction ? <Tag style={{ marginLeft: 6 }}>{String(card.faction)}</Tag> : null}
            </li>
          ))}
        </ul>
      ) : !loading && !error ? <p style={{ opacity: 0.7 }}>暂无待导入角色</p> : null}
    </Modal>
  );
}
