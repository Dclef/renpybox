/**
 * Ren'Py 创作工作台 — 虚幻 5（UE5）蓝图风格剧情流程图画布（StudioBlueprintCanvas）。
 *
 * 将工程中的每个 label 渲染为带角色色顶栏（开始事件 / 分支剧情 / 剧情结局 / 剧情场景 / 未连接）、
 * 左侧输入执行引脚（▷）与右侧逐条输出执行引脚（▷）的可拖拽节点卡片。
 * 支持从任意节点右侧「+ 拖线连接 ▷」拖出橡皮筋连线接到另一节点，或悬停连线中点点击 × 断开，
 * 改动会直接无损写回对应 `.rpy` 脚本。
 */

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
} from 'react';
import { Button, Input, Modal, Radio, Select, Tooltip } from 'antd';
import {
  Clapperboard,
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
  X,
} from 'lucide-react';

import { studioAssetUrl } from '../../api';
import { useT, type TextKey } from '../../i18n';
import {
  BLUEPRINT_METRICS,
  layoutStudioBlueprint,
  previewTextForNode,
  sanitizeLabelId,
  type BlueprintNodeRole,
  type LaidBlueprintEdge,
  type PositionedBlueprintNode,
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

function normalizeWireKind(kind: string): 'jump' | 'choice' | 'call' {
  if (kind === 'choice') return 'choice';
  if (kind === 'call') return 'call';
  return 'jump';
}

function roleLabelKey(role: BlueprintNodeRole): TextKey {
  switch (role) {
    case 'entry':
      return 'studio_bp_role_entry';
    case 'branch':
      return 'studio_bp_role_branch';
    case 'ending':
      return 'studio_bp_role_ending';
    case 'orphan':
      return 'studio_bp_role_orphan';
    default:
      return 'studio_bp_role_scene';
  }
}

function RoleIcon(props: { role: BlueprintNodeRole }) {
  switch (props.role) {
    case 'entry':
      return <Play size={11} strokeWidth={2.4} />;
    case 'branch':
      return <GitBranch size={12} />;
    case 'ending':
      return <Flag size={11} />;
    case 'orphan':
      return <Unlink size={11} />;
    default:
      return <Clapperboard size={11} />;
  }
}

function ExecPinSvg(props: { filled?: boolean }) {
  return (
    <svg width="11" height="11" viewBox="0 0 12 12" aria-hidden="true">
      <path
        d="M1.5 1.5 L7.5 1.5 L11 6 L7.5 10.5 L1.5 10.5 Z"
        fill={props.filled ? 'currentColor' : 'var(--rb-surface)'}
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
    </svg>
  );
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
  onConnectNodes?: (options: {
    from: string;
    to: string;
    kind: 'jump' | 'choice';
    choiceText: string;
  }) => Promise<void>;
  onDisconnectEdge?: (edge: StudioBlueprintEdge) => Promise<void>;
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
    onConnectNodes,
    onDisconnectEdge,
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

  const [hoveredEdgeKey, setHoveredEdgeKey] = useState<string | null>(null);
  const [wireDrag, setWireDrag] = useState<{
    fromId: string;
    startX: number;
    startY: number;
    curX: number;
    curY: number;
    hoverTargetId: string | null;
  } | null>(null);

  // 拖线完成后的连接方式确认弹窗
  const [pendingWire, setPendingWire] = useState<{ from: string; to: string } | null>(null);
  const [wireKind, setWireKind] = useState<'jump' | 'choice'>('choice');
  const [wireChoiceText, setWireChoiceText] = useState('');
  const [wireBusy, setWireBusy] = useState(false);

  // 新建节点弹窗
  const [addOpen, setAddOpen] = useState(false);
  const [newNodeId, setNewNodeId] = useState('');
  const [targetFile, setTargetFile] = useState('script.rpy');
  const [connectFrom, setConnectFrom] = useState('');
  const [connectKind, setConnectKind] = useState<'jump' | 'choice'>('choice');
  const [choiceText, setChoiceText] = useState('');
  const [addBusy, setAddBusy] = useState(false);

  const dragRef = useRef<
    | { kind: 'pan'; startX: number; startY: number; origX: number; origY: number }
    | { kind: 'node'; id: string; startX: number; startY: number; origX: number; origY: number }
    | { kind: 'wire'; fromId: string; startX: number; startY: number }
    | null
  >(null);

  useEffect(() => {
    setSavedPositions(readSavedPositions(projectRoot));
    setBrokenImages({});
  }, [projectRoot]);

  const layout = useMemo(
    () => layoutStudioBlueprint(nodes, edges, savedPositions),
    [edges, nodes, savedPositions],
  );

  const layoutRef = useRef(layout);
  layoutRef.current = layout;
  const panRef = useRef(pan);
  panRef.current = pan;
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;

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
    const nextZoom = Math.max(0.45, Math.min(1.12, Math.min(scaleX, scaleY)));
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

  const clientToStage = useCallback((clientX: number, clientY: number) => {
    const rect = canvasRef.current?.getBoundingClientRect();
    if (!rect) return { x: 0, y: 0 };
    const z = zoomRef.current || 1;
    const p = panRef.current;
    return {
      x: (clientX - rect.left - p.x) / z,
      y: (clientY - rect.top - p.y) / z,
    };
  }, []);

  const findTargetNodeAt = useCallback((stageX: number, stageY: number, excludeId: string): PositionedBlueprintNode | null => {
    const hitPad = 14;
    for (const node of layoutRef.current.nodes) {
      if (node.id === excludeId) continue;
      if (
        stageX >= node.x - hitPad
        && stageX <= node.x + node.width + hitPad
        && stageY >= node.y - 6
        && stageY <= node.y + node.height + 6
      ) {
        return node;
      }
    }
    return null;
  }, []);

  useEffect(() => {
    const onMove = (event: globalThis.MouseEvent) => {
      const drag = dragRef.current;
      if (!drag) return;
      if (drag.kind === 'pan') {
        setPan({
          x: drag.origX + (event.clientX - drag.startX),
          y: drag.origY + (event.clientY - drag.startY),
        });
      } else if (drag.kind === 'node') {
        const dx = (event.clientX - drag.startX) / (zoomRef.current || 1);
        const dy = (event.clientY - drag.startY) / (zoomRef.current || 1);
        const nextPos = {
          x: Math.max(16, Math.round(drag.origX + dx)),
          y: Math.max(16, Math.round(drag.origY + dy)),
        };
        setSavedPositions((prev) => ({ ...prev, [drag.id]: nextPos }));
      } else {
        const pt = clientToStage(event.clientX, event.clientY);
        const hit = findTargetNodeAt(pt.x, pt.y, drag.fromId);
        setWireDrag({
          fromId: drag.fromId,
          startX: drag.startX,
          startY: drag.startY,
          curX: hit ? hit.inputPinX : pt.x,
          curY: hit ? hit.inputPinY : pt.y,
          hoverTargetId: hit?.id ?? null,
        });
      }
    };

    const onUp = (event: globalThis.MouseEvent) => {
      const drag = dragRef.current;
      dragRef.current = null;
      if (!drag) return;
      if (drag.kind === 'node') {
        setSavedPositions((latest) => {
          writeSavedPositions(projectRoot, latest);
          return latest;
        });
      } else if (drag.kind === 'wire') {
        const pt = clientToStage(event.clientX, event.clientY);
        const hit = findTargetNodeAt(pt.x, pt.y, drag.fromId);
        setWireDrag(null);
        if (hit && onConnectNodes) {
          setPendingWire({ from: drag.fromId, to: hit.id });
          setWireKind('choice');
          setWireChoiceText('');
        }
      }
    };

    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [clientToStage, findTargetNodeAt, onConnectNodes, projectRoot]);

  const startWireDrag = (event: ReactMouseEvent, node: PositionedBlueprintNode) => {
    event.stopPropagation();
    event.preventDefault();
    if (!onConnectNodes) return;
    onSelectNode(node);
    const pt = clientToStage(event.clientX, event.clientY);
    dragRef.current = {
      kind: 'wire',
      fromId: node.id,
      startX: node.newPinX,
      startY: node.newPinY,
    };
    setWireDrag({
      fromId: node.id,
      startX: node.newPinX,
      startY: node.newPinY,
      curX: pt.x,
      curY: pt.y,
      hoverTargetId: null,
    });
  };

  const handleConfirmWire = async () => {
    if (!pendingWire || !onConnectNodes) return;
    setWireBusy(true);
    try {
      await onConnectNodes({
        from: pendingWire.from,
        to: pendingWire.to,
        kind: wireKind,
        choiceText: wireChoiceText.trim() || pendingWire.to,
      });
      setPendingWire(null);
    } finally {
      setWireBusy(false);
    }
  };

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
    if ((event.target as HTMLElement).closest('.rb-studio-bp-node, .rb-studio-bp-edge-pill')) return;
    dragRef.current = {
      kind: 'pan',
      startX: event.clientX,
      startY: event.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const endingCount = nodes.filter((n) => n.has_return).length;

  const dragPreviewPath = useMemo(() => {
    if (!wireDrag) return '';
    const { startX: x1, startY: y1, curX: x2, curY: y2 } = wireDrag;
    const dx = Math.max(54, Math.abs(x2 - x1) * 0.45);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }, [wireDrag]);

  const pinDisplayText = (label: string, kind: string) => {
    if (label) return label;
    return kind === 'call' ? t('studio_bp_pin_call') : t('studio_bp_pin_jump');
  };

  const handleDisconnect = (event: ReactMouseEvent, edge: LaidBlueprintEdge) => {
    event.stopPropagation();
    event.preventDefault();
    if (!onDisconnectEdge) return;
    void onDisconnectEdge(edge);
  };

  return (
    <div className="rb-studio-bp-wrap" data-wiring={wireDrag ? 'true' : 'false'}>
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

      {/* 蓝图引脚图例与一句话说明 */}
      <div className="rb-studio-guide-bar">
        <div className="rb-studio-guide-copy">
          <span>{t('studio_bp_ue_intro')}</span>
          <span className="rb-studio-guide-steps">{t('studio_bp_ue_pin_tip')}</span>
        </div>
        <div className="rb-studio-bp-legend">
          <span className="rb-studio-bp-legend-item">
            <span className="rb-studio-bp-legend-line" data-kind="jump" />
            {t('studio_bp_legend_jump_wire')}
          </span>
          <span className="rb-studio-bp-legend-item">
            <span className="rb-studio-bp-legend-line" data-kind="choice" />
            {t('studio_bp_legend_choice_wire')}
          </span>
          <span className="rb-studio-bp-legend-item">
            <span className="rb-studio-bp-legend-line" data-kind="call" />
            {t('studio_bp_legend_call')}
          </span>
        </div>
      </div>

      <div
        ref={canvasRef}
        className="rb-studio-bp-canvas rb-studio-bp-grid"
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
            {/* 虚幻 5 风格执行连线层 */}
            <svg
              className="rb-studio-bp-edges"
              width={layout.width}
              height={layout.height}
            >
              <defs>
                <marker id="rb-studio-bp-arrow-jump" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="var(--rb-accent)" />
                </marker>
                <marker id="rb-studio-bp-arrow-choice" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="#f59e0b" />
                </marker>
                <marker id="rb-studio-bp-arrow-call" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="#06b6d4" />
                </marker>
                <marker id="rb-studio-bp-arrow-drag" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                  <path d="M 0 0 L 8 4 L 0 8 z" fill="#22c55e" />
                </marker>
              </defs>

              {layout.edges.map((edge) => {
                const wireType = normalizeWireKind(edge.kind);
                const hovered = hoveredEdgeKey === edge.key;
                const showPill = hovered || Boolean(edge.label);
                return (
                  <g
                    key={edge.key}
                    className="rb-studio-bp-edge-group"
                    data-hovered={hovered ? 'true' : 'false'}
                    onMouseEnter={() => setHoveredEdgeKey(edge.key)}
                    onMouseLeave={() => setHoveredEdgeKey((prev) => (prev === edge.key ? null : prev))}
                  >
                    <path
                      d={edge.d}
                      className="rb-studio-bp-edge-hit"
                    />
                    <path
                      d={edge.d}
                      className="rb-studio-bp-edge-path"
                      data-kind={wireType}
                      markerEnd={`url(#rb-studio-bp-arrow-${wireType})`}
                    />
                    {showPill ? (
                      <foreignObject
                        x={edge.lx - 76}
                        y={edge.ly - 13}
                        width={152}
                        height={26}
                        style={{ overflow: 'visible', pointerEvents: 'none' }}
                      >
                        <div
                          className="rb-studio-bp-edge-pill-wrap"
                          onMouseEnter={() => setHoveredEdgeKey(edge.key)}
                          onMouseLeave={() => setHoveredEdgeKey((prev) => (prev === edge.key ? null : prev))}
                        >
                          <div
                            className="rb-studio-bp-edge-pill"
                            data-kind={wireType}
                            title={edge.label || pinDisplayText('', wireType)}
                          >
                            {edge.label ? (
                              <span className="rb-studio-bp-edge-pill-text">{edge.label}</span>
                            ) : null}
                            {hovered && onDisconnectEdge ? (
                              <button
                                type="button"
                                className="rb-studio-bp-edge-del"
                                aria-label={t('studio_bp_disconnect')}
                                title={t('studio_bp_disconnect')}
                                onClick={(e) => handleDisconnect(e, edge)}
                              >
                                <X size={10} strokeWidth={2.6} />
                              </button>
                            ) : null}
                          </div>
                        </div>
                      </foreignObject>
                    ) : null}
                  </g>
                );
              })}

              {/* 拖拽中的实时橡皮筋预览连线 */}
              {wireDrag && dragPreviewPath ? (
                <path
                  d={dragPreviewPath}
                  className="rb-studio-bp-wire-preview"
                  data-snapped={wireDrag.hoverTargetId ? 'true' : 'false'}
                  markerEnd="url(#rb-studio-bp-arrow-drag)"
                />
              ) : null}
            </svg>

            {/* 虚幻 5 蓝图节点卡片层 */}
            {layout.nodes.map((node) => {
              const selected = node.id === selectedNodeId;
              const isDropTarget = wireDrag?.hoverTargetId === node.id;
              const isWireSource = wireDrag?.fromId === node.id;
              const preview = previewTextForNode(node);
              const showImg = Boolean(node.background_image) && !brokenImages[node.background_image];

              return (
                <div
                  key={node.id}
                  data-node-id={node.id}
                  role="button"
                  tabIndex={0}
                  className="rb-studio-bp-node"
                  data-role={node.role}
                  data-selected={selected ? 'true' : 'false'}
                  data-drop-target={isDropTarget ? 'true' : 'false'}
                  data-wire-source={isWireSource ? 'true' : 'false'}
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
                    if ((e.target as HTMLElement).closest('button, .rb-studio-bp-pin-drag-row')) return;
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
                  {/* 左侧输入执行引脚（精确对齐 node.inputPinYOffset） */}
                  <span
                    className="rb-studio-bp-pin rb-studio-bp-pin-in"
                    data-active={isDropTarget ? 'true' : 'false'}
                    style={{ top: node.inputPinYOffset }}
                    title={t('studio_bp_pin_in_tip')}
                  >
                    <ExecPinSvg filled={edges.some((e) => e.to === node.id) || isDropTarget} />
                  </span>

                  {/* 角色彩色标题栏（精确高度 HEADER_H = 30） */}
                  <div
                    className="rb-studio-bp-node-head"
                    data-role={node.role}
                    style={{ height: BLUEPRINT_METRICS.HEADER_H }}
                  >
                    <span className="rb-studio-bp-node-role">
                      <RoleIcon role={node.role} />
                      <span>{t(roleLabelKey(node.role))}</span>
                    </span>
                    <span className="rb-studio-bp-node-id" title={node.id}>
                      {node.id}
                    </span>
                  </div>

                  {/* 场景背景缩略图与首句台词预览（精确高度 BANNER_H = 68） */}
                  <div
                    className="rb-studio-bp-node-banner"
                    style={{ height: BLUEPRINT_METRICS.BANNER_H }}
                  >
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
                        <Sparkles size={13} />
                        <span>{node.background_tag || node.file}</span>
                      </div>
                    )}
                    <div className="rb-studio-bp-node-banner-scrim">
                      <span className="rb-studio-bp-node-preview" title={preview || undefined}>
                        {preview || t('studio_blk_empty_scene')}
                      </span>
                    </div>
                  </div>

                  {/* 输出执行引脚区（精确高度 PIN_PAD_Y + rows * PIN_ROW_H + PIN_PAD_Y） */}
                  <div
                    className="rb-studio-bp-pins"
                    style={{
                      paddingTop: BLUEPRINT_METRICS.PIN_PAD_Y,
                      paddingBottom: BLUEPRINT_METRICS.PIN_PAD_Y,
                    }}
                  >
                    {node.pinRows.map((pin) => {
                      const pinKind = normalizeWireKind(pin.kind);
                      return (
                        <div
                          key={pin.key}
                          className="rb-studio-bp-pin-row"
                          data-kind={pinKind}
                          style={{ height: BLUEPRINT_METRICS.PIN_ROW_H }}
                        >
                          <span className="rb-studio-bp-pin-label" title={`${pinDisplayText(pin.label, pinKind)} → ${pin.to}`}>
                            {pinDisplayText(pin.label, pinKind)}
                          </span>
                          <span className="rb-studio-bp-pin rb-studio-bp-pin-out" data-kind={pinKind}>
                            <ExecPinSvg filled />
                          </span>
                        </div>
                      );
                    })}

                    {/* 可拖出新连线的交互引脚行 */}
                    <div
                      className="rb-studio-bp-pin-row rb-studio-bp-pin-drag-row"
                      data-disabled={!onConnectNodes ? 'true' : 'false'}
                      style={{ height: BLUEPRINT_METRICS.PIN_ROW_H }}
                      title={t('studio_bp_drag_pin_tip')}
                      onMouseDown={(e) => startWireDrag(e, node)}
                    >
                      <span className="rb-studio-bp-pin-new-label">
                        {t('studio_bp_pin_new')}
                      </span>
                      <span className="rb-studio-bp-pin rb-studio-bp-pin-out rb-studio-bp-pin-new">
                        <ExecPinSvg />
                      </span>
                    </div>
                  </div>

                  {/* 底部操作条（精确高度 FOOTER_H = 34） */}
                  <div
                    className="rb-studio-bp-node-actions"
                    style={{ height: BLUEPRINT_METRICS.FOOTER_H }}
                    onClick={(e) => e.stopPropagation()}
                    onDoubleClick={(e) => e.stopPropagation()}
                  >
                    <span className="rb-studio-bp-node-count">
                      <MessageSquareText size={11} />
                      <span>{node.dialogue_count}</span>
                    </span>
                    <div className="rb-studio-bp-node-btn-group">
                      <Button
                        size="small"
                        type="primary"
                        ghost
                        icon={<Pencil size={11} />}
                        onClick={() => onOpenNodeEditor(node)}
                      >
                        {t('studio_bp_card_edit')}
                      </Button>
                      <Button
                        size="small"
                        icon={<Play size={11} />}
                        onClick={() => onPlayNode(node)}
                      >
                        {t('studio_bp_card_play')}
                      </Button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="rb-studio-bp-hint">{t('studio_bp_drag_hint_ue')}</div>

      {/* 拖线连接确认弹窗 */}
      <Modal
        open={Boolean(pendingWire)}
        title={pendingWire ? tf('studio_bp_wire_modal_title', { from: pendingWire.from, to: pendingWire.to }) : ''}
        okText={t('studio_bp_wire_confirm')}
        cancelText={t('studio_cancel')}
        confirmLoading={wireBusy}
        onCancel={() => setPendingWire(null)}
        onOk={() => void handleConfirmWire()}
      >
        <div className="rb-studio-form">
          <div className="rb-studio-field">
            <label>{t('studio_bp_connect_kind')}</label>
            <Radio.Group value={wireKind} onChange={(e) => setWireKind(e.target.value)}>
              <Radio value="choice">{t('studio_bp_connect_choice')}</Radio>
              <Radio value="jump">{t('studio_bp_connect_jump')}</Radio>
            </Radio.Group>
            <span className="rb-studio-field-help">{t('studio_bp_connect_tip')}</span>
          </div>
          {wireKind === 'choice' ? (
            <div className="rb-studio-field">
              <label htmlFor="studio-bp-wire-label">{t('studio_bp_choice_label')}</label>
              <Input
                id="studio-bp-wire-label"
                value={wireChoiceText}
                placeholder={pendingWire?.to || t('studio_bp_choice_label_placeholder')}
                onChange={(e) => setWireChoiceText(e.target.value)}
                onPressEnter={() => void handleConfirmWire()}
              />
            </div>
          ) : null}
        </div>
      </Modal>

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
