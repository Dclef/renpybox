import type { StudioAssets, StudioAssetItem, StudioCharacter, StudioLabel } from '../../types';

export type StudioSnippetKind =
  | 'dialogue'
  | 'menu'
  | 'scene'
  | 'show'
  | 'label'
  | 'music'
  | 'font';

export interface StudioSnippetOptions {
  speaker?: string;
  text?: string;
  tag?: string;
  name?: string;
  path?: string;
}

export interface StudioInsertResult {
  content: string;
  selectionStart: number;
  selectionEnd: number;
}

export interface StageBackground {
  tag: string;
  imagePath: string | null;
  color: string | null;
}

export interface StageSprite {
  baseTag: string;
  tag: string;
  position: 'left' | 'center' | 'right';
  imagePath: string | null;
}

export interface StageDialogue {
  speakerVar: string | null;
  speakerName: string | null;
  speakerColor: string | null;
  text: string;
}

export interface StagePreviewState {
  activeLabel: string | null;
  background: StageBackground | null;
  sprites: StageSprite[];
  music: string | null;
  dialogue: StageDialogue | null;
  choices: string[];
  transition: string | null;
}

export function parseLabelsFromText(content: string): StudioLabel[];

export function findActiveLabelAtLine(
  labels: readonly StudioLabel[],
  lineNumber: number,
): StudioLabel | null;

export function lineNumberAtOffset(text: string, offset: number): number;

export function lineOffsetForLineNumber(
  text: string,
  lineNumber: number,
): { start: number; end: number };

export function buildSnippet(
  kind: StudioSnippetKind,
  options?: StudioSnippetOptions,
): string;

export function insertAtRange(
  text: string,
  start: number,
  end: number,
  snippet: string,
): StudioInsertResult;

export function normalizeLintFilePath(filePath: string | null | undefined): string | null;

export function formatFileSize(bytes: number): string;

export function stripRenpyTextTags(text: string): string;

export function resolveImageAsset(
  tag: string,
  images: readonly StudioAssetItem[],
): StudioAssetItem | null;

export function computeStagePreviewState(
  scriptContent: string,
  cursorLine: number,
  characters?: readonly StudioCharacter[],
  assets?: StudioAssets | null,
): StagePreviewState;

