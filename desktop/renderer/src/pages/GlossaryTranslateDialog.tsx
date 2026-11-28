import { useState } from 'react';
import type { TextKey } from '../i18n';
import { Dialog } from '../ui';

type T = (key: TextKey) => string;

export function GlossaryTranslateOptions({ count, mode, useContext, onChange, t }: {
  count: number;
  mode: 'llm' | 'fast';
  useContext: boolean;
  onChange: (useContext: boolean) => void;
  t: T;
}) {
  const fast = mode === 'fast';
  return (
    <>
      <p>{t('lexicon_translate_dialog_summary').replace('{count}', String(count))}</p>
      <fieldset className="rb-extraction-resume-options" disabled={fast} data-testid="glossary-translate-context">
        <legend>{t('lexicon_translate_context_title')}</legend>
        <label>
          <input type="radio" name="glossary-translate-context" value="on" checked={useContext} disabled={fast} onChange={() => onChange(true)} />
          {t('lexicon_translate_context_on')}
        </label>
        <p className="rb-agent-feedback-note">{t('lexicon_translate_context_on_note')}</p>
        <label>
          <input type="radio" name="glossary-translate-context" value="off" checked={!useContext} disabled={fast} onChange={() => onChange(false)} />
          {t('lexicon_translate_context_off')}
        </label>
        <p className="rb-agent-feedback-note">{t('lexicon_translate_context_off_note')}</p>
      </fieldset>
      {fast ? <p className="rb-agent-feedback-note" data-testid="glossary-translate-fast-note">{t('lexicon_translate_context_fast_note')}</p> : null}
    </>
  );
}

export function GlossaryTranslateDialog({ title, count, mode, onConfirm, onCancel, t }: {
  title: string;
  count: number;
  mode: 'llm' | 'fast';
  onConfirm: (useContext: boolean) => void;
  onCancel: () => void;
  t: T;
}) {
  const fast = mode === 'fast';
  const [useContext, setUseContext] = useState(true);
  return (
    <Dialog title={title} confirmText={t('lexicon_translate_confirm')} onCancel={onCancel} onConfirm={() => onConfirm(fast ? false : useContext)}>
      <GlossaryTranslateOptions count={count} mode={mode} useContext={useContext} onChange={setUseContext} t={t} />
    </Dialog>
  );
}
