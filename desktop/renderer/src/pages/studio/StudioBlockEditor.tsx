/**
 * Ren'Py 创作工作台 — 儿童积木（Scratch / Blockly）风格零代码编剧器（StudioBlockEditor）。
 *
 * 左侧为按颜色分类的积木积木盒（画面 / 对话 / 声音 / 流程），支持点击插入或拖入画布；
 * 右侧顶部为圆顶「帽子积木」（当剧情开始时），下方是带凹凸卡扣、自然语言句式的拼图积木堆：
 * 「分支选项」使用 C 形包裹积木呈现缩进按钮槽，「结局」使用平底封口积木，
 * 复杂手写代码默认折叠为安静的「高级代码」胶囊，保证零代码体验且双向无损同步。
 */

import {
  useEffect,
  useMemo,
  useState,
  type DragEvent,
  type ReactNode,
} from 'react';
import { Button, Input, Segmented, Select, Tag, Tooltip } from 'antd';
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  CornerDownRight,
  EyeOff,
  Flag,
  GitBranch,
  GripVertical,
  Image as ImageIcon,
  MessageSquareText,
  Music,
  Pause,
  Play,
  Plus,
  Trash2,
  User,
  VolumeX,
} from 'lucide-react';

import { studioAssetUrl } from '../../api';
import { useT, type TextKey } from '../../i18n';
import { createDefaultBlock, makeBlockId, type StudioBlock, type StudioMenuChoice } from './studioBlocks.mjs';
import { resolveImageAsset } from './studioView.mjs';
import type { StudioAssets, StudioCharacter } from '../../types';

const { TextArea } = Input;

const MIME_MOVE_INDEX = 'application/x-renpybox-move-index';
const MIME_NEW_BLOCK = 'application/x-renpybox-new-block';

type BlockCategory = 'looks' | 'dialogue' | 'sound' | 'control' | 'flow' | 'ending' | 'raw';

interface PaletteItem {
  type: StudioBlock['type'];
  category: BlockCategory;
  labelKey: TextKey;
  icon: ReactNode;
}

