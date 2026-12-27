"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import {
  ApiError,
  HeatOut,
  ParticipantOut,
  StartListEntryOut,
  getStoredToken,
  getStoredUser,
  listHeats,
  listJudgeScores,
  listParticipants,
  listStartList,
} from "@/lib/api";
import { loginHref } from "@/lib/format";
import { isJudgeRole } from "@/lib/roles";
import styles from "../judge.module.css";

export default function JudgeGroupRankingPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const eventId = params.id;
  const user = getStoredUser();
  const canJudge = Boolean(user && isJudgeRole(user.role));

  const [heats, setHeats] = useState<HeatOut[]>([]);
  const [heatId, setHeatId] = useState<number | null>(null);
  const [startList, setStartList] = useState<StartListEntryOut[]>([]);
  const [participants, setParticipants] = useState<ParticipantOut[]>([]);
  const [scores, setScores] = useState<Awaited<ReturnType<typeof listJudgeScores>>>([]);
  const [attemptNo, setAttemptNo] = useState(1);
  const [error, setError] = useState<string | null>(null);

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
        if (heatItems[0]) {
          setHeatId(heatItems[0].id);
          setStartList(await listStartList(token, eventId, heatItems[0].id));
        }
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
    if (!token || heatId == null) return;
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
  }, [eventId, heatId]);

  const rows = useMemo(() => {
    return startList.map((entry) => {
      const athlete = participants.find((p) => p.id === entry.participant_id);
      const sheets = scores.filter(
        (s) =>
          s.participant_id === entry.participant_id &&
          s.attempt_no === attemptNo &&
          (heatId == null || s.heat_id === heatId),
      );
      const totals = sheets.map((s) => s.total);
      const placements = sheets
        .map((s) => s.judge_placement)
        .filter((p): p is number => p != null);
      return {
        entry,
        name: athlete?.full_name || `Участник ${entry.participant_id}`,
        bib: entry.bib_number,
        sheetCount: sheets.length,
        avgTotal:
          totals.length > 0 ? Math.round((totals.reduce((a, b) => a + b, 0) / totals.length) * 10) / 10 : null,
        placement: placements.length ? placements[0] : null,
      };
    });
  }, [attemptNo, heatId, participants, scores, startList]);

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
        <div className={styles.panelLegacy}>
          <label className={styles.label}>
            Группа
            <select
              className={styles.control}
              value={heatId ?? ""}
              onChange={(e) => setHeatId(Number(e.target.value))}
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
        <ul className={styles.scoreRows}>
          {rows.map((row) => (
            <li key={row.entry.id} className={styles.scoreRow}>
              <span className={styles.scoreLabel}>
                {row.entry.start_order}. {row.bib ? `№${row.bib} ` : ""}
                {row.name}
              </span>
              <span className={styles.muted}>
                {row.placement != null
                  ? `место ${row.placement}`
                  : row.avgTotal != null
                    ? `ср. ${row.avgTotal}`
                    : `${row.sheetCount} лист.`}
              </span>
            </li>
          ))}
        </ul>
      </main>
    </>
  );
}