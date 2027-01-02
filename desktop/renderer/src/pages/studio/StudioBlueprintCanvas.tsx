/**
 * Ren'Py 创作工作台 — 可视化剧情蓝图画布（StudioBlueprintCanvas）。
 *
 * 将工程中的所有 label 渲染为带背景缩略图、对白预览、起点/结局/未连接徽章及直达操作按钮的可拖拽节点卡片，
 * 用贝塞尔曲线展示 jump / call / menu 分支流向，并提供面向新手的 3 步导览与连线图例。
 */

import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent as ReactMouseEvent } from 'react';
import { Button, Input, Modal, Radio, Select, Tag, Tooltip } from 'antd';
import {
  Flag,
  GitBranch,
  Image as ImageIcon,
  LayoutGrid,
  Maximize2,
  MessageSquareText,
  Minus,
  Pencil,
  Play,
  Plus,
  Sparkles,
  Unlink,
} from 'lucide-react';

import { studioAssetUrl } from '../../api';
import { useT, type TextKey } from '../../i18n';
import {
  layoutStudioBlueprint,
  previewTextForNode,
  sanitizeLabelId,
} from './studioBlocks.mjs';
import type {
  StudioBlueprintEdge,
  StudioBlueprintNode,
  StudioScriptSummary,
} from '../../types';

function formatText(template: string, vars: Record<string, string | number>): string {
  return Object.entries(vars).reduce(
    (acc, [key, value]) => acc.replaceAll(`{${key}}`, String(value)),
    template,
  );
}

function posStorageKey(projectRoot: string): string {
  return `renpybox:studio-bp-pos:${projectRoot}`;
}

