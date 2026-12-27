"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ApiError,
  Scoreboard,
  getApiBaseUrl,
  getScoreboard,
  getStoredToken,
} from "@/lib/api";
import {
  countRunFlags,
  runFlagLabel,
  runFlagTone,
  sortScoreboardEntries,
} from "@/lib/scoreboard-flags";
import styles from "./LiveScoreboardPanel.module.css";

type LiveScoreboardPanelProps = {
  eventId: string;
  includeUnofficial?: boolean;
};

export function LiveScoreboardPanel({
  eventId,
  includeUnofficial = false,
}: LiveScoreboardPanelProps) {
  const [scoreboard, setScoreboard] = useState<Scoreboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [usePolling, setUsePolling] = useState(includeUnofficial);
  const [hideDnsDnf, setHideDnsDnf] = useState(false);

  const load = useCallback(async () => {
    try {
      const payload = await getScoreboard(
        eventId,
        includeUnofficial,
        getStoredToken(),
      );
      setScoreboard(payload);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось обновить табло");
    }
  }, [eventId, includeUnofficial]);

  useEffect(() => {
    setUsePolling(includeUnofficial);
    void load();

    if (includeUnofficial || typeof EventSource === "undefined") {
      setUsePolling(true);
      return;
    }

    const stream = new EventSource(
      `${getApiBaseUrl()}/api/v1/events/${eventId}/scoreboard/stream`,
    );
    const onScoreboard = (event: MessageEvent<string>) => {
      try {
        setScoreboard(JSON.parse(event.data) as Scoreboard);
        setError(null);
      } catch {
        setUsePolling(true);
      }
    };
    stream.addEventListener("scoreboard", onScoreboard as EventListener);
    stream.onerror = () => {
      stream.close();
      setUsePolling(true);
    };
    return () => stream.close();
  }, [eventId, includeUnofficial, load]);

  useEffect(() => {
    if (!usePolling) return;
    const timer = window.setInterval(() => void load(), 5_000);
    return () => window.clearInterval(timer);
  }, [load, usePolling]);

  const flagCounts = useMemo(
    () => (scoreboard ? countRunFlags(scoreboard.entries) : { dns: 0, dnf: 0 }),
    [scoreboard],
  );

  const visibleEntries = useMemo(() => {
    if (!scoreboard) return [];
    const sorted = sortScoreboardEntries(scoreboard.entries);
    if (!hideDnsDnf) return sorted;
    return sorted.filter((entry) => {
      const tone = runFlagTone(entry.run_flag);
      return tone !== "dns" && tone !== "dnf";
    });
  }, [scoreboard, hideDnsDnf]);

  const latestUpdatedAt = useMemo(() => {
    if (!scoreboard?.entries.length) return null;
    let latest: string | null = null;
    for (const entry of scoreboard.entries) {
      if (!entry.updated_at) continue;
      if (!latest || entry.updated_at > latest) latest = entry.updated_at;
    }
    return latest;
  }, [scoreboard]);

  const revisionHint = scoreboard?.revision
    ? latestUpdatedAt
      ? `обновлено ${new Date(latestUpdatedAt).toLocaleTimeString("ru-RU", {
          hour: "2-digit",
          minute: "2-digit",
        })}`
      : "актуально"
    : null;

  return (
    <section className={styles.panel} aria-labelledby="scoreboard-title">
      <div className={styles.heading}>
        <div>
          <h2 id="scoreboard-title">Табло результатов</h2>
          <p>
            Обновляется автоматически
            {flagCounts.dns || flagCounts.dnf
              ? ` · DNS: ${flagCounts.dns} · DNF: ${flagCounts.dnf}`
              : ""}
          </p>
        </div>
        {revisionHint ? (
          <span className={styles.revisionMeta} title={`Ревизия ${scoreboard?.revision}`}>
            {revisionHint}
          </span>
        ) : null}
      </div>

      {(flagCounts.dns > 0 || flagCounts.dnf > 0) && (
        <label className={styles.filter}>
          <input
            type="checkbox"
            checked={hideDnsDnf}
            onChange={(e) => setHideDnsDnf(e.target.checked)}
          />
          Скрыть DNS/DNF
        </label>
      )}

      {error ? <p className={styles.error} role="alert">{error}</p> : null}
      {!scoreboard && !error ? <p className={styles.muted}>Загрузка табло…</p> : null}

      {scoreboard ? (
        visibleEntries.length ? (
          <div className={styles.tableWrap}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th scope="col">Место</th>
                  <th scope="col">Участник</th>
                  <th scope="col">Балл</th>
                  <th scope="col">Статус</th>
                </tr>
              </thead>
              <tbody>
                {visibleEntries.map((entry) => {
                  const tone = runFlagTone(entry.run_flag);
                  const flagClass =
                    tone === "dns"
                      ? styles.runFlagDns
                      : tone === "dnf"
                        ? styles.runFlagDnf
                        : styles.unofficial;
                  return (
                    <tr
                      key={entry.result_id}
                      className={tone === "dns" || tone === "dnf" ? styles.flaggedRow : undefined}
                    >
                      <td className={styles.place}>{entry.place ?? "—"}</td>
                      <td>{entry.display_name}</td>
                      <td className={styles.score}>
                        {tone === "dns" || tone === "dnf" ? "—" : (entry.score ?? "—")}
                      </td>
                      <td>
                        {entry.run_flag ? (
                          <span className={flagClass}>{runFlagLabel(entry.run_flag)}</span>
                        ) : (
                          <span className={entry.official ? styles.official : styles.unofficial}>
                            {entry.official ? "официальный" : "предварительный"}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className={styles.empty}>
            {hideDnsDnf ? "После фильтра DNS/DNF строк не осталось." : "Результатов для табло пока нет."}
          </p>
        )
      ) : null}

      {scoreboard && (flagCounts.dns > 0 || flagCounts.dnf > 0) ? (
        <p className={styles.note}>DNS/DNF берутся из стартового списка.</p>
      ) : null}
    </section>
  );
}
