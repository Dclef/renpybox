import type { StudioAssets, StudioBlueprintEdge, StudioBlueprintNode, StudioCharacter } from '../../types';
import type { StagePreviewState } from './studioView.mjs';

export interface StudioMenuChoice {
  id: string;
  text: string;
  action: 'jump' | 'call' | 'return' | 'say' | 'raw';
  target: string;
  replyText: string;
  rawLines: string[];
}

export type StudioBlock =
  | { id: string; type: 'scene'; tag: string; transition: string }
  | { id: string; type: 'show'; tag: string; position: string; transition: string }
  | { id: string; type: 'hide'; tag: string }
  | { id: string; type: 'music'; path: string; fadein: string }
  | { id: string; type: 'stop_music'; fadeout: string }
  | { id: string; type: 'dialogue'; speaker: string; text: string }
  | { id: string; type: 'menu'; choices: StudioMenuChoice[] }
  | { id: string; type: 'jump'; target: string }
  | { id: string; type: 'call'; target: string }
  | { id: string; type: 'pause'; duration: string }
  | { id: string; type: 'return' }
  | { id: string; type: 'raw'; code: string };

export interface StudioScene {
  id: string;
  params: string;
  line: number;
  blocks: StudioBlock[];
  trailingLines: string[];
}

export interface StudioSceneGraph {
  preamble: string;
  scenes: StudioScene[];
}

export type BlueprintNodeRole = 'entry' | 'branch' | 'ending' | 'orphan' | 'scene';

export interface BlueprintPinRow {
  key: string;
  index: number;
  to: string;
  kind: StudioBlueprintEdge['kind'];
  label: string;
  yOffset: number;
}

export interface PositionedBlueprintNode extends StudioBlueprintNode {
  x: number;
  y: number;
  width: number;
  height: number;
  role: BlueprintNodeRole;
  inputPinX: number;
  inputPinY: number;
  inputPinYOffset: number;
  newPinX: number;
  newPinY: number;
  newPinYOffset: number;
  pinRows: BlueprintPinRow[];
}

export interface LaidBlueprintEdge extends StudioBlueprintEdge {
  pinIndex: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  d: string;
  lx: number;
  ly: number;
  key: string;
}

export interface StudioBlueprintLayout {
  nodes: PositionedBlueprintNode[];
  edges: LaidBlueprintEdge[];
  width: number;
  height: number;
}

export const BLUEPRINT_METRICS: Readonly<{
  NODE_W: number;
  HEADER_H: number;
  BANNER_H: number;
  PIN_PAD_Y: number;
  PIN_ROW_H: number;
  FOOTER_H: number;
  GAP_X: number;
  GAP_Y: number;
  PAD: number;
}>;

export function makeBlockId(prefix?: string): string;
export function parseScriptToSceneGraph(content: string): StudioSceneGraph;
export function serializeBlock(block: StudioBlock): string[];
export function serializeSceneGraphToScript(graph: StudioSceneGraph): string;
export function createDefaultBlock(
  type: StudioBlock['type'],
  defaults?: { speaker?: string; text?: string; tag?: string; transition?: string; position?: string; path?: string; target?: string; code?: string },
): StudioBlock;
export function computeStageFromBlocks(
  blocks: readonly StudioBlock[],
  activeIndex: number,
  characters?: readonly StudioCharacter[],
  assets?: StudioAssets | null,
  sceneId?: string,
): StagePreviewState;
export function layoutStudioBlueprint(
  nodes: readonly StudioBlueprintNode[],
  edges: readonly StudioBlueprintEdge[],
  savedPositions?: Record<string, { x: number; y: number }> | null,
): StudioBlueprintLayout;
export function connectNodeBlocks(
  blocks: readonly StudioBlock[],
  targetId: string,
  kind?: 'jump' | 'choice',
  choiceText?: string,
): StudioBlock[];
export function disconnectEdgeFromBlocks(
  blocks: readonly StudioBlock[],
  edge: Pick<StudioBlueprintEdge, 'from' | 'to' | 'kind' | 'label'>,
): { blocks: StudioBlock[]; removed: boolean };
export function sanitizeLabelId(rawName: string): string;
export function previewTextForNode(node: Pick<StudioBlueprintNode, 'preview_text'> | null | undefined): string;
