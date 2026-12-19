export const DEFAULT_IMPORT_FIELDS: string[];
export const IMPORT_FIELD_LABEL_KEYS: Record<string, string>;
export const WORLDBOOK_EDIT_FIELDS: string[];

export function asStringRecord(value?: unknown): Record<string, string>;
export function initialMappingFromPreview(preview?: {
  mapping?: unknown;
  suggested_mapping?: unknown;
} | null): Record<string, string>;
export function mappingPayload(headers?: unknown, mapping?: unknown): Record<string, string>;
export function mappingJson(headers?: unknown, mapping?: unknown): string;
export function supportedImportFields(preview?: { supported_fields?: unknown } | null): string[];
export function usedImportFields(mapping?: unknown, exceptHeader?: string): Set<string>;
export function draftKey(card?: unknown, index?: number): string;
export function cardFieldText(card?: unknown, field?: string): string;
export function applyCardField(card: Record<string, unknown>, field: string, text: string): Record<string, unknown>;
export function selectedDraftCards(
  drafts?: Array<Record<string, unknown>> | null,
  selectedKeys?: Iterable<string> | null,
): Array<Record<string, unknown>>;
export function namedDraftCards(cards?: Array<Record<string, unknown>> | null): Array<Record<string, unknown>>;
export function allDraftKeys(drafts?: Array<Record<string, unknown>> | null): string[];
