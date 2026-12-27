"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import {
  ApiError,
  HeatOut,
  JudgeScoreOut,
  ParticipantOut,
  StartListEntryOut,
  getStoredToken,
  getStoredUser,
  listHeats,
  listJudgeScores,
  listParticipants,
  listStartList,
  submitJudgeScore,
} from "@/lib/api";
import { loginHref } from "@/lib/format";
import { isJudgeRole } from "@/lib/roles";
import styles from "../judge.module.css";

type PlaceDraft = Record<number, string>;

export default function JudgeGroupRankingPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const eventId = params.id;
  const user = getStoredUser();
  const userId = user?.id ?? "";
  const canJudge = Boolean(user && isJudgeRole(user.role));

  const [heats, setHeats] = useState<HeatOut[]>([]);
  const [heatId, setHeatId] = useState<number | null>(null);
  const [startList, setStartList] = useState<StartListEntryOut[]>([]);
  const [participants, setParticipants] = useState<ParticipantOut[]>([]);
  const [scores, setScores] = useState<JudgeScoreOut[]>([]);
  const [attemptNo, setAttemptNo] = useState(1);
  const [places, setPlaces] = useState<PlaceDraft>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const token = getStoredToken();
    if (!token || !user) {
      router.replace(loginHref(`/events/${eventId}/judge/ranking`));
      return;
    }
    if (!canJudge) {
      setError("Рейтинг группы доступен судье и организатору.");
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const [heatItems, parts, judgeScores] = await Promise.all([
          listHeats(token, eventId),
          listParticipants(token, eventId),
          listJudgeScores(token, eventId),
        ]);
        if (cancelled) return;
        setHeats(heatItems);
        setParticipants(parts);
        setScores(judgeScores);
        const firstId = heatItems[0]?.id ?? null;
        setHeatId(firstId);
        if (firstId != null) {
          setStartList(await listStartList(token, eventId, firstId));
        }
        setLoaded(true);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Не удалось загрузить рейтинг группы");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [canJudge, eventId, router, user]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token || heatId == null || !loaded) return;
    let cancelled = false;
    listStartList(token, eventId, heatId)
      .then((items) => {
        if (!cancelled) setStartList(items);
      })
      .catch(() => {
        if (!cancelled) setStartList([]);
      });
    return () => {
      cancelled = true;
    };
  }, [eventId, heatId, loaded]);

  const mySheetsByParticipant = useMemo(() => {
    const map = new Map<number, JudgeScoreOut>();
    for (const sheet of scores) {
      if (heatId != null && sheet.heat_id !== heatId) continue;
      if (sheet.attempt_no !== attemptNo) continue;
      map.set(sheet.participant_id, sheet);
    }
    return map;
  }, [attemptNo, heatId, scores]);

  const allScored =
    startList.length > 0 && startList.every((entry) => mySheetsByParticipant.has(entry.participant_id));

  // Sync place inputs from sheets when heat/attempt changes (not on every keystroke).
  useEffect(() => {
    if (!allScored) {
      setPlaces({});
      return;
    }
    const next: PlaceDraft = {};
    for (const entry of startList) {
      const sheet = mySheetsByParticipant.get(entry.participant_id);
      next[entry.participant_id] = sheet?.judge_placement != null ? String(sheet.judge_placement) : "";
    }
    setPlaces(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [allScored, attemptNo, heatId, startList.length, scores]);

  const rows = useMemo(() => {
    return startList.map((entry) => {
      const athlete = participants.find((p) => p.id === entry.participant_id);
      const sheet = mySheetsByParticipant.get(entry.participant_id);
      return {
        entry,
        name: athlete?.full_name || `Участник ${entry.participant_id}`,
        bib: entry.bib_number,
        total: sheet?.total ?? null,
        hasSheet: Boolean(sheet),
      };
    });
  }, [mySheetsByParticipant, participants, startList]);

  async function onSaveRanking() {
    const token = getStoredToken();
    if (!token || !allScored || heatId == null || busy) return;
    const n = startList.length;
    const used = new Set<number>();
    const ranked: Array<{ participant_id: number; place: number; sheet: JudgeScoreOut }> = [];
    for (const entry of startList) {
      const raw = (places[entry.participant_id] ?? "").trim();
      const place = Number(raw);
      if (raw === "" || !Number.isInteger(place) || place < 1 || place > n) {
        setError(`Укажите уникальные места от 1 до ${n} для всех спортсменов группы.`);
        return;
      }
      if (used.has(place)) {
        setError(`Место ${place} указано дважды. Каждое место — один спортсмен.`);
        return;
      }
      used.add(place);
      const sheet = mySheetsByParticipant.get(entry.participant_id);
      if (!sheet) {
        setError("Нет листа судьи — сначала оцените всех спортсменов группы.");
        return;
      }
      ranked.push({ participant_id: entry.participant_id, place, sheet });
    }

    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const updated: JudgeScoreOut[] = [];
      for (const item of ranked) {
        const saved = await submitJudgeScore(token, eventId, {
          participant_id: item.participant_id,
          heat_id: heatId,
          attempt_no: attemptNo,
          criteria: item.sheet.criteria,
          judge_placement: item.place,
          expected_version: item.sheet.version,
          idempotency_key: crypto.randomUUID(),
        });
        updated.push(saved);
      }
      setScores((prev) => {
        const byId = new Map(prev.map((s) => [s.id, s]));
        for (const s of updated) byId.set(s.id, s);
        return Array.from(byId.values());
      });
      setMessage("Рейтинг группы сохранён.");
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Не удалось сохранить рейтинг",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <AppHeader subtitle="Рейтинг группы" hideBottomNav />
      <main id="main" className={styles.workPage}>
        <header className={styles.compactBar}>
          <p className={styles.compactLine}>Рейтинг стартовой группы</p>
          <Link className={styles.iconBtn} href={`/events/${eventId}/judge`}>
            ← К оценкам
          </Link>
        </header>
        {error ? (
          <p className={styles.error} role="alert">
            {error}
          </p>
        ) : null}
        {message ? (
          <p className={styles.ok} role="status">
            {message}
          </p>
        ) : null}
        <div className={styles.panelLegacy}>
          <label className={styles.label}>
            Группа
            <select
              className={styles.control}
              value={heatId ?? ""}
              disabled={busy}
              onChange={(e) => {
                setMessage(null);
                setError(null);
                setHeatId(Number(e.target.value));
              }}
            >
              {heats.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.code} — {h.title}
                </option>
              ))}
            </select>
          </label>
          <label className={styles.label} style={{ marginTop: "0.65rem" }}>
            Выступление
            <select
              className={styles.control}
              value={attemptNo}
              disabled={busy}
              onChange={(e) => setAttemptNo(Number(e.target.value))}
            >
              {[1, 2, 3].map((n) => (
                <option key={n} value={n}>
                  № {n}
                </option>
              ))}
            </select>
          </label>
        </div>

        {!allScored ? (
          <p className={styles.muted}>
            Сначала оцените всех спортсменов группы на экране судьи. Рейтинг откроется, когда у вас будут
            листы на всю группу.
          </p>
        ) : (
          <p className={styles.muted}>Укажите уникальные места 1…{startList.length} и сохраните рейтинг.</p>
        )}

        <ul className={styles.scoreRows}>
          {rows.map((row) => (
            <li key={row.entry.id} className={styles.scoreRow}>
              <span className={styles.scoreLabel}>
                {row.entry.start_order}. {row.bib ? `№${row.bib} ` : ""}
                {row.name}
                {row.total != null ? ` · ${Number(row.total).toFixed(1).replace(".", ",")}` : ""}
              </span>
              {allScored ? (
                <input
                  className={styles.scoreInput}
                  type="number"
                  min={1}
                  max={startList.length}
                  step={1}
                  inputMode="numeric"
                  aria-label={`Место для ${row.name}`}
                  value={places[row.entry.participant_id] ?? ""}
                  disabled={busy}
                  onChange={(e) =>
                    setPlaces((prev) => ({ ...prev, [row.entry.participant_id]: e.target.value }))
                  }
                />
              ) : (
                <span className={styles.muted}>{row.hasSheet ? "оценён" : "нет листа"}</span>
              )}
            </li>
          ))}
        </ul>

        {allScored ? (
          <footer className={styles.stickyBar}>
            <button
              type="button"
              className={`btn btnPrimary ${styles.saveBtn}`}
              disabled={busy}
              onClick={() => void onSaveRanking()}
            >
              {busy ? "Сохраняем…" : "Сохранить рейтинг группы"}
            </button>
          </footer>
        ) : null}
      </main>
    </>
  );
}
