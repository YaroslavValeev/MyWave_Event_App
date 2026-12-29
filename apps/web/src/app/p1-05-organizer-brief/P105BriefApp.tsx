"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  P105ApiError,
  ackPreview,
  createBrief,
  createSession,
  deleteSession,
  fetchBrief,
  fetchCatalogs,
  fetchContext,
  getStoredToken,
  listBriefs,
  requestApproval,
  seedFixtureBrief,
  setStoredToken,
  updateBrief,
} from "@/lib/p1-05/api";
import { emptyBriefContent } from "@/lib/p1-05/brief-mappers";
import { stepErrors, WIZARD_STEPS } from "@/lib/p1-05/validation";
import type {
  BriefContent,
  BriefPayload,
  P105Catalogs,
  P105Context,
  ReadinessPayload,
  RulesCatalogItem,
  SpotCatalogItem,
} from "@/lib/p1-05/types";
import { Step1, Step2, Step3, Step4, Step5, Step6 } from "./P105WizardSteps";
import styles from "./p105.module.css";

const ACCOUNTS = [
  { key: "alpha-organizer", label: "alpha-organizer (Альфа)" },
  { key: "beta-organizer", label: "beta-organizer (Альфа-Два)" },
];

function parseStep(raw: string | null): number {
  const n = Number(raw || "1");
  if (!Number.isFinite(n) || n < 1 || n > 6) return 1;
  return Math.floor(n);
}

function applyPayload(
  payload: BriefPayload,
  setters: {
    setContent: (c: BriefContent) => void;
    setBriefId: (id: string) => void;
    setVersion: (v: number) => void;
    setRevisionId: (id: string) => void;
    setEtag: (e: string | undefined) => void;
    setReadiness: (r: ReadinessPayload) => void;
    setPreviews: (p: BriefPayload["previews"]) => void;
  },
) {
  setters.setBriefId(payload.brief_id);
  setters.setVersion(payload.version);
  setters.setRevisionId(payload.revision_id);
  setters.setEtag(payload.etag);
  setters.setContent(payload.content);
  setters.setReadiness(payload.readiness);
  setters.setPreviews(payload.previews);
}

