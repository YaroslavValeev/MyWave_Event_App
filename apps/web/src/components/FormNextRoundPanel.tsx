"use client";

import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  SportRoundOut,
  formNextRoundFromPlaces,
  getStoredToken,
  listSportRounds,
} from "@/lib/api";
import { labelOf, ROUND_KIND_LABELS } from "@/lib/labels";

type Props = {
  eventId: number | string;
  canModerate: boolean;
  participantCount: number;
  onDone?: () => void;
};

const TARGET_OPTIONS = [
  { kind: "semifinal", title: "Полуфинал", codePrefix: "sf" },
  { kind: "final", title: "Финал", codePrefix: "f" },
  { kind: "quarterfinal", title: "Четвертьфинал", codePrefix: "qf" },
  { kind: "lcq", title: "Последний шанс", codePrefix: "lcq" },
] as const;

export function FormNextRoundPanel({ eventId, canModerate, participantCount, onDone }: Props) {
  const [rounds, setRounds] = useState<SportRoundOut[]>([]);
  const [sourceId, setSourceId] = useState("");
  const [targetKind, setTargetKind] = useState<(typeof TARGET_OPTIONS)[number]["kind"]>("final");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    const token = getStoredToken();
    if (!token) return;
    try {
      const items = await listSportRounds(token, eventId);
      setRounds(items);
      if (!sourceId && items[0]) setSourceId(String(items[0].id));
    } catch {
      setRounds([]);
    }
  }, [eventId, sourceId]);

  useEffect(() => {
    void reload();
  }, [reload]);

  if (!canModerate) return null;

  async function onFormNext() {
    const token = getStoredToken();
    if (!token || !sourceId) return;
    const source = rounds.find((r) => String(r.id) === sourceId);
    if (!source) {
      setError("Выберите исходный круг");
      return;
    }
    const target = TARGET_OPTIONS.find((t) => t.kind === targetKind) ?? TARGET_OPTIONS[0];
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const out = await formNextRoundFromPlaces(token, eventId, {
        source_sport_round_id: Number(sourceId),
        target_round_kind: target.kind,
        code: `${target.codePrefix}-${Date.now().toString(36).slice(-4)}`,
        title_ru: target.title,
        rules_pack_id: source.rules_pack_id,
        bracket_pack_id: source.bracket_pack_id || "RU_808_APP_B_DRAFT",
        participant_count: Math.max(1, participantCount),
      });
      setMessage(
        `Сформирован круг «${target.title}»: прошло ${out.advanced_participant_ids.length}, групп ${out.heat_ids.length}.`,
      );
      await reload();
      onDone?.();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось сформировать следующий круг");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" style={{ marginTop: "1rem" }} aria-label="Следующий круг">
      <h2 style={{ fontSize: "1rem", margin: "0 0 0.5rem" }}>Сформировать следующий круг</h2>
      <p style={{ margin: "0 0 0.75rem", opacity: 0.8, fontSize: "0.9rem" }}>
        По утверждённым местам исходного круга. Без мест операция не выполнится.
      </p>
      {rounds.length === 0 ? (
        <p style={{ margin: 0, opacity: 0.75 }}>Круги ещё не созданы.</p>
      ) : (
        <div style={{ display: "grid", gap: "0.5rem" }}>
          <label htmlFor="form-next-source">
            Исходный круг
            <select
              id="form-next-source"
              value={sourceId}
              onChange={(e) => setSourceId(e.target.value)}
              style={{ display: "block", width: "100%", marginTop: 4 }}
            >
              {rounds.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.title_ru || labelOf(ROUND_KIND_LABELS, r.round_kind) || r.code} (#{r.id})
                </option>
              ))}
            </select>
          </label>
          <label htmlFor="form-next-target">
            Целевой круг
            <select
              id="form-next-target"
              value={targetKind}
              onChange={(e) => setTargetKind(e.target.value as typeof targetKind)}
              style={{ display: "block", width: "100%", marginTop: 4 }}
            >
              {TARGET_OPTIONS.map((t) => (
                <option key={t.kind} value={t.kind}>
                  {t.title}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="btn btnPrimary"
            disabled={busy || !sourceId}
            onClick={() => void onFormNext()}
          >
            {busy ? "Формируем…" : "Сформировать следующий круг"}
          </button>
        </div>
      )}
      {message ? (
        <p role="status" style={{ marginTop: "0.75rem", color: "var(--mw-ok, #0a7)" }}>
          {message}
        </p>
      ) : null}
      {error ? (
        <p role="alert" style={{ marginTop: "0.75rem", color: "var(--mw-danger, #b00)" }}>
          {error}
        </p>
      ) : null}
    </section>
  );
}
