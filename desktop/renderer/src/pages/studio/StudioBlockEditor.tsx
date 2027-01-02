/**
 * Ren'Py 创作工作台 — 零代码「积木编剧」卡片编辑器（StudioBlockEditor）。
 *
 * 将单个剧情段落（label）拆成直觉化积木卡片：
 * 角色对白、切换背景、显示/隐藏立绘、播放/停止配乐、玩家分支选项、跳转/调用、停顿、结局，
 * 遇到复杂手写逻辑自动折叠为「进阶代码块」无损保留，保证双向同步绝不丢代码。
 */

import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Button, Input, Segmented, Select, Tag, Tooltip } from 'antd';
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Code2,
  Copy,
  CornerDownRight,
  Flag,
  GitBranch,
  Image as ImageIcon,
  MessageSquareText,
  Music,
  Pause,
  Plus,
  Sparkles,
  Trash2,
  User,
  VolumeX,
} from 'lucide-react';

import { studioAssetUrl } from '../../api';
import { useT } from '../../i18n';
import { createDefaultBlock, makeBlockId, type StudioBlock, type StudioMenuChoice } from './studioBlocks.mjs';
import { resolveImageAsset } from './studioView.mjs';
import type { StudioAssets, StudioCharacter } from '../../types';

const { TextArea } = Input;

/** 允许用户清空输入再重新键入而不触发空值删除整张积木卡。 */
function NonEmptyInput(props: {
  value: string;
  onCommit: (next: string) => void;
}) {
  const { value, onCommit } = props;
  const [draft, setDraft] = useState(value);
  useEffect(() => {
    setDraft(value);
  }, [value]);
  return (
    <Input
      size="small"
      value={draft}
      onChange={(e) => {
        const next = e.target.value;
        setDraft(next);
        if (next.trim()) onCommit(next);
      }}
      onBlur={() => {
        if (!draft.trim()) setDraft(value);
      }}
    />
  );
}

function NonEmptyRawArea(props: {
  value: string;
  onCommit: (next: string) => void;
}) {
  const { value, onCommit } = props;
  const [draft, setDraft] = useState(value);
  useEffect(() => {
    setDraft(value);
  }, [value]);
  return (
    <TextArea
      className="rb-studio-raw-area"
      autoSize={{ minRows: 2, maxRows: 8 }}
      value={draft}
      onChange={(e) => {
        const next = e.target.value;
        setDraft(next);
        if (next.trim()) onCommit(next);
      }}
      onBlur={() => {
        if (!draft.trim()) setDraft(value);
      }}
    />
  );
}

