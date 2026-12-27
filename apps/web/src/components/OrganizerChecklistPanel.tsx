"use client";

import { useEffect, useState } from "react";
import {
  ApiError,
  OrganizerChecklistItemOut,
  getEventPreview,
  listOrganizerChecklist,
  updateOrganizerChecklistItem,
} from "@/lib/api";

const STATUS_LABELS: Record<string, string> = {
  not_started: "Не начато",
  in_progress: "В работе",
  in_review: "На проверке",
  confirmed: "Подтверждено",
  not_applicable: "Не применимо",
};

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

  useEffect(() => {
    if (!token || !canModerate) return;
    listOrganizerChecklist(token, eventId)
      .then((data) => setItems(data.items))
      .catch((err) => setError(err instanceof ApiError ? err.message : "Не удалось загрузить чек-лист организатора"));
  }, [eventId, token, canModerate]);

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
    <section style={{ marginTop: "1.5rem" }}>
      <h2>Чек-лист организатора ({items.filter((i) => i.status === "confirmed").length}/{items.length || 73})</h2>
      <p>
        Экземпляр соревнования. Отметки сайта показаны как пожелания и не равны статусу «Подтверждено».
        Метка critical — приоритет подготовки, не юридическая норма.
      </p>
      <p>
        <button type="button" className="btn btnSecondary btnSm" onClick={() => void openPreview("official")}>
          Предпросмотр официальный
        </button>{" "}
        <button type="button" className="btn btnSecondary btnSm" onClick={() => void openPreview("sport")}>
          Предпросмотр спортивный
        </button>{" "}
        <button type="button" className="btn btnSecondary btnSm" onClick={() => void openPreview("spectator")}>
          Предпросмотр зрительский
        </button>
      </p>
      {error ? <p role="alert">{error}</p> : null}
      {previewKind ? (
        <pre style={{ whiteSpace: "pre-wrap", maxHeight: 240, overflow: "auto" }}>
          {previewKind}: {previewText}
        </pre>
      ) : null}
      <ul>
        {items.map((item) => (
          <li key={item.id} style={{ marginBottom: "0.75rem" }}>
            <strong>{item.title}</strong>
            <div>
              {STATUS_LABELS[item.status] || item.status}
              {item.imported_wish ? " · пожелание с сайта" : ""}
              {item.priority === "critical" ? " · критично для подготовки" : ""}
            </div>
            {item.comment ? <div>{item.comment}</div> : null}
            {canModerate ? (
              <div
                role="group"
                aria-label={`Статус: ${item.title}`}
                style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginTop: "0.4rem" }}
              >
                {Object.entries(STATUS_LABELS).map(([status, label]) => {
                  const selected = item.status === status;
                  return (
                    <button
                      key={status}
                      type="button"
                      className={`btn btnSm ${selected ? "btnPrimary" : "btnSecondary"}`}
                      aria-pressed={selected}
                      onClick={() => void setStatus(item, status)}
                    >
                      {label}
                    </button>
                  );
                })}
              </div>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
