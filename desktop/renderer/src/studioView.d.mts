import type { StudioLabel } from './types';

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