function readSavedPositions(projectRoot: string): Record<string, { x: number; y: number }> {
  if (!projectRoot || typeof window === 'undefined') return {};
  try {
    const raw = window.localStorage.getItem(posStorageKey(projectRoot));
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function writeSavedPositions(projectRoot: string, positions: Record<string, { x: number; y: number }>): void {
  if (!projectRoot || typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(posStorageKey(projectRoot), JSON.stringify(positions));
  } catch {
    // ignore storage quota errors
  }
}

export function StudioBlueprintCanvas(props: {
  projectRoot: string;
  nodes: StudioBlueprintNode[];
  edges: StudioBlueprintEdge[];
  scripts: StudioScriptSummary[];
  selectedNodeId: string;
  onSelectNode: (node: StudioBlueprintNode) => void;
  onOpenNodeEditor: (node: StudioBlueprintNode) => void;
  onPlayNode: (node: StudioBlueprintNode) => void;
  onManageAssets?: () => void;
  onCreateNode: (options: {
    nodeId: string;
    filePath: string;
    connectFrom: string;
    connectKind: 'jump' | 'choice';
    choiceText: string;
  }) => Promise<void>;
}) {
  const {
    projectRoot,
    nodes,
    edges,
    scripts,
    selectedNodeId,
    onSelectNode,
    onOpenNodeEditor,
    onPlayNode,
    onManageAssets,
    onCreateNode,
  } = props;
  const t = useT();
  const tf = (key: TextKey, vars: Record<string, string | number>) => formatText(t(key), vars);

  const canvasRef = useRef<HTMLDivElement | null>(null);
  const [savedPositions, setSavedPositions] = useState<Record<string, { x: number; y: number }>>(() =>
    readSavedPositions(projectRoot),
  );
  const [brokenImages, setBrokenImages] = useState<Record<string, boolean>>({});
  const [pan, setPan] = useState({ x: 24, y: 24 });
  const [zoom, setZoom] = useState(1);

  const dragRef = useRef<
    | { kind: 'pan'; startX: number; startY: number; origX: number; origY: number }
    | { kind: 'node'; id: string; startX: number; startY: number; origX: number; origY: number }
    | null
  >(null);

  // 新建节点弹窗
  const [addOpen, setAddOpen] = useState(false);
  const [newNodeId, setNewNodeId] = useState('');
  const [targetFile, setTargetFile] = useState('script.rpy');
  const [connectFrom, setConnectFrom] = useState('');
  const [connectKind, setConnectKind] = useState<'jump' | 'choice'>('choice');
  const [choiceText, setChoiceText] = useState('');
  const [addBusy, setAddBusy] = useState(false);

  useEffect(() => {
    setSavedPositions(readSavedPositions(projectRoot));
    setBrokenImages({});
  }, [projectRoot]);

  const layout = useMemo(
    () => layoutStudioBlueprint(nodes, edges, savedPositions),
    [edges, nodes, savedPositions],
  );

  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? null,
    [nodes, selectedNodeId],
  );

  const pendingFitRef = useRef(false);

  const handleFitView = useCallback(() => {
    const el = canvasRef.current;
    if (!el || layout.nodes.length === 0) {
      setPan({ x: 24, y: 24 });
      setZoom(1);
      return;
    }
    const vw = el.clientWidth || 900;
    const vh = el.clientHeight || 520;
    const scaleX = (vw - 48) / Math.max(1, layout.width);
    const scaleY = (vh - 48) / Math.max(1, layout.height);
    const nextZoom = Math.max(0.45, Math.min(1.15, Math.min(scaleX, scaleY)));
    setZoom(Number(nextZoom.toFixed(2)));
    setPan({
      x: Math.max(16, (vw - layout.width * nextZoom) / 2),
      y: Math.max(16, (vh - layout.height * nextZoom) / 2),
    });
  }, [layout.height, layout.nodes.length, layout.width]);

  useEffect(() => {
    if (!pendingFitRef.current) return;
    pendingFitRef.current = false;
    handleFitView();
  }, [handleFitView, savedPositions]);

  const handleAutoLayout = () => {
    pendingFitRef.current = true;
    setSavedPositions({});
    writeSavedPositions(projectRoot, {});
  };

  useEffect(() => {
    const onMove = (event: globalThis.MouseEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.kind === 'pan') {
        setPan({
          x: drag.origX + (event.clientX - drag.startX),
          y: drag.origY + (event.clientY - drag.startY),
        });
      } else {
        const dx = (event.clientX - drag.startX) / zoom;
        const dy = (event.clientY - drag.startY) / zoom;
        const nextPos = {
          x: Math.max(16, Math.round(drag.origX + dx)),
          y: Math.max(16, Math.round(drag.origY + dy)),
        };
        setSavedPositions((prev) => ({ ...prev, [drag.id]: nextPos }));
      }
    };
    const onUp = () => {
      const drag = dragRef.current;
      dragRef.current = null;
      if (drag?.kind === 'node') {
        setSavedPositions((latest) => {
          writeSavedPositions(projectRoot, latest);
          return latest;
        });
      }
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [projectRoot, zoom]);

  const openAddModal = () => {
    const editableScripts = scripts.filter(
      (s) => !['options.rpy', 'gui.rpy', 'gui_renpybox.rpy', 'screens.rpy', 'characters.rpy'].includes(s.path.toLowerCase()),
    );
    const defaultFile = selectedNode?.file || editableScripts[0]?.path || 'script.rpy';
    setTargetFile(defaultFile);
    setConnectFrom(selectedNode?.id || '');
    setConnectKind('choice');
    setNewNodeId(`scene_${nodes.length + 1}`);
    setChoiceText('');
    setAddOpen(true);
  };

  const handleConfirmAdd = async () => {
    const cleanId = sanitizeLabelId(newNodeId);
    if (!cleanId) return;
    setAddBusy(true);
    try {
      await onCreateNode({
        nodeId: cleanId,
        filePath: targetFile,
        connectFrom,
        connectKind,
        choiceText: choiceText.trim() || cleanId,
      });
      setAddOpen(false);
    } finally {
      setAddBusy(false);
    }
  };

  const onCanvasMouseDown = (event: ReactMouseEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('.rb-studio-bp-node')) return;
    dragRef.current = {
      kind: 'pan',
      startX: event.clientX,
      startY: event.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const endingCount = nodes.filter((n) => n.has_return).length;

  return (
    <div className="rb-studio-bp-wrap">
      <div className="rb-studio-bp-toolbar">
        <div className="rb-studio-bp-toolbar-left">
          <Button type="primary" size="small" icon={<Plus size={14} />} onClick={openAddModal}>
            {t('studio_bp_add_node')}
          </Button>
          {onManageAssets ? (
            <Button size="small" icon={<ImageIcon size={13} />} onClick={onManageAssets}>
              {t('studio_bp_manage_assets')}
            </Button>
          ) : null}
          {selectedNode ? (
            <>
              <Button
                size="small"
                icon={<Pencil size={13} />}
                onClick={() => onOpenNodeEditor(selectedNode)}
              >
                {t('studio_bp_edit_node')} · {selectedNode.id}
              </Button>
              <Button
                size="small"
                icon={<Play size={13} />}
                onClick={() => onPlayNode(selectedNode)}
              >
                {t('studio_bp_play_node')}
              </Button>
            </>
          ) : null}
        </div>

        <div className="rb-studio-bp-toolbar-right">
          <span className="rb-studio-cursor-meta">
            {tf('studio_bp_stats', { nodes: nodes.length, edges: edges.length, endings: endingCount })}
          </span>
          <Tooltip title={t('studio_bp_auto_layout')}>
            <Button size="small" icon={<LayoutGrid size={13} />} onClick={handleAutoLayout} />
          </Tooltip>
          <Tooltip title={t('studio_bp_fit')}>
            <Button size="small" icon={<Maximize2 size={13} />} onClick={handleFitView} />
          </Tooltip>
          <Button
            size="small"
            icon={<Minus size={13} />}
            onClick={() => setZoom((z) => Math.max(0.45, Number((z - 0.1).toFixed(2))))}
          />
          <span className="rb-studio-cursor-meta" style={{ minWidth: 38, textAlign: 'center' }}>
            {Math.round(zoom * 100)}%
          </span>
          <Button
            size="small"
            icon={<Plus size={13} />}
            onClick={() => setZoom((z) => Math.min(1.5, Number((z + 0.1).toFixed(2))))}
          />
        </div>
      </div>

      {/* 新手 3 步导览 + 连线图例 */}
      <div className="rb-studio-guide-bar">
        <div className="rb-studio-guide-copy">
          <span>{t('studio_bp_guide_intro')}</span>
          <span className="rb-studio-guide-steps">{t('studio_bp_guide_steps')}</span>
        </div>
        <div className="rb-studio-bp-legend">
          <span className="rb-studio-bp-legend-item">
            <span className="rb-studio-bp-legend-line" data-kind="jump" />
            {t('studio_bp_legend_jump')}
          </span>
          <span className="rb-studio-bp-legend-item">
            <span className="rb-studio-bp-legend-line" data-kind="call" />
            {t('studio_bp_legend_call')}
          </span>
        </div>
      </div>

      <div
        ref={canvasRef}
        className="rb-studio-bp-canvas"
        onMouseDown={onCanvasMouseDown}
      >
        {nodes.length === 0 ? (
          <div className="rb-studio-editor-placeholder">
            {t('studio_bp_empty')}
          </div>
        ) : (
          <div
            className="rb-studio-bp-stage"
            style={{
              width: layout.width,
              height: layout.height,
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              transformOrigin: '0 0',
            }}
          >
            {/* 分支连线 SVG 层 */}
            <svg
              className="rb-studio-bp-edges"
              width={layout.width}
              height={layout.height}
              aria-hidden="true"
            >
              <defs>
                <marker
                  id="rb-studio-bp-arrow"
                  markerWidth="8"
                  markerHeight="8"
                  refX="7"
                  refY="4"
                  orient="auto"
                >
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--rb-accent)" />
                </marker>
              </defs>
              {layout.edges.map((edge) => (
                <g key={edge.key}>
                  <path
                    d={edge.d}
                    className="rb-studio-bp-edge-path"
                    data-kind={edge.kind}
                    markerEnd="url(#rb-studio-bp-arrow)"
                  />
                  {edge.label ? (
                    <foreignObject
                      x={edge.lx - 68}
                      y={edge.ly - 12}
                      width={136}
                      height={24}
                    >
                      <div className="rb-studio-bp-edge-label" title={edge.label}>
                        {edge.label}
                      </div>
                    </foreignObject>
                  ) : null}
                </g>
              ))}
            </svg>

            {/* 剧情节点卡片层 */}
            {layout.nodes.map((node) => {
              const selected = node.id === selectedNodeId;
              const preview = previewTextForNode(node);
              const showImg = Boolean(node.background_image) && !brokenImages[node.background_image];
              return (
                <div
                  key={node.id}
                  role="button"
                  tabIndex={0}
                  className="rb-studio-bp-node"
                  data-selected={selected ? 'true' : 'false'}
                  data-entry={node.is_entry ? 'true' : 'false'}
                  data-orphan={node.is_orphan ? 'true' : 'false'}
                  style={{
                    left: node.x,
                    top: node.y,
                    width: node.width,
                    height: node.height,
                  }}
                  onClick={() => onSelectNode(node)}
                  onDoubleClick={() => onOpenNodeEditor(node)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') onOpenNodeEditor(node);
                  }}
                  onMouseDown={(e) => {
                    e.stopPropagation();
                    if ((e.target as HTMLElement).closest('button')) return;
                    onSelectNode(node);
                    dragRef.current = {
                      kind: 'node',
                      id: node.id,
                      startX: e.clientX,
                      startY: e.clientY,
                      origX: node.x,
                      origY: node.y,
                    };
                  }}
                >
                  <div className="rb-studio-bp-node-banner">
                    {showImg ? (
                      <img
                        src={studioAssetUrl(node.background_image)}
                        alt={node.background_tag || node.id}
                        draggable={false}
                        onError={() => {
                          setBrokenImages((prev) => ({ ...prev, [node.background_image]: true }));
                        }}
                      />
                    ) : (
                      <div className="rb-studio-bp-node-banner-fallback">
                        <Sparkles size={14} />
                        <span>{node.background_tag || node.file}</span>
                      </div>
                    )}
                    <div className="rb-studio-bp-node-badges">
                      {node.is_entry ? (
                        <Tag color="blue" style={{ marginInlineEnd: 0 }}>
                          {t('studio_bp_entry')}
                        </Tag>
                      ) : null}
                      {node.has_return ? (
                        <Tag color="success" style={{ marginInlineEnd: 0 }}>
                          <Flag size={10} style={{ marginRight: 3, verticalAlign: '-1px' }} />
                          {t('studio_bp_ending')}
                        </Tag>
                      ) : null}
                      {node.is_orphan ? (
                        <Tag color="warning" style={{ marginInlineEnd: 0 }}>
                          <Unlink size={10} style={{ marginRight: 3, verticalAlign: '-1px' }} />
                          {t('studio_bp_orphan')}
                        </Tag>
                      ) : null}
                    </div>
                  </div>

                  <div className="rb-studio-bp-node-body">
                    <div className="rb-studio-bp-node-title" title={node.id}>
                      {node.id}
                    </div>
                    <div className="rb-studio-bp-node-preview">
                      {preview || t('studio_blk_empty_scene')}
                    </div>
                    <div className="rb-studio-bp-node-foot">
                      <span>
                        <MessageSquareText size={11} /> {tf('studio_bp_dialogues', { count: node.dialogue_count })}
                      </span>
                      {node.choice_count > 0 ? (
                        <span>
                          <GitBranch size={11} /> {tf('studio_bp_choices', { count: node.choice_count })}
                        </span>
                      ) : (
                        <span className="rb-studio-bp-node-file">{node.file}</span>
                      )}
                    </div>
                  </div>

                  <div
                    className="rb-studio-bp-node-actions"
                    onClick={(e) => e.stopPropagation()}
                    onDoubleClick={(e) => e.stopPropagation()}
                  >
                    <Button
                      size="small"
                      type="primary"
                      ghost
                      icon={<Pencil size={12} />}
                      onClick={() => onOpenNodeEditor(node)}
                    >
                      {t('studio_bp_card_edit')}
                    </Button>
                    <Button
                      size="small"
                      icon={<Play size={12} />}
                      onClick={() => onPlayNode(node)}
                    >
                      {t('studio_bp_card_play')}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="rb-studio-bp-hint">{t('studio_bp_drag_hint')}</div>

      {/* 新建剧情节点弹窗 */}
      <Modal
        open={addOpen}
        title={t('studio_bp_add_node_title')}
        okText={t('studio_create')}
        cancelText={t('studio_cancel')}
        confirmLoading={addBusy}
        okButtonProps={{ disabled: !newNodeId.trim() }}
        onCancel={() => setAddOpen(false)}
        onOk={() => void handleConfirmAdd()}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-field">
            <label htmlFor="studio-bp-new-id">{t('studio_bp_node_id')}</label>
            <Input
              id="studio-bp-new-id"
              value={newNodeId}
              placeholder={t('studio_bp_node_id_placeholder')}
              onChange={(e) => setNewNodeId(e.target.value)}
            />
            <span className="rb-studio-field-help">{t('studio_bp_node_id_tip')}</span>
          </div>

          <div className="rb-studio-field">
            <label>{t('studio_bp_target_file')}</label>
            <Select
              value={targetFile}
              onChange={setTargetFile}
              options={scripts.map((s) => ({ label: `game/${s.path}`, value: s.path }))}
            />
          </div>

          <div className="rb-studio-field">
            <label>{t('studio_bp_connect_from')}</label>
            <Select
              value={connectFrom}
              onChange={setConnectFrom}
              options={[
                { label: t('studio_bp_connect_none'), value: '' },
                ...nodes.map((n) => ({ label: `${n.id} (${n.file})`, value: n.id })),
              ]}
            />
          </div>

          {connectFrom ? (
            <>
              <div className="rb-studio-field">
                <label>{t('studio_bp_connect_kind')}</label>
                <Radio.Group
                  value={connectKind}
                  onChange={(e) => setConnectKind(e.target.value)}
                >
                  <Radio value="choice">{t('studio_bp_connect_choice')}</Radio>
                  <Radio value="jump">{t('studio_bp_connect_jump')}</Radio>
                </Radio.Group>
                <span className="rb-studio-field-help">{t('studio_bp_connect_tip')}</span>
              </div>
              {connectKind === 'choice' ? (
                <div className="rb-studio-field">
                  <label htmlFor="studio-bp-choice-text">{t('studio_bp_choice_label')}</label>
                  <Input
                    id="studio-bp-choice-text"
                    value={choiceText}
                    placeholder={t('studio_bp_choice_label_placeholder')}
                    onChange={(e) => setChoiceText(e.target.value)}
                  />
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </Modal>
    </div>
  );
}
