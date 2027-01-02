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

export interface PositionedBlueprintNode extends StudioBlueprintNode {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface LaidBlueprintEdge extends StudioBlueprintEdge {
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
export function sanitizeLabelId(rawName: string): string;
export function previewTextForNode(node: Pick<StudioBlueprintNode, 'preview_text'> | null | undefined): string;
