import type { BriefContent, FieldError, P105Catalogs, SpotCatalogItem } from "./types";

function disciplineLabel(code: string, catalogs: P105Catalogs | null): string {
  return catalogs?.disciplines.find((d) => d.code === code)?.label_ru ?? code;
}

export function validateCompatibility(
  content: BriefContent,
  catalogs: P105Catalogs | null,
  spots: SpotCatalogItem[],
): FieldError[] {
  const errors: FieldError[] = [];
  if (!content.towing_method) return errors;

  for (const p of content.program_items) {
    const meta = catalogs?.disciplines.find((d) => d.code === p.discipline);
    const allowed = meta?.towing_methods;
    if (allowed?.length && !allowed.includes(content.towing_method)) {
      const name = disciplineLabel(p.discipline, catalogs);
      const currentRu = content.towing_method === "boat" ? "Катер" : "Электротяга";
      const needRu = allowed.includes("boat") ? "Катер" : "Электротяга";
      errors.push({
        step: 2,
        field: `compat-disc-${p.program_item_id || p.discipline}`,
        msg: `Дисциплина «${name}» несовместима со способом буксировки «${currentRu}». Укажите «${needRu}» на шаге 1 или измените программу.`,
        blocks: true,
      });
    }
  }

  if (content.venue_source === "spotmap" && content.spot_id && content.installation_id) {
    const spot = spots.find((s) => s.spot_id === content.spot_id);
    const inst = spot?.installations.find((i) => i.installation_id === content.installation_id);
    if (inst?.towing_method && inst.towing_method !== content.towing_method) {
      errors.push({
        step: 3,
        field: "installation_id",
        msg: `Установка «${inst.label_ru}» не подходит для выбранного способа буксировки.`,
        blocks: true,
      });
    }
  }

  return errors;
}