export function StudioBlockEditor(props: {
  sceneId: string;
  scriptPath: string;
  blocks: StudioBlock[];
  activeIndex: number;
  characters: StudioCharacter[];
  assets: StudioAssets;
  allNodeIds: string[];
  onSelectIndex: (index: number) => void;
  onChangeBlocks: (nextBlocks: StudioBlock[], nextActiveIndex?: number) => void;
  onBackToBlueprint: () => void;
}) {
  const {
    sceneId,
    scriptPath,
    blocks,
    activeIndex,
    characters,
    assets,
    allNodeIds,
    onSelectIndex,
    onChangeBlocks,
    onBackToBlueprint,
  } = props;
  const t = useT();
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});

  const transitionOptions = useMemo(() => [
    { label: t('studio_blk_trans_fade'), value: 'fade' },
    { label: t('studio_blk_trans_dissolve'), value: 'dissolve' },
    { label: t('studio_blk_trans_none'), value: '' },
  ], [t]);

  const imageOptions = assets.images.map((img) => ({
    label: img.tag ? `${img.name} (${img.tag})` : img.name,
    value: img.tag || img.name.replace(/\.[^.]+$/, ''),
    path: img.path,
  }));
  const audioOptions = assets.audio.map((a) => ({
    label: a.name,
    value: a.path,
  }));
  const speakerOptions = [
    { label: t('studio_blk_narrator'), value: '' },
    ...characters.map((ch) => ({ label: `${ch.name} (${ch.var})`, value: ch.var })),
  ];
  const nodeOptions = allNodeIds.map((id) => ({ label: id, value: id }));

  const updateBlock = (index: number, patch: Partial<StudioBlock>) => {
    const next = blocks.map((blk, i) => (i === index ? ({ ...blk, ...patch } as StudioBlock) : blk));
    onChangeBlocks(next, index);
  };

  const moveBlock = (index: number, delta: -1 | 1) => {
    const target = index + delta;
    if (target < 0 || target >= blocks.length) return;
    const next = [...blocks];
    const [moved] = next.splice(index, 1);
    next.splice(target, 0, moved);
    onChangeBlocks(next, target);
  };

  const duplicateBlock = (index: number) => {
    const original = blocks[index];
    const clone = JSON.parse(JSON.stringify(original)) as StudioBlock;
    clone.id = makeBlockId(clone.type);
    const next = [...blocks];
    next.splice(index + 1, 0, clone);
    onChangeBlocks(next, index + 1);
  };

  const removeBlock = (index: number) => {
    const next = blocks.filter((_, i) => i !== index);
    onChangeBlocks(next, Math.max(0, Math.min(index, next.length - 1)));
  };

  const appendBlock = (type: StudioBlock['type']) => {
    const defaults: Record<string, string> = {};
    if (type === 'dialogue') {
      defaults.speaker = characters[0]?.var || '';
      defaults.text = '';
    } else if (type === 'scene') {
      const bg = assets.images.find((i) => i.tag?.startsWith('bg')) ?? assets.images[0];
      defaults.tag = bg?.tag || 'black';
    } else if (type === 'show') {
      const sp = assets.images.find((i) => i.tag && !i.tag.startsWith('bg'));
      defaults.tag = sp?.tag || characters[0]?.image || characters[0]?.var || 'character';
    } else if (type === 'music') {
      defaults.path = assets.audio[0]?.path || 'audio/bgm.ogg';
    } else if (type === 'jump' || type === 'call') {
      defaults.target = allNodeIds.find((id) => id !== sceneId) || allNodeIds[0] || 'start';
    }
    const created = createDefaultBlock(type, defaults);
    const insertAt = blocks.length === 0 ? 0 : Math.min(blocks.length, Math.max(0, activeIndex + 1));
    const next = [...blocks];
    next.splice(insertAt, 0, created);
    onChangeBlocks(next, insertAt);
  };

  const charColorMap = new Map(characters.map((c) => [c.var, c.color || 'var(--rb-accent)']));

  const renderImageOption = (option: { label?: ReactNode; value?: string | number; data?: { path?: string } }) => {
    const imgPath = option.data?.path;
    const showThumb = Boolean(imgPath) && !brokenImages[imgPath!];
    return (
      <span className="rb-studio-blk-opt">
        {showThumb ? (
          <img
            className="rb-studio-blk-opt-thumb"
            src={studioAssetUrl(imgPath!)}
            alt=""
            onError={() => setBrokenImages((prev) => ({ ...prev, [imgPath!]: true }))}
          />
        ) : null}
        <span>{option.label}</span>
      </span>
    );
  };

  return (
    <div className="rb-studio-blocks-shell">
      <div className="rb-studio-blocks-head">
        <div className="rb-studio-editor-file">
          <Button size="small" icon={<ArrowLeft size={13} />} onClick={onBackToBlueprint}>
            {t('studio_blk_back_blueprint')}
          </Button>
          <Tag color="blue" style={{ marginInlineEnd: 0 }}>
            {sceneId}
          </Tag>
          <span className="rb-studio-cursor-meta">game/{scriptPath}</span>
        </div>
      </div>

      {/* 小白说明条：说明积木播放顺序与右侧实时舞台联动 */}
      <div className="rb-studio-guide-bar">
        <div className="rb-studio-guide-copy">
          <span>{t('studio_blk_guide_intro')}</span>
          {assets.images.length === 0 ? (
            <span className="rb-studio-guide-steps">{t('studio_blk_no_assets_tip')}</span>
          ) : characters.length === 0 ? (
            <span className="rb-studio-guide-steps">{t('studio_blk_no_chars_tip')}</span>
          ) : null}
        </div>
      </div>

      <div className="rb-studio-blocks-scroll">
        {blocks.length === 0 ? (
          <div className="rb-studio-editor-placeholder">
            {t('studio_blk_empty_scene')}
          </div>
        ) : (
          blocks.map((block, index) => {
            const active = index === activeIndex;
            const speakerColor = block.type === 'dialogue' && block.speaker
              ? charColorMap.get(block.speaker) || 'var(--rb-accent)'
              : 'var(--rb-text-tertiary)';

            const effectiveSpeakerOptions = block.type === 'dialogue'
              && block.speaker
              && !speakerOptions.some((o) => o.value === block.speaker)
              ? [...speakerOptions, { label: block.speaker, value: block.speaker }]
              : speakerOptions;

            const effectiveTransitions = block.type === 'scene'
              && block.transition
              && !transitionOptions.some((o) => o.value === block.transition)
              ? [...transitionOptions, { label: block.transition, value: block.transition }]
              : transitionOptions;

            const matchedImg = block.type === 'scene' || block.type === 'show'
              ? resolveImageAsset(block.tag, assets.images)
              : null;
            const showMatchedThumb = Boolean(matchedImg?.path) && !brokenImages[matchedImg!.path];

            return (
              <article
                key={block.id}
                className="rb-studio-blk-card"
                data-type={block.type}
                data-active={active ? 'true' : 'false'}
                onClick={() => onSelectIndex(index)}
              >
                <header className="rb-studio-blk-card-head">
                  <div className="rb-studio-blk-title">
                    <span className="rb-studio-blk-index">#{index + 1}</span>
                    {block.type === 'dialogue' ? <MessageSquareText size={13} /> : null}
                    {block.type === 'scene' ? <ImageIcon size={13} /> : null}
                    {block.type === 'show' || block.type === 'hide' ? <User size={13} /> : null}
                    {block.type === 'music' ? <Music size={13} /> : null}
                    {block.type === 'stop_music' ? <VolumeX size={13} /> : null}
                    {block.type === 'menu' ? <GitBranch size={13} /> : null}
                    {block.type === 'jump' || block.type === 'call' ? <CornerDownRight size={13} /> : null}
                    {block.type === 'pause' ? <Pause size={13} /> : null}
                    {block.type === 'return' ? <Flag size={13} /> : null}
                    {block.type === 'raw' ? <Code2 size={13} /> : null}
                    <span>
                      {block.type === 'dialogue'
                        ? t('studio_blk_dialogue_label')
                        : block.type === 'scene'
                          ? t('studio_blk_scene_label')
                          : block.type === 'show'
                            ? t('studio_blk_show_label')
                            : block.type === 'hide'
                              ? t('studio_blk_hide_label')
                              : block.type === 'music'
                                ? t('studio_blk_music_label')
                                : block.type === 'stop_music'
                                  ? t('studio_blk_stop_music_label')
                                  : block.type === 'menu'
                                    ? t('studio_blk_menu_label')
                                    : block.type === 'jump'
                                      ? t('studio_blk_jump_label')
                                      : block.type === 'call'
                                        ? t('studio_blk_call_label')
                                        : block.type === 'pause'
                                          ? t('studio_blk_pause_label')
                                          : block.type === 'return'
                                            ? t('studio_blk_return_label')
                                            : t('studio_blk_raw_label')}
                    </span>
                  </div>
                  <div className="rb-studio-blk-actions" onClick={(e) => e.stopPropagation()}>
                    <Tooltip title={t('studio_blk_move_up')}>
                      <Button size="small" type="text" icon={<ArrowUp size={13} />} disabled={index === 0} onClick={() => moveBlock(index, -1)} />
                    </Tooltip>
                    <Tooltip title={t('studio_blk_move_down')}>
                      <Button size="small" type="text" icon={<ArrowDown size={13} />} disabled={index === blocks.length - 1} onClick={() => moveBlock(index, 1)} />
                    </Tooltip>
                    <Tooltip title={t('studio_blk_duplicate')}>
                      <Button size="small" type="text" icon={<Copy size={13} />} onClick={() => duplicateBlock(index)} />
                    </Tooltip>
                    <Tooltip title={t('studio_delete')}>
                      <Button size="small" type="text" danger icon={<Trash2 size={13} />} onClick={() => removeBlock(index)} />
                    </Tooltip>
                  </div>
                </header>

                <div className="rb-studio-blk-body">
                  {block.type === 'dialogue' ? (
                    <div className="rb-studio-blk-dialogue">
                      <div className="rb-studio-field-row">
                        <span
                          className="rb-studio-char-swatch"
                          style={{ background: speakerColor }}
                        />
                        <Select
                          size="small"
                          style={{ minWidth: 160 }}
                          value={block.speaker}
                          options={effectiveSpeakerOptions}
                          onChange={(val) => updateBlock(index, { speaker: val })}
                        />
                      </div>
                      <TextArea
                        autoSize={{ minRows: 2, maxRows: 5 }}
                        value={block.text}
                        placeholder={t('studio_blk_dialogue_placeholder')}
                        onFocus={() => onSelectIndex(index)}
                        onChange={(e) => updateBlock(index, { text: e.target.value })}
                      />
                    </div>
                  ) : block.type === 'scene' ? (
                    <div className="rb-studio-blk-inline">
                      {showMatchedThumb ? (
                        <img
                          className="rb-studio-blk-thumb"
                          src={studioAssetUrl(matchedImg!.path)}
                          alt={block.tag}
                          onError={() => setBrokenImages((prev) => ({ ...prev, [matchedImg!.path]: true }))}
                        />
                      ) : null}
                      <Select
                        showSearch
                        size="small"
                        style={{ flex: 1, minWidth: 160 }}
                        value={block.tag || undefined}
                        placeholder={t('studio_blk_select_asset')}
                        options={[{ label: t('studio_blk_bg_black'), value: 'black', path: '' }, ...imageOptions]}
                        optionRender={renderImageOption}
                        onChange={(val) => updateBlock(index, { tag: val })}
                      />
                      <Select
                        size="small"
                        style={{ width: 136 }}
                        value={block.transition}
                        options={effectiveTransitions}
                        onChange={(val) => updateBlock(index, { transition: val })}
                      />
                    </div>
                  ) : block.type === 'show' ? (
                    <div className="rb-studio-blk-inline">
                      {showMatchedThumb ? (
                        <img
                          className="rb-studio-blk-thumb"
                          src={studioAssetUrl(matchedImg!.path)}
                          alt={block.tag}
                          onError={() => setBrokenImages((prev) => ({ ...prev, [matchedImg!.path]: true }))}
                        />
                      ) : null}
                      <Select
                        showSearch
                        size="small"
                        style={{ flex: 1, minWidth: 140 }}
                        value={block.tag || undefined}
                        placeholder={t('studio_blk_select_asset')}
                        options={imageOptions}
                        optionRender={renderImageOption}
                        onChange={(val) => updateBlock(index, { tag: val })}
                      />
                      <Segmented
                        size="small"
                        value={['', 'left', 'center', 'right'].includes(block.position) ? block.position : ''}
                        onChange={(val) => updateBlock(index, { position: String(val) })}
                        options={[
                          { label: '—', value: '' },
                          { label: t('studio_stage_pos_left'), value: 'left' },
                          { label: t('studio_stage_pos_center'), value: 'center' },
                          { label: t('studio_stage_pos_right'), value: 'right' },
                        ]}
                      />
                    </div>
                  ) : block.type === 'hide' ? (
                    <NonEmptyInput
                      value={block.tag}
                      onCommit={(tag) => updateBlock(index, { tag })}
                    />
                  ) : block.type === 'music' ? (
                    <div className="rb-studio-blk-inline">
                      <Select
                        showSearch
                        size="small"
                        style={{ flex: 1, minWidth: 180 }}
                        value={block.path || undefined}
                        placeholder={t('studio_blk_select_asset')}
                        options={audioOptions}
                        onChange={(val) => updateBlock(index, { path: val })}
                      />
                      <span className="rb-studio-blk-mini-label">{t('studio_blk_fadein_label')}</span>
                      <Input
                        size="small"
                        style={{ width: 84 }}
                        value={block.fadein}
                        suffix="s"
                        onChange={(e) => updateBlock(index, { fadein: e.target.value })}
                      />
                    </div>
                  ) : block.type === 'stop_music' ? (
                    <div className="rb-studio-blk-inline">
                      <span className="rb-studio-blk-mini-label">{t('studio_blk_fadeout_label')}</span>
                      <Input
                        size="small"
                        style={{ width: 100 }}
                        value={block.fadeout}
                        suffix="s"
                        onChange={(e) => updateBlock(index, { fadeout: e.target.value })}
                      />
                    </div>
                  ) : block.type === 'menu' ? (
                    <div className="rb-studio-blk-choices">
                      {block.choices.map((ch, chIdx) => {
                        const patchChoice = (patch: Partial<StudioMenuChoice>) => {
                          const nextChoices = block.choices.map((item, k) =>
                            k === chIdx ? { ...item, ...patch } : item,
                          );
                          updateBlock(index, { choices: nextChoices });
                        };
                        return (
                          <div key={ch.id} className="rb-studio-blk-choice-row">
                            <Input
                              size="small"
                              style={{ flex: '1 1 160px' }}
                              value={ch.text}
                              placeholder={t('studio_blk_choice_text')}
                              onChange={(e) => patchChoice({ text: e.target.value })}
                            />
                            <Select
                              size="small"
                              style={{ width: 112 }}
                              value={ch.action}
                              options={[
                                { label: t('studio_blk_choice_action_jump'), value: 'jump' },
                                { label: t('studio_blk_choice_action_say'), value: 'say' },
                                { label: t('studio_blk_choice_action_call'), value: 'call' },
                                { label: t('studio_blk_choice_action_return'), value: 'return' },
                                ...(ch.action === 'raw' ? [{ label: t('studio_blk_choice_action_raw'), value: 'raw' }] : []),
                              ]}
                              onChange={(val) => patchChoice({ action: val })}
                            />
                            {ch.action === 'jump' || ch.action === 'call' ? (
                              <Select
                                showSearch
                                size="small"
                                style={{ flex: '1 1 130px' }}
                                value={ch.target || undefined}
                                placeholder={t('studio_blk_select_target')}
                                options={nodeOptions}
                                onChange={(val) => patchChoice({ target: val })}
                              />
                            ) : ch.action === 'say' ? (
                              <Input
                                size="small"
                                style={{ flex: '1 1 150px' }}
                                value={ch.replyText}
                                placeholder={t('studio_blk_choice_reply_placeholder')}
                                onChange={(e) => patchChoice({ replyText: e.target.value })}
                              />
                            ) : null}
                            <Button
                              size="small"
                              type="text"
                              danger
                              disabled={block.choices.length <= 1}
                              icon={<Trash2 size={12} />}
                              onClick={() => {
                                const nextChoices = block.choices.filter((_, k) => k !== chIdx);
                                updateBlock(index, { choices: nextChoices });
                              }}
                            />
                          </div>
                        );
                      })}
                      <div>
                        <Button
                          size="small"
                          type="dashed"
                          icon={<Plus size={12} />}
                          onClick={() => {
                            const nextChoices: StudioMenuChoice[] = [
                              ...block.choices,
                              {
                                id: makeBlockId('ch'),
                                text: `选项 ${block.choices.length + 1}`,
                                action: 'say',
                                target: '',
                                replyText: '',
                                rawLines: [],
                              },
                            ];
                            updateBlock(index, { choices: nextChoices });
                          }}
                        >
                          {t('studio_blk_add_choice')}
                        </Button>
                      </div>
                    </div>
                  ) : block.type === 'jump' || block.type === 'call' ? (
                    <Select
                      showSearch
                      size="small"
                      style={{ width: '100%', maxWidth: 280 }}
                      value={block.target || undefined}
                      placeholder={t('studio_blk_select_target')}
                      options={nodeOptions}
                      onChange={(val) => updateBlock(index, { target: val })}
                    />
                  ) : block.type === 'pause' ? (
                    <div className="rb-studio-blk-inline">
                      <span className="rb-studio-blk-mini-label">{t('studio_blk_pause_hint')}</span>
                      <Input
                        size="small"
                        style={{ width: 100 }}
                        value={block.duration}
                        suffix="s"
                        onChange={(e) => updateBlock(index, { duration: e.target.value })}
                      />
                    </div>
                  ) : block.type === 'return' ? (
                    <span className="rb-studio-cursor-meta">{t('studio_blk_return_desc')}</span>
                  ) : (
                    <NonEmptyRawArea
                      value={block.code}
                      onCommit={(code) => updateBlock(index, { code })}
                    />
                  )}
                </div>
              </article>
            );
          })
        )}
      </div>

      {/* 底部小白快速添加积木栏 */}
      <div className="rb-studio-blk-addbar">
        <span className="rb-studio-blk-addbar-label">{t('studio_blk_add_bar_label')}</span>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('dialogue')}>
          <MessageSquareText size={12} /> <span>+ {t('studio_blk_add_dialogue')}</span>
        </button>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('scene')}>
          <ImageIcon size={12} /> <span>+ {t('studio_blk_add_scene')}</span>
        </button>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('show')}>
          <Sparkles size={12} /> <span>+ {t('studio_blk_add_show')}</span>
        </button>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('music')}>
          <Music size={12} /> <span>+ {t('studio_blk_add_music')}</span>
        </button>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('menu')}>
          <GitBranch size={12} /> <span>+ {t('studio_blk_add_menu')}</span>
        </button>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('jump')}>
          <CornerDownRight size={12} /> <span>+ {t('studio_blk_add_jump')}</span>
        </button>
        <button type="button" className="rb-studio-snippet-btn" onClick={() => appendBlock('return')}>
          <Flag size={12} /> <span>+ {t('studio_blk_add_return')}</span>
        </button>
      </div>
    </div>
  );
}
