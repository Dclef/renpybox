/**
 * Ren'Py 创作工作台右侧「实时互动舞台预览」面板：
 * 1. 使用创作工程独立素材接口 `studioAssetUrl`（不与汉化项目串用）
 * 2. 支持积木模式下「上一步 / 下一步」翻页试看演出节奏
 * 3. 支持点击「居左 / 居中 / 居右」直接调整当前立绘站位（积木模式原地改卡片，代码模式插入语句）
 */

import { useEffect, useState } from 'react';
import { ChevronLeft, ChevronRight, Eye, EyeOff, Layers, Music, Sparkles, User } from 'lucide-react';
import { Button, Tag, Tooltip } from 'antd';

import { studioAssetUrl } from '../../api';
import { useT, type TextKey } from '../../i18n';
import type { StagePreviewState } from './studioView.mjs';

function formatText(template: string, vars: Record<string, string | number>): string {
  return Object.entries(vars).reduce(
    (acc, [key, value]) => acc.replaceAll(`{${key}}`, String(value)),
    template,
  );
}

export function StagePreviewPanel(props: {
  stage: StagePreviewState;
  defaultSpriteTag: string;
  stepInfo?: { current: number; total: number; onPrev: () => void; onNext: () => void } | null;
  onQuickPosition?: (position: 'left' | 'center' | 'right', spriteTag: string) => void;
  onInsertSnippet: (snippet: string) => void;
}) {
  const { stage, defaultSpriteTag, stepInfo, onQuickPosition, onInsertSnippet } = props;
  const t = useT();
  const tf = (key: TextKey, vars: Record<string, string | number>) => formatText(t(key), vars);
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setBrokenImages({});
  }, [stage.background?.imagePath]);

  const activeSpriteTag = stage.sprites.at(-1)?.tag || defaultSpriteTag || 'character';
  const activeBaseTag = stage.sprites.at(-1)?.baseTag || activeSpriteTag.split(/\s+/)[0] || 'character';

  const bgStyle = stage.background?.color
    ? { background: stage.background.color }
    : undefined;

  const moveSprite = (pos: 'left' | 'center' | 'right') => {
    if (onQuickPosition) {
      onQuickPosition(pos, activeSpriteTag);
    } else {
      onInsertSnippet(`show ${activeSpriteTag} at ${pos}`);
    }
  };

  return (
    <aside className="rb-studio-stage-panel" aria-label={t('studio_stage_title')}>
      <div className="rb-studio-stage-head">
        <div className="rb-studio-stage-head-title">
          <Eye size={14} />
          <span>{t('studio_stage_title')}</span>
        </div>
        {stage.activeLabel ? (
          <Tag color="blue" style={{ marginInlineEnd: 0 }}>
            {stage.activeLabel}
          </Tag>
        ) : null}
      </div>

      <div className="rb-studio-stage-body">
        {/* 16:9 实时舞台视口 */}
        <div className="rb-studio-stage-viewport" style={bgStyle}>
          {stage.background?.imagePath && !brokenImages[stage.background.imagePath] ? (
            <img
              className="rb-studio-stage-bg"
              src={studioAssetUrl(stage.background.imagePath)}
              alt={stage.background.tag}
              onError={() => {
                const path = stage.background?.imagePath;
                if (path) setBrokenImages((prev) => ({ ...prev, [path]: true }));
              }}
            />
          ) : null}

          <div className="rb-studio-stage-hud">
            <span className="rb-studio-stage-chip">
              <Layers size={11} />
              <span>{stage.background ? stage.background.tag : t('studio_stage_no_bg')}</span>
            </span>
            {stage.music ? (
              <span className="rb-studio-stage-chip" title={stage.music}>
                <Music size={11} />
                <span>{stage.music.split('/').at(-1)}</span>
              </span>
            ) : null}
          </div>

          <div className="rb-studio-stage-sprites">
            {stage.sprites.map((sp) => (
              <div
                key={sp.baseTag}
                className="rb-studio-stage-sprite"
                data-pos={sp.position}
              >
                {sp.imagePath && !brokenImages[sp.imagePath] ? (
                  <img
                    className="rb-studio-stage-sprite-img"
                    src={studioAssetUrl(sp.imagePath)}
                    alt={sp.tag}
                    onError={() => {
                      const path = sp.imagePath;
                      if (path) setBrokenImages((prev) => ({ ...prev, [path]: true }));
                    }}
                  />
                ) : (
                  <div className="rb-studio-stage-sprite-placeholder">
                    <User size={18} />
                    <span>{sp.tag}</span>
                  </div>
                )}
              </div>
            ))}
          </div>

          {stage.choices.length > 0 ? (
            <div className="rb-studio-stage-choices">
              {stage.choices.slice(0, 4).map((choice, idx) => (
                <div key={`${idx}:${choice}`} className="rb-studio-stage-choice-btn">
                  {choice}
                </div>
              ))}
            </div>
          ) : null}

          <div className="rb-studio-stage-textbox">
            {stage.dialogue?.speakerName ? (
              <div
                className="rb-studio-stage-speaker"
                style={{ color: stage.dialogue.speakerColor || '#93c5fd' }}
              >
                {stage.dialogue.speakerName}
              </div>
            ) : null}
            <div className="rb-studio-stage-text">
              {stage.dialogue?.text ? (
                stage.dialogue.text
              ) : (
                <span className="rb-studio-stage-hint">{t('studio_stage_empty_dialogue')}</span>
              )}
            </div>
          </div>
        </div>

        {/* 翻页步进预览条 */}
        {stepInfo && stepInfo.total > 0 ? (
          <div className="rb-studio-stage-stepper">
            <Button
              size="small"
              icon={<ChevronLeft size={13} />}
              disabled={stepInfo.current <= 1}
              onClick={stepInfo.onPrev}
            >
              {t('studio_stage_prev')}
            </Button>
            <span className="rb-studio-cursor-meta">
              {tf('studio_stage_step', { current: stepInfo.current, total: stepInfo.total })}
            </span>
            <Button
              size="small"
              icon={<ChevronRight size={13} />}
              disabled={stepInfo.current >= stepInfo.total}
              onClick={stepInfo.onNext}
            >
              {t('studio_stage_next')}
            </Button>
          </div>
        ) : null}

        {/* 快速立绘站位调度 */}
        <div className="rb-studio-stage-meta">
          <div className="rb-studio-stage-section-label">
            <span>{t('studio_stage_quick_stage')}</span>
            {stage.transition ? (
              <span className="rb-studio-stage-trans">with {stage.transition}</span>
            ) : null}
          </div>
          <div className="rb-studio-stage-controls">
            <Tooltip title={t('studio_stage_reposition_hint')}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => moveSprite('left')}
              >
                {t('studio_stage_pos_left')}
              </button>
            </Tooltip>
            <Tooltip title={t('studio_stage_reposition_hint')}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => moveSprite('center')}
              >
                {t('studio_stage_pos_center')}
              </button>
            </Tooltip>
            <Tooltip title={t('studio_stage_reposition_hint')}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => moveSprite('right')}
              >
                {t('studio_stage_pos_right')}
              </button>
            </Tooltip>
            <Tooltip title={`hide ${activeBaseTag}`}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => onInsertSnippet(`hide ${activeBaseTag}`)}
              >
                <EyeOff size={12} />
                <span>{t('studio_stage_hide')}</span>
              </button>
            </Tooltip>
            <Tooltip title="with dissolve">
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => onInsertSnippet('with dissolve')}
              >
                <Sparkles size={12} />
                <span>{t('studio_stage_dissolve')}</span>
              </button>
            </Tooltip>
          </div>

          {stage.sprites.length > 0 ? (
            <div className="rb-studio-stage-roster">
              {stage.sprites.map((sp) => (
                <Tag key={sp.baseTag} style={{ marginInlineEnd: 0 }}>
                  {sp.tag} · {sp.position}
                </Tag>
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </aside>
  );
}
