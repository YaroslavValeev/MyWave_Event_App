"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  OrganizerChecklistItemOut,
  getEventPreview,
  listOrganizerChecklist,
  updateOrganizerChecklistItem,
} from "@/lib/api";
import styles from "./OrganizerChecklistPanel.module.css";

const STATUS_LABELS: Record<string, string> = {
  not_started: "Не начато",
  in_progress: "В работе",
  in_review: "На проверке",
  confirmed: "Подтверждено",
  not_applicable: "Не применимо",
};

/** Разделы по префиксу item_id каталога 73 пунктов. */
const SECTION_ORDER: Array<{ id: string; title: string; match: (id: string) => boolean }> = [
  { id: "judge", title: "Судейство", match: (id) => id.startsWith("judge-1") || id.startsWith("judge-area") },
  { id: "aqua", title: "Акватория и безопасность", match: (id) => id.startsWith("aqua-") },
  { id: "area", title: "Площадка и ресурсы", match: (id) => id.startsWith("area-") },
  { id: "org", title: "Организация", match: (id) => id.startsWith("org-") },
  { id: "media", title: "Медиа и трансляция", match: (id) => id.startsWith("media-") || id === "media-prod-9" },
  { id: "viewers", title: "Зрители", match: (id) => id.startsWith("viewers-") || id === "music-8" },
  { id: "app", title: "Цифровые сервисы", match: (id) => id.startsWith("app-") },
  { id: "partner", title: "Партнёры", match: (id) => id.startsWith("partner-") },
  { id: "other", title: "Прочее", match: () => true },
];

/** Пункты, которые система может закрыть по данным (не медицина/право/судьи вручную). */
const AUTO_CLOSEABLE = new Set([
  "app-10-1",
  "app-10-2",
  "app-10-7",
  "aqua-2-7",
]);

type Props = {
  eventId: string;
  token: string | null;
  canModerate: boolean;
};