export function P105BriefApp() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const step = parseStep(searchParams.get("step"));

  const [authReady, setAuthReady] = useState(false);
  const [accountKey, setAccountKey] = useState("alpha-organizer");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const [context, setContext] = useState<P105Context | null>(null);
  const [catalogs, setCatalogs] = useState<P105Catalogs | null>(null);
  const [content, setContent] = useState<BriefContent>(() => emptyBriefContent());
  const [briefId, setBriefId] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [revisionId, setRevisionId] = useState("");
  const [etag, setEtag] = useState<string | undefined>();
  const [readiness, setReadiness] = useState<ReadinessPayload | null>(null);
  const [previews, setPreviews] = useState<BriefPayload["previews"] | null>(null);

  const [maxReached, setMaxReached] = useState(1);
  const [dirty, setDirty] = useState(false);
  const [saveLabel, setSaveLabel] = useState("Черновик не сохранён");
  const [showErrors, setShowErrors] = useState<Record<number, boolean>>({});
  const [preview, setPreview] = useState<"official" | "athlete" | "spectator">("official");
  const [reviewed, setReviewed] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [lockMsg, setLockMsg] = useState<string | null>(null);
  const errorSummaryRef = useRef<HTMLDivElement | null>(null);

  const spots: SpotCatalogItem[] = catalogs?.spotmap_spots ?? [];
  const knowledge = catalogs?.knowledge_options ?? [];
  const rulesCatalog: RulesCatalogItem[] = catalogs?.rules_catalog ?? [];

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2800);
  };

  const goStep = useCallback(
    (n: number) => {
      const params = new URLSearchParams(searchParams.toString());
      params.set("step", String(n));
      router.push(`?${params.toString()}`);
    },
    [router, searchParams],
  );

  const rulesForDiscipline = (code: string) =>
    rulesCatalog.filter(
      (r) =>
        !r.applies_to_disciplines?.length ||
        r.applies_to_disciplines.includes(code) ||
        r.applies_to_disciplines.includes("*"),
    );

  const wantEmpty = searchParams.get("empty") === "1";

  const loadBriefData = useCallback(async () => {
    const ctx = await fetchContext();
    const cats = await fetchCatalogs();
    setContext(ctx);
    setCatalogs(cats);

    let payload: BriefPayload;
    if (wantEmpty) {
      payload = await createBrief();
    } else {
      const list = await listBriefs();
      if (list.items?.length) {
        payload = await fetchBrief(list.items[0].brief_id);
      } else {
        payload = await seedFixtureBrief(true);
      }
    }
    applyPayload(payload, {
      setContent,
      setBriefId,
      setVersion,
      setRevisionId,
      setEtag,
      setReadiness,
      setPreviews,
    });
    setDirty(false);
    setSaveLabel(`Сохранено · v${payload.version}`);
    setReviewed(Boolean(payload.readiness.approval.preview_acked));
    setMaxReached(wantEmpty ? 1 : 6);
  }, [wantEmpty]);

  useEffect(() => {
    if (!getStoredToken()) return;
    setAuthReady(true);
    setLoading(true);
    loadBriefData()
      .catch((e) => {
        showToast(e instanceof Error ? e.message : "Ошибка загрузки");
        if (e instanceof P105ApiError && e.status === 401) {
          setStoredToken(null);
          setAuthReady(false);
        }
      })
      .finally(() => setLoading(false));
  }, [loadBriefData]);

  const patch = (partial: Partial<BriefContent>) => {
    setContent((prev) => ({ ...prev, ...partial }));
    setDirty(true);
    setSaveLabel("Есть несохранённые изменения");
  };

  const saveBrief = async (): Promise<BriefPayload | null> => {
    if (!briefId) return null;
    try {
      const payload = await updateBrief(briefId, content, version, etag);
      applyPayload(payload, {
        setContent,
        setBriefId,
        setVersion,
        setRevisionId,
        setEtag,
        setReadiness,
        setPreviews,
      });
      setDirty(false);
      setConflict(false);
      setSaveLabel(`Сохранено · v${payload.version}`);
      return payload;
    } catch (e) {
      if (e instanceof P105ApiError && e.status === 409) {
        setConflict(true);
        setSaveLabel("Конфликт версий");
        return null;
      }
      showToast(e instanceof Error ? e.message : "Ошибка сохранения");
      return null;
    }
  };

  const ensureSaved = async () => {
    if (!dirty) return true;
    return (await saveBrief()) !== null;
  };

  const onLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError(null);
    try {
      const session = await createSession(accountKey);
      setStoredToken(session.access_token);
      setAuthReady(true);
      setLoading(true);
      await loadBriefData();
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Не удалось войти");
    } finally {
      setLoading(false);
    }
  };

  const invalid = (field: string) =>
    Boolean(showErrors[step] && stepErrors(content, step, catalogs, spots).some((x) => x.field === field));

  const tryNext = async () => {
    const errs = stepErrors(content, step, catalogs, spots, true);
    if (errs.length) {
      setShowErrors((s) => ({ ...s, [step]: true }));
      errorSummaryRef.current?.focus();
      return;
    }
    if (!(await ensureSaved())) return;
    const next = Math.min(6, step + 1);
    setMaxReached((m) => Math.max(m, next));
    goStep(next);
  };

  const jumpStep = async (n: number) => {
    if (n > maxReached) {
      setLockMsg("Сначала пройдите предыдущие шаги");
      return;
    }
    setLockMsg(null);
    await ensureSaved();
    goStep(n);
  };

  if (!authReady) {
    return (
      <div className={styles.p105Shell}>
        {/* pragma: allowlist secret */}
        <div className={styles.briefWrap}>
          <div className={`${styles.card} ${styles.loginCard}`}>
            <h1 className={styles.h1}>Кабинет организатора</h1>
            <form onSubmit={onLogin}>
              <label className={styles.lbl} htmlFor="acct">
                Тестовый аккаунт
              </label>
              <select
                id="acct"
                className={styles.select}
                value={accountKey}
                onChange={(e) => setAccountKey(e.target.value)}
              >
                {ACCOUNTS.map((a) => (
                  <option key={a.key} value={a.key}>
                    {a.label}
                  </option>
                ))}
              </select>
              {loginError ? <p className={styles.err}>{loginError}</p> : null}
              <button type="submit" className={styles.btnPrimary} disabled={loading}>
                Войти
              </button>
            </form>
          </div>
        </div>
      </div>
    );
  }

  const stepMeta = WIZARD_STEPS[step - 1];
  const stepErrs = stepErrors(content, step, catalogs, spots, true);
  const canRequest = Boolean(readiness?.can_request_approval && reviewed);

  return (
    <div className={styles.p105Shell}>
      <div className={styles.briefWrap} id="main">
        {conflict ? (
          <div className={styles.conflictBanner} role="alert">
            <span>На сервере новее версия брифа. Перезагрузите данные.</span>
            <button
              type="button"
              className={styles.btn}
              onClick={() => {
                setLoading(true);
                loadBriefData().finally(() => setLoading(false));
              }}
            >
              Перезагрузить
            </button>
          </div>
        ) : null}

        <header className={styles.topbar}>
          <div className={styles.desktopHeader}>
            <div className={styles.brand}>
              <span className={styles.mark} aria-hidden />
              Кабинет организатора
            </div>
            <span className={styles.badgeTest}>Тестовый контур · без публикации</span>
            <button type="button" className={styles.btnQuiet} onClick={() => deleteSession().then(() => setAuthReady(false))}>
              Выйти
            </button>
          </div>
          <div className={styles.compactHeader}>
            <h1 className={styles.compactTitle}>Создать соревнование</h1>
            <div className={styles.compactMeta}>
              <span className={styles.badgeTest}>Тестовый контур</span>
              <span className={styles.compactProgress}>
                {step} из 6 · {stepMeta.short}
              </span>
            </div>
          </div>
        </header>

        <h1 className={`${styles.h1} ${styles.desktopHeader}`}>Создать соревнование</h1>

        <section className={styles.progress}>
          <div className={`${styles.progressHead} ${styles.progressHeadVerbose}`}>
            <span className={styles.progressNum}>{step} из 6</span>
            <span>{stepMeta.title}</span>
          </div>
          <div className={styles.bar}>
            <span className={styles.barFill} style={{ width: `${(step / 6) * 100}%` }} />
          </div>
          <ol className={styles.steps}>
            {WIZARD_STEPS.map((s) => {
              const st = stepErrors(content, s.n, catalogs, spots, true);
              const done = st.length === 0;
              const isCurrent = s.n === step;
              const disabled = s.n > maxReached;
              return (
                <li key={s.n}>
                  <button
                    type="button"
                    className={`${styles.stepBtn} ${isCurrent ? styles.stepBtnCurrent : ""} ${
                      disabled ? styles.stepBtnDisabled : ""
                    }`}
                    aria-current={isCurrent ? "step" : undefined}
                    aria-disabled={disabled || undefined}
                    onClick={() => jumpStep(s.n)}
                  >
                    <span
                      className={`${styles.stepNum} ${
                        showErrors[s.n] && st.length ? styles.stepNumError : done ? styles.stepNumDone : ""
                      }`}
                    >
                      {s.n}
                    </span>
                    <span className={styles.stepName}>{s.short}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </section>

        {lockMsg ? <p className={styles.lockMsg}>{lockMsg}</p> : null}

        <div className={styles.card}>
          <h2>{stepMeta.title}</h2>

          {showErrors[step] && stepErrs.length ? (
            <div className={styles.summary} tabIndex={-1} ref={errorSummaryRef} role="alert">
              <h3>Проверьте поля на этом шаге: {stepErrs.length}</h3>
              <ul>
                {stepErrs.map((e) => (
                  <li key={e.msg}>
                    <button type="button" className={styles.linkBtn}>
                      {e.msg}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}

          {step === 1 ? (
            <Step1 content={content} context={context} catalogs={catalogs} patch={patch} invalid={invalid} />
          ) : null}
          {step === 2 ? (
            <Step2
              content={content}
              catalogs={catalogs}
              knowledge={knowledge}
              rulesCatalog={rulesCatalog}
              patch={patch}
              invalid={invalid}
              rulesForDiscipline={rulesForDiscipline}
            />
          ) : null}
          {step === 3 ? (
            <Step3 content={content} catalogs={catalogs} spots={spots} patch={patch} invalid={invalid} />
          ) : null}
          {step === 4 ? (
            <Step4 content={content} catalogs={catalogs} patch={patch} invalid={invalid} />
          ) : null}
          {step === 5 ? (
            <Step5 content={content} catalogs={catalogs} patch={patch} invalid={invalid} />
          ) : null}
          {step === 6 && readiness && previews ? (
            <Step6
              readiness={readiness}
              previews={previews}
              preview={preview}
              setPreview={setPreview}
              reviewed={reviewed}
              setReviewed={setReviewed}
              onJumpStep={jumpStep}
              onAckReview={async () => {
                if (!briefId || !readiness.fingerprint) return;
                const p = await ackPreview(briefId, revisionId, readiness.fingerprint);
                applyPayload(p, {
                  setContent,
                  setBriefId,
                  setVersion,
                  setRevisionId,
                  setEtag,
                  setReadiness,
                  setPreviews,
                });
              }}
              onRequestApproval={async () => {
                if (!briefId || !readiness.fingerprint) return;
                const saved = dirty ? await saveBrief() : null;
                const fp = saved?.readiness.fingerprint ?? readiness.fingerprint;
                const rev = saved?.revision_id ?? revisionId;
                const p = await requestApproval(briefId, rev, fp);
                applyPayload(p, {
                  setContent,
                  setBriefId,
                  setVersion,
                  setRevisionId,
                  setEtag,
                  setReadiness,
                  setPreviews,
                });
                showToast("Запрос на согласование отправлен");
              }}
              canRequest={canRequest}
            />
          ) : null}
        </div>

        <footer className={styles.actionbar}>
          <div className={`${styles.actionInner} ${step === 6 ? styles.actionInnerTwo : ""}`}>
            <span className={styles.savestate}>{loading ? "Загрузка…" : saveLabel}</span>
            <div className={styles.actionGrp}>
              {step > 1 ? (
                <button type="button" className={styles.btnQuiet} onClick={() => jumpStep(step - 1)}>
                  Назад
                </button>
              ) : null}
              <button
                type="button"
                className={styles.btn}
                onClick={() => saveBrief().then((p) => p && showToast("Черновик сохранён"))}
              >
                Сохранить черновик
              </button>
              {step < 6 ? (
                <button type="button" className={styles.btnPrimary} onClick={tryNext}>
                  Далее
                </button>
              ) : null}
            </div>
          </div>
        </footer>
      </div>
      {toast ? <div className={styles.toast}>{toast}</div> : null}
    </div>
  );
}