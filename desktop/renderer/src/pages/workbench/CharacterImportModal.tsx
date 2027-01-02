import { useEffect, useRef, useState } from 'react';
import { Button, Checkbox, Input, Modal, Select, Spin, Tag } from 'antd';
import { charactersFromGlossary, charactersFromWorldbook, importCharactersFile } from '../../api';
import { fillTemplate } from '../../lib/glossaryView.mjs';
import type { TextKey } from '../../i18n';
import {
  IMPORT_FIELD_LABEL_KEYS,
  WORLDBOOK_EDIT_FIELDS,
  allDraftKeys,
  applyCardField,
  cardFieldText,
  draftKey,
  initialMappingFromPreview,
  mappingJson,
  namedDraftCards,
  selectedDraftCards,
  supportedImportFields,
  usedImportFields,
} from './characterImportView.mjs';

export type CharacterImportSource = 'worldbook' | 'glossary' | 'file' | null;
type Strategy = 'merge' | 'skip' | 'overwrite';

const FIELD_LABEL_KEYS = IMPORT_FIELD_LABEL_KEYS as Record<string, TextKey>;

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
  const previewSeq = useRef(0);
  const [strategy, setStrategy] = useState<Strategy>('merge');
  const [loading, setLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState('');
  const [drafts, setDrafts] = useState<Array<Record<string, unknown>>>([]);
  const [selectedKeys, setSelectedKeys] = useState<string[]>([]);
  const [skippedExisting, setSkippedExisting] = useState<string[]>([]);
  const [nonCharacterSelected, setNonCharacterSelected] = useState(0);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileHeaders, setFileHeaders] = useState<string[]>([]);
  const [supportedFields, setSupportedFields] = useState<string[]>([]);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [totalRows, setTotalRows] = useState(0);
  const [skippedNoName, setSkippedNoName] = useState(0);
  const [previewNonce, setPreviewNonce] = useState(0);

  function resetFileState() {
    setSelectedFile(null);
    setFileHeaders([]);
    setSupportedFields([]);
    setMapping({});
    setTotalRows(0);
    setSkippedNoName(0);
    if (fileRef.current) fileRef.current.value = '';
  }

  function applyDrafts(next: Array<Record<string, unknown>>) {
    setDrafts(next);
    setSelectedKeys(allDraftKeys(next));
  }

  async function loadPreview(kind: 'worldbook' | 'glossary', signal?: AbortSignal) {
    const seq = ++previewSeq.current;
    setLoading(true);
    setError('');
    setDrafts([]);
    setSelectedKeys([]);
    setSkippedExisting([]);
    setNonCharacterSelected(0);
    try {
      const res = kind === 'worldbook'
        ? await charactersFromWorldbook({ preview: true, strategy })
        : await charactersFromGlossary({ preview: true, strategy });
      if (signal?.aborted || seq !== previewSeq.current) return;
      applyDrafts(Array.isArray(res.drafts) ? (res.drafts as Array<Record<string, unknown>>) : []);
      setSkippedExisting(Array.isArray(res.skipped_existing) ? (res.skipped_existing as string[]) : []);
      setNonCharacterSelected(Number(res.non_character_selected ?? 0) || 0);
    } catch (err) {
      if (signal?.aborted || seq !== previewSeq.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (!signal?.aborted && seq === previewSeq.current) setLoading(false);
    }
  }

  async function previewFile(file: File, nextMapping?: Record<string, string>, headers = fileHeaders) {
    const seq = ++previewSeq.current;
    setLoading(true);
    setError('');
    try {
      const form = new FormData();
      form.append('file', file);
      form.append('preview', 'true');
      form.append('strategy', strategy);
      if (nextMapping) form.append('mapping_json', mappingJson(headers, nextMapping));
      const res = await importCharactersFile(form);
      if (seq !== previewSeq.current) return;
      const nextHeaders = Array.isArray(res.headers) ? res.headers.map((item) => String(item ?? '')) : [];
      setFileHeaders(nextHeaders);
      setSupportedFields(supportedImportFields(res));
      setMapping(initialMappingFromPreview(res));
      setTotalRows(Number(res.total_rows || 0));
      setSkippedNoName(Number(res.skipped_no_name || 0));
      applyDrafts(Array.isArray(res.cards_preview) ? res.cards_preview : []);
    } catch (err) {
      if (seq !== previewSeq.current) return;
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (seq === previewSeq.current) setLoading(false);
    }
  }

  async function handleFilePick(file: File | undefined) {
    if (!file) return;
    setSelectedFile(file);
    await previewFile(file);
  }

  async function handleMappingChange(header: string, field: string) {
    if (!selectedFile) return;
    const next = { ...mapping, [header]: field };
    setMapping(next);
    await previewFile(selectedFile, next, fileHeaders);
  }

  useEffect(() => {
    if (source !== 'file') return;
    setDrafts([]);
    setSelectedKeys([]);
    setSkippedExisting([]);
    setNonCharacterSelected(0);
    setError('');
    resetFileState();
  }, [source]);

  useEffect(() => {
    if (!source) {
      setDrafts([]);
      setSelectedKeys([]);
      setSkippedExisting([]);
      setNonCharacterSelected(0);
      setError('');
      resetFileState();
      return;
    }
    if (source === 'file') return;
    const controller = new AbortController();
    void loadPreview(source, controller.signal);
    return () => controller.abort();
  }, [source, strategy, previewNonce]);

  async function handleConfirm() {
    if (!source) return;
    setCommitting(true);
    setError('');
    try {
      let res: Record<string, unknown>;
      if (source === 'worldbook') {
        const cards = namedDraftCards(selectedDraftCards(drafts, selectedKeys));
        if (!cards.length) return;
        res = await charactersFromWorldbook({ preview: false, cards, strategy });
      } else if (source === 'glossary') {
        res = await charactersFromGlossary({ preview: false, strategy });
      } else {
        if (!selectedFile) return;
        const form = new FormData();
        form.append('file', selectedFile);
        form.append('preview', 'false');
        form.append('strategy', strategy);
        form.append('mapping_json', mappingJson(fileHeaders, mapping));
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

  const selectedWorldbook = namedDraftCards(selectedDraftCards(drafts, selectedKeys));
  const canCommit = source === 'file'
    ? Boolean(selectedFile && !loading && drafts.length > 0)
    : source === 'worldbook'
      ? Boolean(!loading && selectedWorldbook.length > 0)
      : Boolean(!loading && drafts.length > 0);

  function fieldLabel(field: string) {
    const key = FIELD_LABEL_KEYS[field];
    return key ? t(key) : field;
  }

  return (
    <Modal
      open={Boolean(source)}
      onCancel={() => { resetFileState(); setDrafts([]); setSelectedKeys([]); setError(''); onClose(); }}
      title={title}
      width={760}
      okButtonProps={{ disabled: !canCommit, loading: committing }}
      onOk={() => void handleConfirm()}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 12, flexWrap: 'wrap' }}>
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
          <Button size="small" loading={loading} onClick={() => setPreviewNonce((value) => value + 1)}>{t('workbench_import_refresh_preview')}</Button>
        )}
      </div>
      {error ? <p style={{ color: '#cf1322' }}>{error}</p> : null}
      {loading ? <div style={{ padding: 20, textAlign: 'center' }}><Spin /></div> : null}
      {source === 'file' && selectedFile && fileHeaders.length ? (
        <p style={{ fontSize: 12, marginBottom: 8 }}>{fillTemplate(t('workbench_import_file_summary'), { name: selectedFile.name, rows: totalRows, headers: fileHeaders.join(', ') })}</p>
      ) : null}
      {source === 'file' && selectedFile && fileHeaders.length ? (
        <div style={{ marginBottom: 12 }}>
          <div style={{ fontSize: 12, marginBottom: 6 }}>{t('workbench_import_column_mapping')}</div>
          <div style={{ display: 'grid', gap: 6, maxHeight: 180, overflowY: 'auto' }}>
            {fileHeaders.map((header) => {
              const used = usedImportFields(mapping, header);
              return (
                <div key={header} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span style={{ flex: 1, fontSize: 12, overflow: 'hidden', textOverflow: 'ellipsis' }} title={header}>{header}</span>
                  <Select
                    size="small"
                    style={{ width: 220 }}
                    value={mapping[header] || ''}
                    onChange={(value) => void handleMappingChange(header, value)}
                    options={[
                      { value: '', label: t('workbench_import_column_skip') },
                      ...supportedFields.map((field) => ({
                        value: field,
                        label: fieldLabel(field),
                        disabled: used.has(field),
                      })),
                    ]}
                  />
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
      {source === 'file' && skippedNoName > 0 ? (
        <p style={{ fontSize: 12, color: '#d48806', marginBottom: 8 }}>
          {fillTemplate(t('workbench_import_skipped_no_name'), { count: skippedNoName })}
          {' '}
          {t('workbench_import_map_name_hint')}
        </p>
      ) : null}
      {source === 'worldbook' && !loading && drafts.length ? (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
          <span style={{ fontSize: 12 }}>{fillTemplate(t('workbench_import_selected_count'), { count: selectedWorldbook.length, total: drafts.length })}</span>
          <Button size="small" onClick={() => setSelectedKeys(allDraftKeys(drafts))}>{t('workbench_import_select_all')}</Button>
          <Button size="small" onClick={() => setSelectedKeys([])}>{t('workbench_import_select_none')}</Button>
        </div>
      ) : null}
      {source === 'worldbook' && !loading ? (
        <p style={{ fontSize: 12, opacity: 0.75, marginBottom: 8 }}>{t('workbench_import_worldbook_hint')}</p>
      ) : null}
      {!loading && skippedExisting.length ? (
        <p style={{ fontSize: 12, opacity: 0.75 }}>{fillTemplate(t('workbench_import_skipped_existing'), { names: skippedExisting.join(', ') })}</p>
      ) : null}
      {!loading && nonCharacterSelected > 0 ? (
        <p style={{ fontSize: 12, opacity: 0.75 }}>{fillTemplate(t('lexicon_to_characters_non_character'), { count: nonCharacterSelected })}</p>
      ) : null}
      {!loading && drafts.length ? (
        <ul style={{ maxHeight: 360, overflowY: 'auto', listStyle: 'none', padding: 0, margin: 0, display: 'grid', gap: 6 }}>
          {drafts.map((card, idx) => {
            const key = draftKey(card, idx);
            const checked = selectedKeys.includes(key);
            if (source === 'worldbook') {
              return (
                <li key={key} style={{ padding: '8px 10px', borderRadius: 6, background: 'rgba(0,0,0,0.03)', fontSize: 12 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 6 }}>
                    <Checkbox
                      checked={checked}
                      onChange={(event) => {
                        setSelectedKeys((current) => event.target.checked
                          ? [...current, key]
                          : current.filter((item) => item !== key));
                      }}
                    >
                      {String(card.name ?? '') || t('workbench_unnamed')}
                    </Checkbox>
                    {card.name_translation ? <Tag>{String(card.name_translation)}</Tag> : null}
                  </div>
                  <div style={{ display: 'grid', gap: 6 }}>
                    {WORLDBOOK_EDIT_FIELDS.map((field) => (
                      <label key={field} style={{ display: 'grid', gap: 2 }}>
                        <span style={{ opacity: 0.7 }}>{fieldLabel(field)}</span>
                        {field === 'identity' || field === 'personality' || field === 'speech_style' || field === 'relationship_notes' || field === 'prompt_notes' ? (
                          <Input.TextArea
                            size="small"
                            autoSize={{ minRows: 1, maxRows: 3 }}
                            value={cardFieldText(card, field)}
                            onChange={(event) => {
                              const value = event.target.value;
                              setDrafts((current) => current.map((item, itemIndex) => itemIndex === idx ? applyCardField(item, field, value) : item));
                            }}
                          />
                        ) : (
                          <Input
                            size="small"
                            value={cardFieldText(card, field)}
                            onChange={(event) => {
                              const value = event.target.value;
                              setDrafts((current) => current.map((item, itemIndex) => itemIndex === idx ? applyCardField(item, field, value) : item));
                            }}
                          />
                        )}
                      </label>
                    ))}
                  </div>
                </li>
              );
            }
            return (
              <li key={key} style={{ padding: '6px 10px', borderRadius: 6, background: 'rgba(0,0,0,0.03)', fontSize: 12 }}>
                <strong>{String(card.name ?? '')}</strong>
                {card.name_translation ? <Tag style={{ marginLeft: 6 }}>{String(card.name_translation)}</Tag> : null}
                {card.identity ? <span style={{ marginLeft: 6 }}>{String(card.identity)}</span> : null}
                {card.faction ? <Tag style={{ marginLeft: 6 }}>{String(card.faction)}</Tag> : null}
              </li>
            );
          })}
        </ul>
      ) : !loading && !error ? <p style={{ opacity: 0.7 }}>{t('workbench_import_empty')}</p> : null}
    </Modal>
  );
}