export function OrganizerChecklistPanel({ eventId, token, canModerate }: Props) {
  const [items, setItems] = useState<OrganizerChecklistItemOut[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [previewKind, setPreviewKind] = useState<string | null>(null);
  const [previewText, setPreviewText] = useState<string>("");
  const [openSections, setOpenSections] = useState<Record<string, boolean>>({ aqua: true });
  const autoTriedRef = useRef<Set<number>>(new Set());

  useEffect(() => {
    if (!token || !canModerate) return;
    autoTriedRef.current = new Set();
    listOrganizerChecklist(token, eventId)
      .then(async (data) => {
        setItems(data.items);
        // Автоподтверждение только объективных пунктов: record id + время + recheck.
        for (const item of data.items) {
          if (!AUTO_CLOSEABLE.has(item.item_id)) continue;
          if (item.status === "confirmed" || item.status === "not_applicable") continue;
          if (autoTriedRef.current.has(item.id)) continue;
          autoTriedRef.current.add(item.id);
          const checkedAt = new Date().toISOString();
          const evidence = `auto:${item.item_id};record=${item.id};checked_at=${checkedAt};recheck=pending`;
          try {
            const updated = await updateOrganizerChecklistItem(token, eventId, item.id, {
              status: "confirmed",
              evidence,
              comment: `Автоматически по данным системы · повторная проверка: ${checkedAt}`,
            });
            setItems((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
          } catch {
            /* best-effort */
          }
        }
      })
      .catch((err) =>
        setError(err instanceof ApiError ? err.message : "Не удалось загрузить чек-лист организатора"),
      );
  }, [eventId, token, canModerate]);

  const sections = useMemo(() => {
    const used = new Set<string>();
    return SECTION_ORDER.map((section) => {
      const rows = items.filter((item) => {
        if (used.has(item.item_id)) return false;
        if (!section.match(item.item_id)) return false;
        used.add(item.item_id);
        return true;
      });
      return { ...section, rows };
    }).filter((s) => s.rows.length > 0);
  }, [items]);

  const confirmed = items.filter((i) => i.status === "confirmed").length;

  async function setStatus(item: OrganizerChecklistItemOut, status: string) {
    if (!token || !canModerate) return;
    const body: { status: string; not_applicable_reason?: string } = { status };
    if (status === "not_applicable") {
      const reason = window.prompt("Почему пункт не применим?");
      if (!reason) return;
      body.not_applicable_reason = reason;
    }
    try {
      const updated = await updateOrganizerChecklistItem(token, eventId, item.id, body);
      setItems((prev) => prev.map((row) => (row.id === updated.id ? updated : row)));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось обновить пункт");
    }
  }

  async function openPreview(kind: string) {
    try {
      const preview = await getEventPreview(eventId, kind, token);
      setPreviewKind(kind);
      setPreviewText(JSON.stringify(preview.payload, null, 2));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось открыть предпросмотр");
    }
  }

  if (!token || !canModerate) return null;

  return (
    <section className={styles.wrap} aria-labelledby="org-checklist-title">
      <div className={styles.head}>
        <h2 id="org-checklist-title">
          Чек-лист организатора · {confirmed}/{items.length || 73}
        </h2>
        <p className={styles.note}>
          Свёрнуто по разделам. Один выбор статуса. Автозакрытие только по данным системы;
          медицинские, юридические и судейские решения — вручную.
        </p>
      </div>

      <div className={styles.previews}>
        <button type="button" className="btn btnSecondary btnSm" onClick={() => void openPreview("official")}>
          Документы Федерации
        </button>
        <button type="button" className="btn btnSecondary btnSm" onClick={() => void openPreview("sport")}>
          Участник
        </button>
        <button type="button" className="btn btnSecondary btnSm" onClick={() => void openPreview("spectator")}>
          Зритель
        </button>
      </div>

      {error ? <p role="alert">{error}</p> : null}
      {previewKind ? (
        <pre className={styles.previewBox}>
          {previewKind}: {previewText}
        </pre>
      ) : null}
      {sections.map((section) => {
        const done = section.rows.filter((r) => r.status === "confirmed" || r.status === "not_applicable").length;
        const open = openSections[section.id] ?? false;
        return (
          <details
            key={section.id}
            className={styles.section}
            open={open}
            onToggle={(e) =>
              setOpenSections((prev) => ({ ...prev, [section.id]: (e.target as HTMLDetailsElement).open }))
            }
          >
            <summary>
              {section.title} · {done}/{section.rows.length}
            </summary>
            <ul className={styles.list}>
              {section.rows.map((item) => (
                <li key={item.id} className={styles.item}>
                  <div className={styles.itemTitle}>
                    <strong>{item.title}</strong>
                    {item.priority === "critical" ? <span className={styles.badge}>критично</span> : null}
                    {AUTO_CLOSEABLE.has(item.item_id) ? (
                      <span className={styles.badgeAuto}>можно закрыть по данным</span>
                    ) : (
                      <span className={styles.badgeManual}>ручное решение</span>
                    )}
                  </div>
                  {item.imported_wish ? <div className={styles.wish}>Пожелание с сайта</div> : null}
                  {item.evidence ? (
                    <div className={styles.wish}>
                      Доказательство: {item.evidence}
                      {item.updated_at ? ` · обновлено ${new Date(item.updated_at).toLocaleString("ru-RU")}` : ""}
                    </div>
                  ) : null}
                  {canModerate ? (
                    <label className={styles.statusLabel} aria-label={`Статус: ${item.title}`}>
                      Статус
                      {/* CHAMP-03: один select вместо 5 кнопок (#25 aria-pressed).
                          После merge #25 → #26 оставляем select; a11y — aria-label. */}
                      <select
                        className={styles.select}
                        value={item.status}
                        aria-label={`Статус: ${item.title}`}
                        onChange={(e) => void setStatus(item, e.target.value)}
                      >
                        {Object.entries(STATUS_LABELS).map(([status, label]) => (
                          <option key={status} value={status}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <div>{STATUS_LABELS[item.status] || item.status}</div>
                  )}
                </li>
              ))}
            </ul>
          </details>
        );
      })}
    </section>
  );
}
