/**
 * Ren'Py 创作工作台右侧「实时舞台预览」面板：
 * 跟随光标行号渲染背景、立绘位置（左/中/右）、BGM 标记、分支按钮与对白框，
 * 并提供一键插入立绘调度与转场指令的快捷工具条。
 */

import { Eye, EyeOff, Layers, Music, Sparkles, User } from 'lucide-react';
import { Tag, Tooltip } from 'antd';

import { blueprintAssetUrl } from '../../api';
import { useT } from '../../i18n';
import type { StagePreviewState } from '../../studioView.mjs';

export function StagePreviewPanel(props: {
  stage: StagePreviewState;
  defaultSpriteTag: string;
  onInsertSnippet: (snippet: string) => void;
}) {
  const { stage, defaultSpriteTag, onInsertSnippet } = props;
  const t = useT();

  const activeSpriteTag = stage.sprites.at(-1)?.tag || defaultSpriteTag || 'character';
  const activeBaseTag = stage.sprites.at(-1)?.baseTag || activeSpriteTag.split(/\s+/)[0] || 'character';

  const bgStyle = stage.background?.color
    ? { background: stage.background.color }
    : undefined;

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
          {stage.background?.imagePath ? (
            <img
              className="rb-studio-stage-bg"
              src={blueprintAssetUrl(stage.background.imagePath)}
              alt={stage.background.tag}
            />
          ) : null}

          {/* 顶部元信息条 */}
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

          {/* 舞台立绘层（左 / 中 / 右） */}
          <div className="rb-studio-stage-sprites">
            {stage.sprites.map((sp) => (
              <div
                key={sp.baseTag}
                className="rb-studio-stage-sprite"
                data-pos={sp.position}
              >
                {sp.imagePath ? (
                  <img
                    className="rb-studio-stage-sprite-img"
                    src={blueprintAssetUrl(sp.imagePath)}
                    alt={sp.tag}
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

          {/* 分支选项浮层 */}
          {stage.choices.length > 0 ? (
            <div className="rb-studio-stage-choices">
              {stage.choices.slice(0, 4).map((choice, idx) => (
                <div key={`${idx}:${choice}`} className="rb-studio-stage-choice-btn">
                  {choice}
                </div>
              ))}
            </div>
          ) : null}

          {/* 底部经典视觉小说对白框 */}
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

        {/* 舞台状态摘要与快速立绘调度条 */}
        <div className="rb-studio-stage-meta">
          <div className="rb-studio-stage-section-label">
            <span>{t('studio_stage_quick_stage')}</span>
            {stage.transition ? (
              <span className="rb-studio-stage-trans">with {stage.transition}</span>
            ) : null}
          </div>
          <div className="rb-studio-stage-controls">
            <Tooltip title={`show ${activeSpriteTag} at left`}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => onInsertSnippet(`show ${activeSpriteTag} at left`)}
              >
                {t('studio_stage_pos_left')}
              </button>
            </Tooltip>
            <Tooltip title={`show ${activeSpriteTag} at center`}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => onInsertSnippet(`show ${activeSpriteTag} at center`)}
              >
                {t('studio_stage_pos_center')}
              </button>
            </Tooltip>
            <Tooltip title={`show ${activeSpriteTag} at right`}>
              <button
                type="button"
                className="rb-studio-snippet-btn"
                onClick={() => onInsertSnippet(`show ${activeSpriteTag} at right`)}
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
