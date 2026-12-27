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
import { categoryDisplayLabel, disciplineDisplayLabel } from "@/lib/labels";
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
  const [menuOpen, setMenuOpen] = useState(false);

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
  const attemptUnitLabel = engine?.ui_label_ru ?? "Выступление";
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

  const maxSheetTotal = useMemo(() => {
    if (!engine) return 40;
    const per = engine.max_score ?? 10;
    return per * Math.max(1, engine.criteria.length);
  }, [engine]);

  const criteriaTotal = useMemo(() => {
    if (!engine) return null;
    let sum = 0;
    let filled = 0;
    for (const key of engine.criteria) {
      const raw = criteria[key];
      if (raw === "" || raw == null) continue;
      const num = Number(raw);
      if (Number.isNaN(num)) return null;
      filled += 1;
      sum += num;
    }
    if (filled === 0) return null;
    // Пока не все критерии заполнены — показываем частичную сумму.
    return Math.round(sum * 10) / 10;
  }, [criteria, engine]);

  const formatSheetTotal = (value: number) => value.toFixed(1).replace(".", ",");

  const compactContext = useMemo(() => {
    const discipline =
      disciplineDisplayLabel(selectedCategory?.discipline ?? null) !== "—"
        ? disciplineDisplayLabel(selectedCategory?.discipline ?? null)
        : categoryDisplayLabel(selectedCategory ?? {});
    const round =
      sportRoundTitle ||
      (selectedHeat?.sport_round_id
        ? "Спортивный круг"
        : categoryDisplayLabel(selectedCategory ?? {}));
    const group = selectedHeat ? `Группа ${selectedHeat.heat_number}` : "Группа не выбрана";
    return [discipline, round, group].filter((x) => x && x !== "—").join(" · ");
  }, [selectedCategory, selectedHeat, sportRoundTitle]);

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
        // Engine without heat/category can resolve a wrong default pack (e.g. WSWS).
        // Load scoring meta only after heatId is known (see effect below).
        const [event, cats, parts, heatItems, rounds, judgeScores, resultItems] =
          await Promise.all([
          getEventDetail(authToken, eventId),
          listCategories(authToken, eventId).catch(() => []),
          listParticipants(authToken, eventId).catch(() => []),
          listHeats(authToken, eventId).catch(() => []),
          listSportRounds(authToken, eventId).catch(() => []),
          listJudgeScores(authToken, eventId).catch(() => []),
          listResults(authToken, eventId).catch(() => []),
        ]);
        if (cancelled) return;
        setDetail(event);
        setCategories(cats);
        setParticipants(parts);
        setHeats(heatItems);
        setSportRounds(rounds);
        setScores(judgeScores);
        setResults(resultItems);
        refreshDrafts();
        if (heatItems[0]) {
          setHeatId(heatItems[0].id);
          try {
            await loadStart(authToken, heatItems[0].id);
          } catch (err) {
            setStartList([]);
            setError(
              err instanceof ApiError
                ? err.message
                : "Не удалось загрузить стартовый список заезда",
            );
          }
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
      setJudgePlacement(working.judge_placement ?? "");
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
      judge_placement: judgePlacement.trim() || undefined,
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
      judge_placement: judgePlacement.trim() || undefined,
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
    // Место в группе выставляется на экране «Рейтинг группы», не здесь.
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
    // Keep previously saved placement (from ranking screen) if present on the sheet.
    const placementValue =
      mySheet?.judge_placement != null
        ? mySheet.judge_placement
        : judgePlacement.trim() !== ""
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
          judge_placement: draft.judge_placement ?? undefined,
          notes: draft.notes,
          expected_version: draft.expected_version,
          idempotency_key: draft.idempotency_key,
        });
        removeScoreDraft(userId, eventId, draft.id);
        lines.push({
          id: draft.id,
          ok: true,
          text: `Отправлено: участник ${draft.participant_id}, выступление ${draft.attempt_no}`,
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

  const displayedTotal =
    criteriaTotal != null ? criteriaTotal : mySheet != null ? Number(mySheet.total) : null;
  const saveBarLabel =
    displayedTotal != null
      ? `Итог ${formatSheetTotal(displayedTotal)}/${maxSheetTotal} · Сохранить и далее`
      : `Сохранить и далее`;

  return (
    <>
      <AppHeader subtitle="Рабочее место судьи" hideBottomNav />
      <main id="main" className={styles.workPage}>
        <header className={styles.compactBar}>
          <p className={styles.compactLine}>{compactContext || detail?.title || "Соревнование"}</p>
          <p className={styles.athleteLine}>
            {currentEntry?.bib_number ? `№${currentEntry.bib_number} · ` : ""}
            {currentAthlete?.full_name || "Выберите спортсмена в группе"}
          </p>
          <div className={styles.statusInline}>
            <span className={`${styles.pill} ${online ? styles.pillOk : styles.pillWarn}`}>
              {online ? "Связь есть" : "Нет сети"}
            </span>
            {drafts.length > 0 ? <span className={styles.pill}>Очередь: {drafts.length}</span> : null}
          </div>
          {engine?.training_scale ? (
            <p className={styles.trainingWarn} role="status">
              Учебная шкала. Не для официального протокола
            </p>
          ) : null}
          <div className={styles.topActions}>
            <button type="button" className={styles.iconBtn} onClick={() => setMenuOpen(true)}>
              Меню и очередь
            </button>
            <Link className={styles.iconBtn} href={`/events/${eventId}/judge/ranking`}>
              Рейтинг группы
            </Link>
          </div>
          <details className={styles.techDetails}>
            <summary>Технические сведения</summary>
            <p>Режим оценки: {engine?.engine ?? "—"}</p>
          </details>
        </header>

        <div className={styles.workBody}>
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

          {engine && engine.engine !== "MANUAL_PLACE" && currentEntry && !switching ? (
            <form
              key={formKey ?? "empty"}
              className={styles.workForm}
              onSubmit={(e) => {
                void onSave(e, { advance: true });
              }}
            >
              <div className={styles.scoreRows}>
                {engine.criteria.map((key) => {
                  const hint = engine.criteria_hints_ru?.[key];
                  return (
                    <label key={key} className={styles.scoreRow}>
                      <span className={styles.scoreLabel}>
                        {engine.criteria_labels_ru[key] || key}
                        {hint ? (
                          <span className={styles.hintBtn} title={hint} aria-label={hint}>
                            ⓘ
                          </span>
                        ) : null}
                      </span>
                      <input
                        className={styles.scoreInput}
                        type="number"
                        inputMode="decimal"
                        min={engine.min_score ?? 0}
                        max={engine.max_score ?? 100}
                        step={engine.score_step ?? 0.1}
                        value={criteria[key] ?? ""}
                        disabled={formLocked}
                        onChange={(e) => setCriteria((prev) => ({ ...prev, [key]: e.target.value }))}
                      />
                    </label>
                  );
                })}
              </div>
              {engine.placement_overrides_score ? (
                <p className={styles.muted}>
                  Ранжирование группы — на экране «Рейтинг группы» после оценок всех спортсменов.
                </p>
              ) : null}
            </form>
          ) : (
            <p className={styles.muted}>Для этого события структурированная оценка недоступна.</p>
          )}

          {engine && currentEntry && !switching ? (
            <footer className={styles.stickyBar}>
              <button
                type="button"
                className={`btn btnPrimary ${styles.saveBtn}`}
                disabled={formLocked}
                onClick={() => void onSave(undefined, { advance: true })}
              >
                {saveBarLabel}
              </button>
            </footer>
          ) : null}
        </div>

        {menuOpen ? (
          <>
            <button
              type="button"
              className={styles.drawerBackdrop}
              aria-label="Закрыть меню"
              onClick={() => setMenuOpen(false)}
            />
            <aside className={styles.drawer} role="dialog" aria-label="Меню судьи">
              <h2>Меню и очередь</h2>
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
                <label className={styles.label} style={{ marginTop: "0.65rem" }}>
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
              <p className={styles.muted} style={{ marginTop: "0.65rem" }}>
                Следующий:{" "}
                {nextAthlete
                  ? `${nextEntry?.bib_number ? `№${nextEntry.bib_number} ` : ""}${nextAthlete.full_name}`
                  : "конец группы"}
              </p>
              <div className={styles.links}>
                <Link href={`/events/${eventId}#scoring`} onClick={() => setMenuOpen(false)}>
                  Карточка события
                </Link>
                <Link href={`/events/${eventId}#scoreboard`} onClick={() => setMenuOpen(false)}>
                  Табло
                </Link>
              </div>
              <button
                type="button"
                className="btn btnSecondary"
                style={{ marginTop: "0.75rem", width: "100%" }}
                disabled={busy || drafts.length === 0}
                onClick={() => void flushQueue()}
              >
                Отправить очередь ({drafts.length})
              </button>
              {flushLog.map((line) => (
                <p key={line.id} className={line.ok ? styles.ok : styles.error}>
                  {line.text}
                </p>
              ))}
              {drafts.map((draft) => (
                <div key={draft.id} className={styles.queueItem}>
                  Участник {draft.participant_id} · выступление {draft.attempt_no} · {draft.status}
                  {draft.judge_placement != null ? ` · место ${draft.judge_placement}` : ""}
                  {draft.lastError ? ` · ${draft.lastError}` : ""}
                </div>
              ))}
              {canModerate ? (
                <div style={{ marginTop: "0.85rem" }}>
                  <button
                    type="button"
                    className="btn btnSecondary"
                    disabled={busy || !currentEntry}
                    onClick={() => void onAggregate()}
                  >
                    Посчитать итог выступления
                  </button>
                </div>
              ) : null}
              <button
                type="button"
                className="btn btnPrimary"
                style={{ marginTop: "0.75rem", width: "100%" }}
                onClick={() => setMenuOpen(false)}
              >
                Закрыть
              </button>
            </aside>
          </>
        ) : null}
      </main>
    </>
  );
}
