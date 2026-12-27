"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import {
  ApiError,
  CategoryOut,
  EventDetail,
  HeatOut,
  ParticipantOut,
  ResultOut,
  ScoringEngineMeta,
  SportRoundOut,
  StartListEntryOut,
  aggregateJudgeScores,
  getEventDetail,
  getScoringEngine,
  getStoredToken,
  getStoredUser,
  listCategories,
  listHeats,
  listSportRounds,
  listJudgeScores,
  listParticipants,
  listResults,
  listStartList,
  submitJudgeScore,
} from "@/lib/api";
import { loginHref } from "@/lib/format";
import { categoryDisplayLabel } from "@/lib/labels";
import { isJudgeRole, isStaffRole } from "@/lib/roles";
import {
  clearWorkingSheet,
  listScoreDrafts,
  loadWorkingSheet,
  markScoreDraftBlocked,
  markScoreDraftConflict,
  removeScoreDraft,
  saveScoreDraft,
  saveWorkingSheet,
  scoreIdentityKey,
  type LocalScoreDraft,
} from "@/lib/scoreDrafts";
import styles from "./judge.module.css";

type FlushLine = { id: string; ok: boolean; text: string };

export default function JudgeWorkplacePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const eventId = params.id;
  const user = getStoredUser();
  const userId = user?.id ?? "";
  const canJudge = Boolean(user && isJudgeRole(user.role));
  const canModerate = Boolean(user && isStaffRole(user.role));

  const [detail, setDetail] = useState<EventDetail | null>(null);
  const [categories, setCategories] = useState<CategoryOut[]>([]);
  const [participants, setParticipants] = useState<ParticipantOut[]>([]);
  const [heats, setHeats] = useState<HeatOut[]>([]);
  const [heatId, setHeatId] = useState<number | null>(null);
  const [startList, setStartList] = useState<StartListEntryOut[]>([]);
  const [attemptNo, setAttemptNo] = useState(1);
  const [entryIndex, setEntryIndex] = useState(0);
  const [engine, setEngine] = useState<ScoringEngineMeta | null>(null);
  const [sportRounds, setSportRounds] = useState<SportRoundOut[]>([]);
  const [judgePlacement, setJudgePlacement] = useState("");
  const [scores, setScores] = useState<Awaited<ReturnType<typeof listJudgeScores>>>([]);
  const [results, setResults] = useState<ResultOut[]>([]);
  const [criteria, setCriteria] = useState<Record<string, string>>({});
  const [drafts, setDrafts] = useState<LocalScoreDraft[]>([]);
  const [online, setOnline] = useState(true);
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const loadedIdentityRef = useRef<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [flushLog, setFlushLog] = useState<FlushLine[]>([]);

  const currentEntry = startList[entryIndex] ?? null;
  const nextEntry = startList[entryIndex + 1] ?? null;
  const currentAthlete = participants.find((p) => p.id === currentEntry?.participant_id);
  const nextAthlete = participants.find((p) => p.id === nextEntry?.participant_id);
  const selectedHeat = heats.find((h) => h.id === heatId) ?? null;
  const selectedCategory = categories.find((c) => c.id === selectedHeat?.category_id);
  const sportRoundTitle =
    selectedHeat?.sport_round_id != null
      ? sportRounds.find((r) => r.id === selectedHeat.sport_round_id)?.title_ru
      : null;
  const maxAttemptNo = Math.max(1, engine?.max_attempt_no ?? 1);
  const attemptUnitLabel = engine?.ui_label_ru ?? "Выступление / попытка";
  const attemptOptions = useMemo(
    () => Array.from({ length: maxAttemptNo }, (_, i) => i + 1),
    [maxAttemptNo],
  );
  const athletesRemaining = Math.max(0, startList.length - entryIndex - 1);
  const judgeWorkHint = useMemo(() => {
    if (!engine) return "";
    const passes = engine.course_passes_per_unit ?? 1;
    const units = engine.scored_units_per_round ?? 1;
    let line =
      passes > 1 || units > 1
        ? `Оцените программу из ${Math.max(passes, units)} прохождений.`
        : maxAttemptNo > 1
          ? `Оцените ${attemptUnitLabel.toLowerCase()} ${attemptNo}.`
          : "Оцените выступление спортсмена.";
    if (athletesRemaining > 0) {
      line += ` Осталось ${athletesRemaining} спортсмена.`;
    }
    return line;
  }, [athletesRemaining, attemptNo, attemptUnitLabel, engine, maxAttemptNo]);
  const formIdentity = useMemo(() => {
    if (!userId || !currentEntry) return null;
    return {
      heat_id: heatId,
      participant_id: currentEntry.participant_id,
      attempt_no: attemptNo,
    };
  }, [attemptNo, currentEntry, heatId, userId]);
  const formKey =
    formIdentity && userId
      ? `${userId}:${eventId}:${scoreIdentityKey(formIdentity)}`
      : null;
  const mySheet = scores.find(
    (s) =>
      s.participant_id === currentEntry?.participant_id &&
      s.attempt_no === attemptNo &&
      (heatId == null || s.heat_id === heatId),
  );
  const formLocked = busy || switching;

  const refreshDrafts = useCallback(() => {
    if (!userId) return;
    setDrafts(listScoreDrafts(userId, eventId));
  }, [eventId, userId]);

  const loadStart = useCallback(
    async (token: string, id: number) => {
      const items = await listStartList(token, eventId, id);
      setStartList(items);
      setEntryIndex(0);
    },
    [eventId],
  );

  useEffect(() => {
    const sync = () => setOnline(navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
    };
  }, []);

  useEffect(() => {
    const token = getStoredToken();
    if (!token || !user) {
      router.replace(loginHref(`/events/${eventId}/judge`));
      return;
    }
    if (!canJudge) {
      setError("Рабочее место судьи доступно судье и организатору.");
      return;
    }
    const authToken = token;
    let cancelled = false;
    async function load() {
      try {
        const [event, cats, parts, heatItems, rounds, scoring, judgeScores, resultItems] =
          await Promise.all([
          getEventDetail(authToken, eventId),
          listCategories(authToken, eventId).catch(() => []),
          listParticipants(authToken, eventId),
          listHeats(authToken, eventId),
          listSportRounds(authToken, eventId).catch(() => []),
          getScoringEngine(authToken, eventId),
          listJudgeScores(authToken, eventId),
          listResults(authToken, eventId).catch(() => []),
        ]);
        if (cancelled) return;
        setDetail(event);
        setCategories(cats);
        setParticipants(parts);
        setHeats(heatItems);
        setSportRounds(rounds);
        setEngine(scoring);
        setScores(judgeScores);
        setResults(resultItems);
        refreshDrafts();
        if (heatItems[0]) {
          setHeatId(heatItems[0].id);
          await loadStart(authToken, heatItems[0].id);
        } else if (user?.role === "judge") {
          setError("Судья не назначен на заезд этого события.");
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Не удалось открыть рабочее место судьи");
        }
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [canJudge, eventId, loadStart, refreshDrafts, router, user]);

  useEffect(() => {
    const token = getStoredToken();
    if (!token || heatId == null) return;
    const heat = heats.find((h) => h.id === heatId);
    let cancelled = false;
    getScoringEngine(token, eventId, {
      category_id: heat?.category_id ?? null,
      heat_id: heatId,
    })
      .then((meta) => {
        if (!cancelled) setEngine(meta);
      })
      .catch(() => {
        if (!cancelled) setEngine(null);
      });
    return () => {
      cancelled = true;
    };
  }, [eventId, heatId, heats]);

  useEffect(() => {
    if (!userId || !formIdentity || !engine || switching) return;
    const identityKey = scoreIdentityKey(formIdentity);
    const working = loadWorkingSheet(userId, eventId, formIdentity);
    if (working) {
      setCriteria(working.criteria);
    } else if (mySheet && mySheet.heat_id === formIdentity.heat_id) {
      setCriteria(
        Object.fromEntries(engine.criteria.map((key) => [key, String(mySheet.criteria[key] ?? "")])),
      );
      setJudgePlacement(
        mySheet.judge_placement != null ? String(mySheet.judge_placement) : "",
      );
    } else {
      setCriteria(Object.fromEntries(engine.criteria.map((key) => [key, ""])));
      setJudgePlacement("");
    }
    loadedIdentityRef.current = identityKey;
    // Reload only when the immutable Judge/Event/Heat/Athlete/Attempt key changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [engine, eventId, formKey, mySheet, switching, userId]);

  useEffect(() => {
    if (!userId || !formIdentity || !engine || switching) return;
    const identityKey = scoreIdentityKey(formIdentity);
    if (loadedIdentityRef.current !== identityKey) return;
    const filled =
      Object.values(criteria).some((v) => String(v).trim() !== "") || judgePlacement.trim() !== "";
    if (!filled) {
      // Пустая форма после Save/Next не должна оставлять устаревший черновик.
      clearWorkingSheet(userId, eventId, formIdentity);
      return;
    }
    saveWorkingSheet(userId, eventId, {
      participant_id: formIdentity.participant_id,
      heat_id: formIdentity.heat_id,
      attempt_no: formIdentity.attempt_no,
      criteria,
      expected_version: mySheet?.version ?? null,
      idempotency_key:
        loadWorkingSheet(userId, eventId, formIdentity)?.idempotency_key ?? crypto.randomUUID(),
    });
  }, [
    criteria,
    engine,
    eventId,
    formIdentity,
    formKey,
    judgePlacement,
    mySheet?.version,
    switching,
    userId,
  ]);

  const completeness = useMemo(() => {
    if (!canModerate) return [];
    return startList.map((entry) => {
      const athlete = participants.find((p) => p.id === entry.participant_id);
      const sheets = scores.filter(
        (s) =>
          s.participant_id === entry.participant_id &&
          s.attempt_no === attemptNo &&
          (heatId == null || s.heat_id === heatId),
      );
      return {
        entry,
        name: athlete?.full_name || `Участник ${entry.participant_id}`,
        count: sheets.length,
      };
    });
  }, [attemptNo, canModerate, heatId, participants, scores, startList]);

  function hasUnsavedCriteria(): boolean {
    return Object.values(criteria).some((v) => String(v).trim() !== "") || judgePlacement.trim() !== "";
  }

  function persistCurrentWorkingSheet() {
    if (!userId || !formIdentity || !engine) return;
    const identityKey = scoreIdentityKey(formIdentity);
    if (loadedIdentityRef.current !== identityKey) return;
    // Не пересоздаём черновик после очистки формы (Save → Next / advanceAfterSave).
    if (!hasUnsavedCriteria()) {
      clearWorkingSheet(userId, eventId, formIdentity);
      return;
    }
    saveWorkingSheet(userId, eventId, {
      participant_id: formIdentity.participant_id,
      heat_id: formIdentity.heat_id,
      attempt_no: formIdentity.attempt_no,
      criteria,
      expected_version: mySheet?.version ?? null,
      idempotency_key:
        loadWorkingSheet(userId, eventId, formIdentity)?.idempotency_key ?? crypto.randomUUID(),
    });
  }

  function beginIdentitySwitch() {
    persistCurrentWorkingSheet();
    loadedIdentityRef.current = null;
    setCriteria({});
    setJudgePlacement("");
  }

  useEffect(() => {
    if (attemptNo > maxAttemptNo) setAttemptNo(maxAttemptNo);
  }, [attemptNo, maxAttemptNo]);

  async function onChangeHeat(nextHeatId: number) {
    const token = getStoredToken();
    if (!token || formLocked || nextHeatId === heatId) return;
    beginIdentitySwitch();
    setSwitching(true);
    setBusy(true);
    setStartList([]);
    setEntryIndex(0);
    setHeatId(nextHeatId);
    setError(null);
    setMessage(null);
    try {
      await loadStart(token, nextHeatId);
    } catch (err) {
      setStartList([]);
      setError(err instanceof ApiError ? err.message : "Не удалось загрузить стартовый список заезда");
    } finally {
      setSwitching(false);
      setBusy(false);
    }
  }

  function onChangeAttempt(nextAttempt: number) {
    if (formLocked || nextAttempt === attemptNo) return;
    beginIdentitySwitch();
    setAttemptNo(nextAttempt);
  }

  function advanceAfterSave() {
    if (!nextEntry) return;
    loadedIdentityRef.current = null;
    setCriteria({});
    setJudgePlacement("");
    setEntryIndex((idx) => Math.min(idx + 1, startList.length - 1));
  }

  function onNextAthlete() {
    if (formLocked || !nextEntry) return;
    beginIdentitySwitch();
    setJudgePlacement("");
    setEntryIndex((idx) => Math.min(idx + 1, startList.length - 1));
  }

  function collectCriteria(): Record<string, number> | null {
    if (!engine) return null;
    const out: Record<string, number> = {};
    const min = engine.min_score ?? 0;
    const max = engine.max_score ?? 100;
    for (const key of engine.criteria) {
      const raw = criteria[key];
      const num = Number(raw);
      if (raw === "" || Number.isNaN(num) || num < min || num > max) {
        setError(`Заполните критерий ${engine.criteria_labels_ru[key] || key} в шкале ${min}–${max}.`);
        return null;
      }
      out[key] = num;
    }
    if (engine.placement_overrides_score) {
      const placeRaw = judgePlacement.trim();
      const placeNum = Number(placeRaw);
      if (placeRaw === "" || Number.isNaN(placeNum) || placeNum < 1) {
        setError("Укажите место спортсмена (целое число от 1).");
        return null;
      }
    }
    return out;
  }

  async function onSave(event?: FormEvent, opts?: { advance?: boolean }) {
    event?.preventDefault();
    const token = getStoredToken();
    if (!token || !userId || !currentEntry || !engine || formLocked || !formIdentity) return false;
    const identity = { ...formIdentity };
    const identityKey = scoreIdentityKey(identity);
    if (loadedIdentityRef.current !== identityKey) return false;
    const values = collectCriteria();
    if (!values) return false;
    const working = loadWorkingSheet(userId, eventId, identity);
    const placementValue =
      engine.placement_overrides_score && judgePlacement.trim() !== ""
        ? Number(judgePlacement)
        : undefined;
    const payload = {
      participant_id: identity.participant_id,
      heat_id: identity.heat_id,
      attempt_no: identity.attempt_no,
      criteria: values,
      judge_placement: placementValue,
      expected_version: mySheet?.version ?? working?.expected_version ?? null,
      idempotency_key: working?.idempotency_key ?? crypto.randomUUID(),
    };
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await submitJudgeScore(token, eventId, payload);
      setScores(await listJudgeScores(token, eventId));
      clearWorkingSheet(userId, eventId, identity);
      // Сразу очищаем форму, чтобы onNextAthlete/beginIdentitySwitch
      // не перезаписал пустой/устаревший черновик поверх успешного save.
      loadedIdentityRef.current = null;
      setCriteria({});
      setJudgePlacement("");
      setMessage(
        mySheet || payload.judge_placement != null
          ? `Оценка сохранена на сервере${payload.judge_placement != null ? ` · место ${payload.judge_placement}` : ""}.`
          : "Оценка сохранена на сервере.",
      );
      if (opts?.advance && nextEntry) advanceAfterSave();
      return true;
    } catch (err) {
      const offline = typeof navigator !== "undefined" && navigator.onLine === false;
      const networkish =
        !(err instanceof ApiError) ||
        err.status === 0 ||
        err.status >= 500 ||
        /Failed to fetch|NetworkError|network/i.test(err.message);
      if (offline || networkish) {
        saveScoreDraft(userId, eventId, {
          ...payload,
          status: "queued",
          lastError: err instanceof Error ? err.message : "offline",
        });
        refreshDrafts();
        setMessage("Нет сети: черновик сохранён локально. Официальный результат не опубликован.");
        if (opts?.advance && nextEntry) advanceAfterSave();
        return true;
      } else if (err instanceof ApiError && err.status === 409) {
        saveScoreDraft(userId, eventId, {
          ...payload,
          status: "conflict",
          lastError: err.message,
        });
        refreshDrafts();
        setError(err.message);
      } else if (err instanceof ApiError && err.status === 403) {
        setError(`Запись заблокирована: ${err.message}`);
      } else {
        setError(err instanceof ApiError ? err.message : "Не удалось сохранить оценку");
      }
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function flushQueue() {
    const token = getStoredToken();
    if (!token || !userId) return;
    setBusy(true);
    setError(null);
    const lines: FlushLine[] = [];
    for (const draft of listScoreDrafts(userId, eventId)) {
      if (draft.status === "conflict" || draft.status === "blocked") {
        lines.push({
          id: draft.id,
          ok: false,
          text: `${draft.status === "conflict" ? "Конфликт 409" : "Отказ 403"}: ${draft.lastError || "нужно ручное решение"}`,
        });
        continue;
      }
      try {
        await submitJudgeScore(token, eventId, {
          participant_id: draft.participant_id,
          heat_id: draft.heat_id,
          attempt_no: draft.attempt_no,
          criteria: draft.criteria,
          notes: draft.notes,
          expected_version: draft.expected_version,
          idempotency_key: draft.idempotency_key,
        });
        removeScoreDraft(userId, eventId, draft.id);
        lines.push({
          id: draft.id,
          ok: true,
          text: `Отправлено: участник ${draft.participant_id}, попытка ${draft.attempt_no}`,
        });
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          markScoreDraftConflict(userId, eventId, draft.id, err.message);
          lines.push({ id: draft.id, ok: false, text: `409: ${err.message}` });
        } else if (err instanceof ApiError && err.status === 403) {
          markScoreDraftBlocked(userId, eventId, draft.id, err.message);
          lines.push({ id: draft.id, ok: false, text: `403: ${err.message}` });
        } else {
          lines.push({
            id: draft.id,
            ok: false,
            text: err instanceof Error ? err.message : "сеть недоступна",
          });
        }
      }
    }
    setFlushLog(lines);
    setScores(await listJudgeScores(token, eventId).catch(() => scores));
    refreshDrafts();
    setBusy(false);
  }

  useEffect(() => {
    if (online && drafts.some((d) => d.status === "queued") && getStoredToken()) {
      void flushQueue();
    }
    // Auto-sync only queued drafts; 409/403 stay for a human decision.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [online]);

  async function onAggregate() {
    const token = getStoredToken();
    if (!token || !canModerate || !currentEntry) return;
    setBusy(true);
    setError(null);
    try {
      const panel = await aggregateJudgeScores(token, eventId, {
        participant_id: currentEntry.participant_id,
        heat_id: heatId,
        attempt_no: attemptNo,
        write_result_draft: true,
      });
      setResults(await listResults(token, eventId));
      setMessage(`Итог панели ${panel.panel_score}. Черновик результата #${panel.result_id ?? "—"}. Публикация отдельно.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось посчитать итог");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <AppHeader subtitle="Рабочее место судьи" />
      <main id="main" className={styles.page}>
        <section className={styles.hero}>
          <p className={styles.kicker}>Рабочее место судьи</p>
          <h1 className={styles.title}>{detail?.title || "Соревнование"}</h1>
          <p className={styles.meta}>
            {selectedCategory ? categoryDisplayLabel(selectedCategory) : "Категория не задана"}
            {selectedHeat ? ` · Группа ${selectedHeat.heat_number}` : " · Группа не выбрана"}
            {sportRoundTitle
              ? ` · ${sportRoundTitle}`
              : selectedHeat?.sport_round_id
                ? " · Спортивный круг"
                : ""}
            {maxAttemptNo > 1 ? ` · ${attemptUnitLabel} ${attemptNo}` : ""}
          </p>
          {engine?.training_scale ? (
            <p className={styles.trainingWarn} role="status">
              Учебная шкала. Не для официального протокола
            </p>
          ) : null}
          <div className={styles.statusRow}>
            <span className={`${styles.pill} ${online ? styles.pillOk : styles.pillWarn}`}>
              {online ? "Связь есть" : "Нет сети"}
            </span>
            <span className={styles.pill}>В очереди: {drafts.length}</span>
            {mySheet ? (
              <>
                <span className={styles.pill}>Итог: {mySheet.total}</span>
                <span className={styles.pill}>Версия: {mySheet.version}</span>
                {mySheet.judge_placement != null ? (
                  <span className={styles.pill}>Место: {mySheet.judge_placement}</span>
                ) : null}
              </>
            ) : (
              <span className={styles.pill}>Лист не сохранён</span>
            )}
          </div>
          <details className={styles.techDetails}>
            <summary>Подробнее</summary>
            <p>
              {engine?.engine ?? "—"}
              {engine?.rules_pack ? ` · ${engine.rules_pack}` : ""}
              {engine?.pack_status ? ` · ${engine.pack_status}` : ""}
            </p>
          </details>
        </section>

        {error ? <p className={styles.error} role="alert">{error}</p> : null}
        {message ? <p className={styles.ok} role="status">{message}</p> : null}

        <section className={styles.panel}>
          <div className={`${styles.grid} ${styles.grid2}`}>
            <label className={styles.label}>
              Стартовая группа
              <select
                className={styles.control}
                value={heatId ?? ""}
                disabled={formLocked}
                onChange={(e) => void onChangeHeat(Number(e.target.value))}
              >
                {heats.map((heat) => (
                  <option key={heat.id} value={heat.id}>
                    {heat.code} — {heat.title}
                  </option>
                ))}
              </select>
            </label>
            {maxAttemptNo > 1 ? (
              <label className={styles.label}>
                {attemptUnitLabel}
                <select
                  className={styles.control}
                  value={attemptNo}
                  disabled={formLocked}
                  onChange={(e) => onChangeAttempt(Number(e.target.value))}
                >
                  {attemptOptions.map((n) => (
                    <option key={n} value={n}>
                      № {n}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </div>
        </section>

        <section className={styles.panel}>
          <div className={styles.athlete}>
            <p className={styles.muted}>
              Старт {currentEntry?.start_order ?? "—"}
              {currentEntry?.bib_number ? ` · номер ${currentEntry.bib_number}` : ""}
            </p>
            <h2 className={styles.athleteName}>
              {currentEntry?.bib_number ? `№${currentEntry.bib_number} · ` : ""}
              {currentAthlete?.full_name || "Нет спортсмена в стартовом списке"}
            </h2>
            <p className={styles.next}>
              Следующий:{" "}
              {nextAthlete
                ? `${nextEntry?.bib_number ? `№${nextEntry.bib_number} ` : ""}${nextAthlete.full_name}`
                : "конец группы"}
            </p>
          </div>
        </section>

        {engine && engine.engine !== "MANUAL_PLACE" && currentEntry && !switching ? (
          <form
            key={formKey ?? "empty"}
            className={styles.panel}
            onSubmit={(e) => {
              void onSave(e, { advance: true });
            }}
          >
            {judgeWorkHint ? <p className={styles.muted}>{judgeWorkHint}</p> : null}
            <p className={styles.muted}>
              {engine.scale_note ? engine.scale_note : "Шкала задаётся правилами события."}
            </p>
            {engine.placement_overrides_score ? (
              <label className={styles.label}>
                Место в протоколе
                <input
                  className={`${styles.control} ${styles.scoreInput}`}
                  type="number"
                  min={1}
                  step={1}
                  value={judgePlacement}
                  disabled={formLocked}
                  onChange={(e) => setJudgePlacement(e.target.value)}
                />
              </label>
            ) : null}
            <div className={styles.criteria}>
              {engine.criteria.map((key) => {
                const hint =
                  engine.criteria_hints_ru?.[key] ??
                  `Оцените «${engine.criteria_labels_ru[key] || key}» по шкале судейства.`;
                return (
                <label key={key} className={styles.label}>
                  <span className={styles.criterionHead}>
                    {engine.criteria_labels_ru[key] || key}
                    <span className={styles.criterionInfo} title={hint}>
                      ⓘ
                    </span>
                  </span>
                  <input
                    className={`${styles.control} ${styles.scoreInput}`}
                    type="number"
                    inputMode="decimal"
                    min={engine.min_score ?? 0}
                    max={engine.max_score ?? 100}
                    step={engine.score_step ?? 0.1}
                    value={criteria[key] ?? ""}
                    disabled={formLocked}
                    onChange={(e) =>
                      setCriteria((prev) => ({ ...prev, [key]: e.target.value }))
                    }
                  />
                </label>
              );
              })}
            </div>
            <div className={`${styles.actions} ${styles.dock}`} style={{ marginTop: "1rem" }}>
              <button className={`btn btnPrimary ${styles.bigBtn}`} type="submit" disabled={formLocked}>
                Сохранить и перейти дальше
              </button>
            </div>
            <p className={styles.muted} style={{ marginTop: "0.5rem" }}>
              Очередь: {drafts.length}. Связь: {online ? "есть" : "нет"}. Сохранение видно без прокрутки
              на типовом телефоне при коротком листе.
            </p>
          </form>
        ) : (
          <p className={styles.muted}>Для этого события структурированная оценка недоступна.</p>
        )}

        <section className={styles.panel}>
          <div className={styles.links}>
            <Link href={`/events/${eventId}#scoring`}>Мой лист на событии</Link>
            <Link href={`/events/${eventId}#heats`}>Стартовый список</Link>
            <Link href={`/events/${eventId}#results`}>Разрешённые результаты</Link>
            <Link href={`/events/${eventId}#scoreboard`}>Табло</Link>
          </div>
          {mySheet ? (
            <p className={styles.muted} style={{ marginTop: "0.75rem" }}>
              Сохранённый лист: итог {mySheet.total}, версия {mySheet.version}.
            </p>
          ) : (
            <p className={styles.muted} style={{ marginTop: "0.75rem" }}>
              Вашего листа по этой попытке ещё нет.
            </p>
          )}
        </section>

        <section className={styles.panel}>
          <h2>Очередь оценок</h2>
          <p className={styles.muted}>
            Очередь хранится отдельно для вашего аккаунта. Автопубликации результатов нет.
          </p>
          <button
            type="button"
            className={`btn btnSecondary ${styles.bigBtn}`}
            disabled={busy || drafts.length === 0}
            onClick={() => void flushQueue()}
          >
            Отправить очередь вручную
          </button>
          {flushLog.map((line) => (
            <p key={line.id} className={line.ok ? styles.ok : styles.error}>
              {line.text}
            </p>
          ))}
          {drafts.map((draft) => (
            <div key={draft.id} className={styles.queueItem}>
              Участник {draft.participant_id} · попытка {draft.attempt_no} · {draft.status}
              {draft.lastError ? ` · ${draft.lastError}` : ""}
            </div>
          ))}
        </section>

        {canModerate ? (
          <section className={styles.panel}>
            <h2>Контроль полноты и ход заезда</h2>
            <p className={styles.muted}>
              Главный судья / организатор видит, сколько листов сдано. DNS/DNF и утверждение протокола
              остаются на карточке события.
            </p>
            {completeness.map((row) => (
              <p key={row.entry.id}>
                {row.entry.start_order}. {row.name}: {row.count} лист(ов)
                {row.entry.status === "dns"
                  ? " · Не стартовал"
                  : row.entry.status === "dnf"
                    ? " · Не финишировал"
                    : ""}
              </p>
            ))}
            <div className={styles.actions}>
              <button
                type="button"
                className={`btn btnSecondary ${styles.bigBtn}`}
                disabled={busy || !currentEntry}
                onClick={() => void onAggregate()}
              >
                Посчитать итог попытки
              </button>
              <Link className={`btn btnPrimary ${styles.bigBtn}`} href={`/events/${eventId}#protocol`}>
                Протокол и экспорт
              </Link>
            </div>
            <p className={styles.muted}>
              Опубликованных результатов: {results.filter((r) => r.status === "published").length}.
              Судья итоговый протокол не утверждает.
            </p>
          </section>
        ) : null}
      </main>
    </>
  );
}
