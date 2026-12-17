import { useEffect, useRef, useState } from 'react';
import { estimateGlossaryCandidates, type GlossaryEstimateResult } from '../api';
import { fillTemplate } from '../glossaryView.mjs';
import { Dialog } from '../ui';
import { checkpointScanRequestBody, hasCheckpointResumeCapability, isCheckpointScanPath } from '../glossaryView.mjs';
import type { TextKey } from '../i18n';

type T = (key: TextKey) => string;
type ScanMode = 'resume' | 'restart';

export function ExtractionResumeOptions({ supported, mode, onChange, t }: {
  supported: boolean; mode: ScanMode; onChange: (mode: ScanMode) => void; t: T;
}) {
  if (!supported) return null;
  return (
    <fieldset className="rb-extraction-resume-options" data-testid="extraction-resume-options">
      <legend>{t('lexicon_checkpoint_mode')}</legend>
      <label><input type="radio" name="checkpoint-scan-mode" value="resume" checked={mode === 'resume'} onChange={() => onChange('resume')} /> {t('lexicon_checkpoint_continue')}</label>
      <p className="rb-agent-feedback-note">{t('lexicon_checkpoint_continue_note')}</p>
      <label><input type="radio" name="checkpoint-scan-mode" value="restart" checked={mode === 'restart'} onChange={() => onChange('restart')} /> {t('lexicon_checkpoint_restart')}</label>
      <p className="rb-agent-feedback-note">{t('lexicon_checkpoint_restart_note')}</p>
    </fieldset>
  );
}

/** Capability/mode hooks live here, never in GlossaryPage or DataSheet. */
export function ExtractionScanDialog({ path, body, title, message, projectKey, loadCapabilities, onConfirm, onCancel, t }: {
  path: string; body: Record<string, unknown>; title: string; message: string; projectKey: string;
  loadCapabilities: (signal: AbortSignal) => Promise<unknown>;
  onConfirm: (body: Record<string, unknown>) => void; onCancel: () => void; t: T;
}) {
  const owner = useRef(projectKey);
  const [mode, setMode] = useState<ScanMode>('resume');
  const [capabilities, setCapabilities] = useState<unknown>(null);
  const [checking, setChecking] = useState(isCheckpointScanPath(path));
  const [estimate, setEstimate] = useState<GlossaryEstimateResult | null>(null);
  const [estimating, setEstimating] = useState(false);

  useEffect(() => {
    if (owner.current !== projectKey) return;
    if (!isCheckpointScanPath(path)) { setChecking(false); return; }
    let alive = true;
    const controller = new AbortController();
    setChecking(true);
    const settle = (response: unknown) => {
      if (!alive) return;
      alive = false;
      setCapabilities(response);
      setChecking(false);
    };
    const timer = window.setTimeout(() => { settle(null); controller.abort(); }, 3000);
    void loadCapabilities(controller.signal).then(settle, () => settle(null)).finally(() => window.clearTimeout(timer));
    return () => { alive = false; window.clearTimeout(timer); controller.abort(); };
  }, [path, projectKey, loadCapabilities]);

  useEffect(() => {
    if (owner.current !== projectKey || !isCheckpointScanPath(path)) return;
    let alive = true;
    setEstimating(true);
    const reqBody = { ...body, resume: mode === 'resume', force: mode === 'restart' };
    void estimateGlossaryCandidates(reqBody)
      .then((res) => { if (alive) setEstimate(res); })
      .catch(() => { if (alive) setEstimate(null); })
      .finally(() => { if (alive) setEstimating(false); });
    return () => { alive = false; };
  }, [path, projectKey, mode]);

  useEffect(() => {
    if (owner.current !== projectKey) onCancel();
  }, [projectKey, onCancel]);

  if (owner.current !== projectKey) return null;
  return (
    <Dialog title={title} onCancel={onCancel} onConfirm={checking ? undefined : () => {
      if (owner.current === projectKey) onConfirm(checkpointScanRequestBody(path, body, capabilities, mode));
    }}>
      <p>{message}</p>
      {estimating ? <p className="rb-agent-feedback-note" role="status">{t('lexicon_estimate_loading')}</p> : null}
      {estimate ? (
        <div className="rb-extraction-estimate" data-testid="extraction-estimate-box" style={{ padding: '8px 10px', marginBottom: 10, borderRadius: 6, background: 'rgba(24, 144, 255, 0.08)', fontSize: 12 }}>
          <div>
            {fillTemplate(t('lexicon_estimate_summary'), {
              files: estimate.files_count,
              items: estimate.items_count,
              planned: estimate.planned_chunks,
              reused: estimate.reused_chunks,
              requested: estimate.to_request_chunks,
              tokens: estimate.estimated_input_tokens,
            })}
          </div>
          {estimate.truncated_chunks > 0 ? (
            <div style={{ marginTop: 4, color: '#d46b08' }}>
              {fillTemplate(t('lexicon_estimate_truncated'), { truncated: estimate.truncated_chunks })}
            </div>
          ) : null}
        </div>
      ) : null}
      {checking ? <p className="rb-agent-feedback-note" role="status">{t('lexicon_checkpoint_checking')}</p> : null}
      <ExtractionResumeOptions supported={!checking && hasCheckpointResumeCapability(capabilities)} mode={mode} onChange={setMode} t={t} />
    </Dialog>
  );
}
