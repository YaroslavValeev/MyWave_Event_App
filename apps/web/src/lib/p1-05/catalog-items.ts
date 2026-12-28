import type { CatalogOption, SuggestionItem } from "./types";

export function optionKey(opt: CatalogOption): string {
  if (opt.code) return `c:${opt.code}`;
  return `a:${opt.label_ru}`;
}

export function catalogOptionFromSuggestion(item: SuggestionItem): CatalogOption {
  return { code: item.code, label_ru: item.label_ru, source: "catalog" };
}

export function assumptionOption(label: string): CatalogOption {
  return { code: null, label_ru: label.trim(), source: "assumption" };
}

export function labelsFromOptions(items: CatalogOption[]): string[] {
  return items.map((o) => o.label_ru).filter(Boolean);
}

export function isOptionSelected(items: CatalogOption[], suggestion: SuggestionItem): boolean {
  return items.some((o) => o.code === suggestion.code || o.label_ru === suggestion.label_ru);
}

export function toggleSuggestion(
  items: CatalogOption[],
  suggestion: SuggestionItem,
): CatalogOption[] {
  if (isOptionSelected(items, suggestion)) {
    return items.filter((o) => o.code !== suggestion.code && o.label_ru !== suggestion.label_ru);
  }
  return [...items, catalogOptionFromSuggestion(suggestion)];
}

export function addAssumption(items: CatalogOption[], raw: string): CatalogOption[] {
  const label = raw.trim();
  if (!label) return items;
  const opt = assumptionOption(label);
  if (items.some((o) => optionKey(o) === optionKey(opt))) return items;
  return [...items, opt];
}

export function removeOption(items: CatalogOption[], key: string): CatalogOption[] {
  return items.filter((o) => optionKey(o) !== key);
}