/** Presentation only: an absent value must never be treated as a negative. */
export function medicalStatus(value: unknown): "present" | "absent" | "unknown" {
  if (value === true) return "present";
  if (value === false) return "absent";
  return "unknown";
}

export function medicalSummary(
  items: ReadonlyArray<{ has_medical_cert?: boolean | null }>,
): string {
  if (items.some((item) => medicalStatus(item.has_medical_cert) === "unknown")) {
    return "Сведения о справках доступны не полностью.";
  }
  const present = items.filter((item) => item.has_medical_cert === true).length;
  return `Медсправка: ${present} из ${items.length} (без ссылок в публичном списке).`;
}