function blockCategory(type: StudioBlock['type']): BlockCategory {
  switch (type) {
    case 'scene':
    case 'show':
    case 'hide':
      return 'looks';
    case 'dialogue':
      return 'dialogue';
    case 'music':
    case 'stop_music':
      return 'sound';
    case 'menu':
    case 'pause':
      return 'control';
    case 'jump':
    case 'call':
      return 'flow';
    case 'return':
      return 'ending';
    default:
      return 'raw';
  }
}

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
      className="rb-studio-pz-input"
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
  const [expandedRawIds, setExpandedRawIds] = useState<Record<string, boolean>>({});
  const [dragIndex, setDragIndex] = useState<number | null>(null);
  const [dropSlot, setDropSlot] = useState<number | null>(null);

  const paletteGroups = useMemo<{ key: string; titleKey: TextKey; items: PaletteItem[] }[]>(() => [
    {
      key: 'looks',
      titleKey: 'studio_blk_cat_looks',
      items: [
        { type: 'scene', category: 'looks', labelKey: 'studio_blk_pal_scene', icon: <ImageIcon size={13} /> },
        { type: 'show', category: 'looks', labelKey: 'studio_blk_pal_show', icon: <User size={13} /> },
        { type: 'hide', category: 'looks', labelKey: 'studio_blk_pal_hide', icon: <EyeOff size={13} /> },
      ],
    },
    {
      key: 'dialogue',
      titleKey: 'studio_blk_cat_dialogue',
      items: [
        { type: 'dialogue', category: 'dialogue', labelKey: 'studio_blk_pal_dialogue', icon: <MessageSquareText size={13} /> },
      ],
    },
    {
      key: 'sound',
      titleKey: 'studio_blk_cat_sound',
      items: [
        { type: 'music', category: 'sound', labelKey: 'studio_blk_pal_music', icon: <Music size={13} /> },
        { type: 'stop_music', category: 'sound', labelKey: 'studio_blk_pal_stop_music', icon: <VolumeX size={13} /> },
      ],
    },
    {
      key: 'control',
      titleKey: 'studio_blk_cat_control',
      items: [
        { type: 'menu', category: 'control', labelKey: 'studio_blk_pal_menu', icon: <GitBranch size={13} /> },
        { type: 'pause', category: 'control', labelKey: 'studio_blk_pal_pause', icon: <Pause size={13} /> },
        { type: 'jump', category: 'flow', labelKey: 'studio_blk_pal_jump', icon: <CornerDownRight size={13} /> },
        { type: 'call', category: 'flow', labelKey: 'studio_blk_pal_call', icon: <CornerDownRight size={13} /> },
        { type: 'return', category: 'ending', labelKey: 'studio_blk_pal_return', icon: <Flag size={13} /> },
      ],
    },
  ], []);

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

  const buildBlock = (type: StudioBlock['type']): StudioBlock => {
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
    return createDefaultBlock(type, defaults);
  };

  const insertNewBlockAt = (type: StudioBlock['type'], slotIndex: number) => {
    const created = buildBlock(type);
    const clamped = Math.max(0, Math.min(blocks.length, slotIndex));
    const next = [...blocks];
    next.splice(clamped, 0, created);
    onChangeBlocks(next, clamped);
  };

  const appendBlock = (type: StudioBlock['type']) => {
    const insertAt = blocks.length === 0 ? 0 : Math.min(blocks.length, Math.max(0, activeIndex + 1));
    insertNewBlockAt(type, insertAt);
  };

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

  const moveBlockToSlot = (fromIdx: number, slotIdx: number) => {
    if (fromIdx < 0 || fromIdx >= blocks.length) return;
    let targetIdx = Math.max(0, Math.min(blocks.length, slotIdx));
    if (targetIdx === fromIdx || targetIdx === fromIdx + 1) return;
    const next = [...blocks];
    const [moved] = next.splice(fromIdx, 1);
    if (targetIdx > fromIdx) targetIdx -= 1;
    next.splice(targetIdx, 0, moved);
    onChangeBlocks(next, targetIdx);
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

  const handlePaletteDragStart = (event: DragEvent<HTMLButtonElement>, type: StudioBlock['type']) => {
    event.dataTransfer.effectAllowed = 'copy';
    event.dataTransfer.setData(MIME_NEW_BLOCK, type);
    event.dataTransfer.setData('text/plain', type);
  };

  const handleBlockDragStart = (event: DragEvent<HTMLElement>, index: number) => {
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData(MIME_MOVE_INDEX, String(index));
    event.dataTransfer.setData('text/plain', String(index));
    setDragIndex(index);
  };

  const handleDragEnd = () => {
    setDragIndex(null);
    setDropSlot(null);
  };

  const handleDropZoneOver = (event: DragEvent, slotIndex: number) => {
    const types = Array.from(event.dataTransfer.types);
    if (!types.includes(MIME_MOVE_INDEX) && !types.includes(MIME_NEW_BLOCK)) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = types.includes(MIME_NEW_BLOCK) ? 'copy' : 'move';
    if (dropSlot !== slotIndex) setDropSlot(slotIndex);
  };

  const handleDropAtSlot = (event: DragEvent, slotIndex: number) => {
    event.preventDefault();
    event.stopPropagation();
    const newType = event.dataTransfer.getData(MIME_NEW_BLOCK) as StudioBlock['type'];
    const moveRaw = event.dataTransfer.getData(MIME_MOVE_INDEX);
    setDragIndex(null);
    setDropSlot(null);

    if (newType) {
      insertNewBlockAt(newType, slotIndex);
      return;
    }
    if (moveRaw !== '') {
      const fromIdx = Number(moveRaw);
      if (Number.isInteger(fromIdx)) {
        moveBlockToSlot(fromIdx, slotIndex);
      }
    }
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

  const hatTitle = t('studio_blk_hat_title').replaceAll('{id}', sceneId);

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
        <span className="rb-studio-cursor-meta">{t('studio_blk_drag_tip')}</span>
      </div>

      {assets.images.length === 0 || characters.length === 0 ? (
        <div className="rb-studio-guide-bar">
          <div className="rb-studio-guide-copy">
            <span className="rb-studio-guide-steps">
              {assets.images.length === 0 ? t('studio_blk_no_assets_tip') : t('studio_blk_no_chars_tip')}
            </span>
          </div>
        </div>
      ) : null}

      <div className="rb-studio-scratch-layout">
        {/* 左侧彩色积木盒（点击插入或拖进积木堆） */}
        <aside className="rb-studio-palette" aria-label={t('studio_blk_palette_aria')}>
          {paletteGroups.map((group) => (
            <div key={group.key} className="rb-studio-palette-group">
              <div className="rb-studio-palette-cat">{t(group.titleKey)}</div>
              <div className="rb-studio-palette-items">
                {group.items.map((item) => (
                  <button
                    key={item.type}
                    type="button"
                    draggable
                    className="rb-studio-palette-pill"
                    data-cat={item.category}
                    title={t('studio_blk_palette_item_tip')}
                    onDragStart={(e) => handlePaletteDragStart(e, item.type)}
                    onDragEnd={handleDragEnd}
                    onClick={() => appendBlock(item.type)}
                  >
                    {item.icon}
                    <span>{t(item.labelKey)}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </aside>

        {/* 右侧拼图积木堆（圆顶帽子 → 凹凸卡扣句式积木 → 平底结局） */}
        <div
          className="rb-studio-puzzle-scroll"
          onDragOver={(e) => handleDropZoneOver(e, blocks.length)}
          onDrop={(e) => handleDropAtSlot(e, blocks.length)}
        >
          <div className="rb-studio-puzzle-stack">
            {/* Scratch 圆顶帽子积木 */}
            <div className="rb-studio-hat-block">
              <Play size={13} strokeWidth={2.5} fill="currentColor" />
              <span>{hatTitle}</span>
            </div>

            {blocks.length === 0 ? (
              <div
                className="rb-studio-puzzle-empty"
                data-over={dropSlot === 0 ? 'true' : 'false'}
                onDragOver={(e) => handleDropZoneOver(e, 0)}
                onDrop={(e) => handleDropAtSlot(e, 0)}
              >
                {t('studio_blk_empty_scratch')}
              </div>
            ) : (
              blocks.map((block, index) => {
                const active = index === activeIndex;
                const cat = blockCategory(block.type);
                const isDragging = dragIndex === index;
                const isRawExpanded = Boolean(expandedRawIds[block.id]);
                const rawFirstLine = block.type === 'raw'
                  ? (block.code.split('\n')[0] || '').trim().slice(0, 48)
                  : '';

                const speakerColor = block.type === 'dialogue' && block.speaker
                  ? charColorMap.get(block.speaker) || 'var(--rb-accent)'
                  : '#94a3b8';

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
                  <div key={block.id} className="rb-studio-pz-slot-wrap">
                    {/* 顶部插入吸附指示条 */}
                    <div
                      className="rb-studio-drop-line"
                      data-active={dropSlot === index ? 'true' : 'false'}
                      onDragOver={(e) => handleDropZoneOver(e, index)}
                      onDrop={(e) => handleDropAtSlot(e, index)}
                    />

                    <article
                      className={`rb-studio-puzzle-block${block.type === 'menu' ? ' is-c-block' : ''}${block.type === 'return' ? ' is-cap' : ''}`}
                      data-cat={cat}
                      data-type={block.type}
                      data-active={active ? 'true' : 'false'}
                      data-dragging={isDragging ? 'true' : 'false'}
                      onClick={() => onSelectIndex(index)}
                      onDragOver={(e) => {
                        const rect = e.currentTarget.getBoundingClientRect();
                        const mid = rect.top + rect.height / 2;
                        handleDropZoneOver(e, e.clientY < mid ? index : index + 1);
                      }}
                      onDrop={(e) => {
                        const rect = e.currentTarget.getBoundingClientRect();
                        const mid = rect.top + rect.height / 2;
                        handleDropAtSlot(e, e.clientY < mid ? index : index + 1);
                      }}
                    >
                      {/* 积木拖拽把手 + 右侧迷你操作按钮 */}
                      <div className="rb-studio-pz-chrome">
                        <span
                          className="rb-studio-pz-grip"
                          draggable
                          title={t('studio_blk_drag_handle_tip')}
                          onDragStart={(e) => handleBlockDragStart(e, index)}
                          onDragEnd={handleDragEnd}
                        >
                          <GripVertical size={13} />
                          <span className="rb-studio-pz-order">{index + 1}</span>
                        </span>

                        <div className="rb-studio-pz-actions" onClick={(e) => e.stopPropagation()}>
                          <Tooltip title={t('studio_blk_move_up')}>
                            <button
                              type="button"
                              className="rb-studio-pz-icon-btn"
                              disabled={index === 0}
                              onClick={() => moveBlock(index, -1)}
                              aria-label={t('studio_blk_move_up')}
                            >
                              <ArrowUp size={12} />
                            </button>
                          </Tooltip>
                          <Tooltip title={t('studio_blk_move_down')}>
                            <button
                              type="button"
                              className="rb-studio-pz-icon-btn"
                              disabled={index === blocks.length - 1}
                              onClick={() => moveBlock(index, 1)}
                              aria-label={t('studio_blk_move_down')}
                            >
                              <ArrowDown size={12} />
                            </button>
                          </Tooltip>
                          <Tooltip title={t('studio_blk_duplicate')}>
                            <button
                              type="button"
                              className="rb-studio-pz-icon-btn"
                              onClick={() => duplicateBlock(index)}
                              aria-label={t('studio_blk_duplicate')}
                            >
                              <Copy size={12} />
                            </button>
                          </Tooltip>
                          <Tooltip title={t('studio_delete')}>
                            <button
                              type="button"
                              className="rb-studio-pz-icon-btn is-danger"
                              onClick={() => removeBlock(index)}
                              aria-label={t('studio_delete')}
                            >
                              <Trash2 size={12} />
                            </button>
                          </Tooltip>
                        </div>
                      </div>

                      {/* 自然语言积木正文 */}
                      {block.type === 'dialogue' ? (
                        <div className="rb-studio-pz-dialogue">
                          <div className="rb-studio-pz-sentence">
                            <span className="rb-studio-char-swatch" style={{ background: speakerColor }} />
                            <Select
                              size="small"
                              className="rb-studio-pz-select"
                              style={{ minWidth: 132 }}
                              value={block.speaker}
                              options={effectiveSpeakerOptions}
                              onChange={(val) => updateBlock(index, { speaker: val })}
                            />
                            <span className="rb-studio-pz-word">{t('studio_blk_say_word')}</span>
                          </div>
                          <TextArea
                            className="rb-studio-pz-bubble"
                            autoSize={{ minRows: 2, maxRows: 5 }}
                            value={block.text}
                            placeholder={t('studio_blk_dialogue_placeholder')}
                            onFocus={() => onSelectIndex(index)}
                            onChange={(e) => updateBlock(index, { text: e.target.value })}
                          />
                        </div>
                      ) : block.type === 'scene' ? (
                        <div className="rb-studio-pz-sentence">
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_scene')}</span>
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
                            className="rb-studio-pz-select"
                            style={{ flex: '1 1 150px', minWidth: 120 }}
                            value={block.tag || undefined}
                            placeholder={t('studio_blk_select_asset')}
                            options={[{ label: t('studio_blk_bg_black'), value: 'black', path: '' }, ...imageOptions]}
                            optionRender={renderImageOption}
                            onChange={(val) => updateBlock(index, { tag: val })}
                          />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_trans')}</span>
                          <Select
                            size="small"
                            className="rb-studio-pz-select"
                            style={{ width: 120 }}
                            value={block.transition}
                            options={effectiveTransitions}
                            onChange={(val) => updateBlock(index, { transition: val })}
                          />
                        </div>
                      ) : block.type === 'show' ? (
                        <div className="rb-studio-pz-sentence">
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_show_pre')}</span>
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
                            className="rb-studio-pz-select"
                            style={{ flex: '1 1 130px', minWidth: 110 }}
                            value={block.tag || undefined}
                            placeholder={t('studio_blk_select_asset')}
                            options={imageOptions}
                            optionRender={renderImageOption}
                            onChange={(val) => updateBlock(index, { tag: val })}
                          />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_show_pos')}</span>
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
                        <div className="rb-studio-pz-sentence">
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_hide_pre')}</span>
                          <NonEmptyInput
                            value={block.tag}
                            onCommit={(tag) => updateBlock(index, { tag })}
                          />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_hide_post')}</span>
                        </div>
                      ) : block.type === 'music' ? (
                        <div className="rb-studio-pz-sentence">
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_music')}</span>
                          <Select
                            showSearch
                            size="small"
                            className="rb-studio-pz-select"
                            style={{ flex: '1 1 150px', minWidth: 120 }}
                            value={block.path || undefined}
                            placeholder={t('studio_blk_select_asset')}
                            options={audioOptions}
                            onChange={(val) => updateBlock(index, { path: val })}
                          />
                          <span className="rb-studio-pz-word">{t('studio_blk_fadein_label')}</span>
                          <Input
                            size="small"
                            className="rb-studio-pz-input"
                            style={{ width: 68 }}
                            value={block.fadein}
                            suffix="s"
                            onChange={(e) => updateBlock(index, { fadein: e.target.value })}
                          />
                        </div>
                      ) : block.type === 'stop_music' ? (
                        <div className="rb-studio-pz-sentence">
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_stop_music')}</span>
                          <Input
                            size="small"
                            className="rb-studio-pz-input"
                            style={{ width: 78 }}
                            value={block.fadeout}
                            suffix="s"
                            onChange={(e) => updateBlock(index, { fadeout: e.target.value })}
                          />
                        </div>
                      ) : block.type === 'menu' ? (
                        /* Scratch C 形包裹积木 */
                        <div className="rb-studio-pz-c-body">
                          <div className="rb-studio-pz-word is-c-head">
                            <GitBranch size={13} />
                            <span>{t('studio_blk_sent_menu_head')}</span>
                          </div>
                          <div className="rb-studio-pz-c-mouth">
                            {block.choices.map((ch, chIdx) => {
                              const patchChoice = (patch: Partial<StudioMenuChoice>) => {
                                const nextChoices = block.choices.map((item, k) =>
                                  k === chIdx ? { ...item, ...patch } : item,
                                );
                                updateBlock(index, { choices: nextChoices });
                              };
                              return (
                                <div key={ch.id} className="rb-studio-pz-c-slot">
                                  <span className="rb-studio-pz-slot-tag">{t('studio_blk_sent_choice_tag')}</span>
                                  <Input
                                    size="small"
                                    style={{ flex: '1 1 130px', minWidth: 96 }}
                                    value={ch.text}
                                    placeholder={t('studio_blk_choice_text')}
                                    onChange={(e) => patchChoice({ text: e.target.value })}
                                  />
                                  <span className="rb-studio-pz-slot-arrow">→</span>
                                  <Select
                                    size="small"
                                    style={{ width: 108 }}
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
                                      style={{ flex: '1 1 116px', minWidth: 96 }}
                                      value={ch.target || undefined}
                                      placeholder={t('studio_blk_select_target')}
                                      options={nodeOptions}
                                      onChange={(val) => patchChoice({ target: val })}
                                    />
                                  ) : ch.action === 'say' ? (
                                    <Input
                                      size="small"
                                      style={{ flex: '1 1 130px', minWidth: 96 }}
                                      value={ch.replyText}
                                      placeholder={t('studio_blk_choice_reply_placeholder')}
                                      onChange={(e) => patchChoice({ replyText: e.target.value })}
                                    />
                                  ) : null}
                                  <button
                                    type="button"
                                    className="rb-studio-pz-icon-btn is-danger"
                                    disabled={block.choices.length <= 1}
                                    aria-label={t('studio_delete')}
                                    onClick={() => {
                                      const nextChoices = block.choices.filter((_, k) => k !== chIdx);
                                      updateBlock(index, { choices: nextChoices });
                                    }}
                                  >
                                    <Trash2 size={12} />
                                  </button>
                                </div>
                              );
                            })}
                          </div>
                          <div className="rb-studio-pz-c-foot">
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
                              {t('studio_blk_add_choice_btn')}
                            </Button>
                          </div>
                        </div>
                      ) : block.type === 'jump' ? (
                        <div className="rb-studio-pz-sentence">
                          <CornerDownRight size={14} />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_jump')}</span>
                          <Select
                            showSearch
                            size="small"
                            className="rb-studio-pz-select"
                            style={{ minWidth: 160, maxWidth: 260 }}
                            value={block.target || undefined}
                            placeholder={t('studio_blk_select_target')}
                            options={nodeOptions}
                            onChange={(val) => updateBlock(index, { target: val })}
                          />
                        </div>
                      ) : block.type === 'call' ? (
                        <div className="rb-studio-pz-sentence">
                          <CornerDownRight size={14} />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_call_pre')}</span>
                          <Select
                            showSearch
                            size="small"
                            className="rb-studio-pz-select"
                            style={{ minWidth: 150, maxWidth: 240 }}
                            value={block.target || undefined}
                            placeholder={t('studio_blk_select_target')}
                            options={nodeOptions}
                            onChange={(val) => updateBlock(index, { target: val })}
                          />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_call_post')}</span>
                        </div>
                      ) : block.type === 'pause' ? (
                        <div className="rb-studio-pz-sentence">
                          <Pause size={13} />
                          <span className="rb-studio-pz-word">{t('studio_blk_pause_hint')}</span>
                          <Input
                            size="small"
                            className="rb-studio-pz-input"
                            style={{ width: 78 }}
                            value={block.duration}
                            suffix="s"
                            onChange={(e) => updateBlock(index, { duration: e.target.value })}
                          />
                        </div>
                      ) : block.type === 'return' ? (
                        /* 平底结局积木 */
                        <div className="rb-studio-pz-sentence is-ending">
                          <Flag size={14} />
                          <span className="rb-studio-pz-word">{t('studio_blk_sent_return')}</span>
                        </div>
                      ) : (
                        /* 安静的折叠高级代码胶囊 */
                        <div className="rb-studio-pz-raw-wrap">
                          <button
                            type="button"
                            className="rb-studio-pz-raw-toggle"
                            onClick={(e) => {
                              e.stopPropagation();
                              setExpandedRawIds((prev) => ({ ...prev, [block.id]: !prev[block.id] }));
                            }}
                          >
                            {isRawExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                            <Code2 size={13} />
                            <span>{t('studio_blk_raw_collapsed')}</span>
                            {!isRawExpanded && rawFirstLine ? (
                              <code className="rb-studio-pz-raw-snippet">{rawFirstLine}</code>
                            ) : null}
                          </button>
                          {isRawExpanded ? (
                            <NonEmptyRawArea
                              value={block.code}
                              onCommit={(code) => updateBlock(index, { code })}
                            />
                          ) : null}
                        </div>
                      )}
                    </article>
                  </div>
                );
              })
            )}

            {/* 末尾插入吸附指示条 */}
            {blocks.length > 0 ? (
              <div
                className="rb-studio-drop-line"
                data-active={dropSlot === blocks.length ? 'true' : 'false'}
                onDragOver={(e) => handleDropZoneOver(e, blocks.length)}
                onDrop={(e) => handleDropAtSlot(e, blocks.length)}
              />
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
