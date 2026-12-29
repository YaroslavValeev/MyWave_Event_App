"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { EventReportPanel } from "@/components/EventReportPanel";
import { EventSectionNav } from "@/components/EventSectionNav";
import { JourneyGuidancePanel } from "@/components/JourneyGuidancePanel";
import { EligibilityStaffPanel } from "@/components/EligibilityStaffPanel";
import { LiveScoreboardPanel } from "@/components/LiveScoreboardPanel";
import { DayControlPanel } from "@/components/DayControlPanel";
import { FormNextRoundPanel } from "@/components/FormNextRoundPanel";
import { OrganizerChecklistPanel } from "@/components/OrganizerChecklistPanel";
import { PreparationActionList } from "@/components/PreparationActionList";
import { PublicationFeedPanel } from "@/components/PublicationFeedPanel";
import { StatusBadge } from "@/components/StatusBadge";
import {
  ApiError,
  ApplicationOut,
  CategoryOut,
  ChecklistItemOut,
  DocumentOut,
  EventDetail,
  EventRulesProfileOut,
  HeatOut,
  OfficialOut,
  OfficialProtocolRevision,
  ParticipantOut,
  ProtocolCaptureOut,
  ResultOut,
  ScoringEngineMeta,
  ScheduleHint,
  StartListEntryOut,
  TrainingSlotOut,
  addStartListEntry,
  assignJudgeToHeat,
  approveProtocolRevision,
  createHeat,
  decideEventApplication,
  deleteDocument,
  documentDownloadUrl,
  downloadProtocolRevisionDocxUrl,
  downloadProtocolRevisionPdfUrl,
  downloadProtocolRevisionUrl,
  fillStartList,
  officialProtocolDocxUrl,
  officialProtocolPdfUrl,
  getEventDetail,
  getEventRulesProfile,
  getMyApplication,
  getScheduleHint,
  getScoringEngine,
  getStoredToken,
  getStoredUser,
  isSessionExpiredError,
  listCategories,
  listChecklist,
  listDocuments,
  listEventApplications,
  listHeats,
  listOfficials,
  listParticipants,
  listProtocolCaptures,
  listProtocolRevisions,
  listResults,
  listStartList,
  listTrainingSlots,
  listJudgeAssignments,
  listJudgeScores,
  aggregateJudgeScores,
  submitJudgeScore,
  officialProtocolDownloadUrl,
  officialProtocolHtmlUrl,
  getOfficialProtocol,
  OfficialProtocolReadiness,
  protocolCaptureFileUrl,
  submitApplication,
  updateChecklistItem,
  updateHeatStatus,
  updateProtocolCapture,
  updateResultStatus,
  updateStartListStatus,
  uploadDocument,
  uploadProtocolCapture,
  upsertResultDraft,
  updateEventStatus,
} from "@/lib/api";
import { formatEventPeriod, loginHref, rememberLastEvent } from "@/lib/format";
import {
  DOCUMENT_KIND_LABELS,
  ENTRY_STATUS_LABELS,
  PROTOCOL_KIND_LABELS,
  categoryDisplayLabel,
  disciplineDisplayLabel,
  labelOf,
} from "@/lib/labels";
import { resolveScheduleSection } from "@/lib/schedule-hint";
import { medicalStatus, medicalSummary } from "@/lib/medical-status";
import { isBroadcastRole, isJudgeRole, isStaffRole } from "@/lib/roles";
import {
  listScoreDrafts,
  markScoreDraftBlocked,
  markScoreDraftConflict,
  removeScoreDraft,
  saveScoreDraft,
  type LocalScoreDraft,
} from "@/lib/scoreDrafts";
import styles from "../events.module.css";

type TabId =
  | "overview"
  | "feed"
  | "checklist"
  | "participants"
  | "slots"
  | "docs"
  | "protocol"
  | "report"
  | "scoring"
  | "heats"
  | "results"
  | "scoreboard"
  | "apps";

const ALL_TABS: TabId[] = [
  "overview",
  "feed",
  "checklist",
  "participants",
  "slots",
  "docs",
  "protocol",
  "report",
  "scoring",
  "heats",
  "results",
  "scoreboard",
  "apps",
];

function visibleTabs(role: string | undefined, isGuest: boolean): TabId[] {
  if (isGuest) return ["overview", "results", "feed", "scoreboard"];
  if (isStaffRole(role ?? "")) return ALL_TABS;
  if (role === "judge") {
    return ["overview", "feed", "scoring", "heats", "protocol", "results", "scoreboard", "participants"];
  }
  if (isBroadcastRole(role)) {
    return ["overview", "feed", "heats", "results", "scoreboard", "participants", "docs", "report"];
  }
  if (role === "support") {
    return ["overview", "feed", "participants", "docs", "results", "scoreboard", "apps"];
  }
  return ["overview", "feed", "apps", "participants", "slots", "docs", "results", "scoreboard"];
}

export default function EventDetailPage() {
  const params = useParams<{ id: string }>();
  const eventId = params.id;
  const [sessionExpired, setSessionExpired] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [detail, setDetail] = useState<EventDetail | null>(null);
  const [categories, setCategories] = useState<CategoryOut[]>([]);
  const [participants, setParticipants] = useState<ParticipantOut[]>([]);
  const [documents, setDocuments] = useState<DocumentOut[]>([]);
  const [checklist, setChecklist] = useState<ChecklistItemOut[]>([]);
  const [checklistDone, setChecklistDone] = useState(0);
  const [heats, setHeats] = useState<HeatOut[]>([]);
  const [selectedHeatId, setSelectedHeatId] = useState<number | null>(null);
  const [startList, setStartList] = useState<StartListEntryOut[]>([]);
  const [heatCode, setHeatCode] = useState("");
  const [heatTitle, setHeatTitle] = useState("");
  const [addParticipantId, setAddParticipantId] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadKind, setUploadKind] = useState("other");
  const [uploadBusy, setUploadBusy] = useState(false);
  const [rulesProfile, setRulesProfile] = useState<EventRulesProfileOut | null>(null);
  const [protocols, setProtocols] = useState<ProtocolCaptureOut[]>([]);
  const [protocolTitle, setProtocolTitle] = useState("");
  const [protocolKind, setProtocolKind] = useState("judge_sheet");
  const [protocolFileName, setProtocolFileName] = useState<string | null>(null);
  const [protocolBusy, setProtocolBusy] = useState(false);
  const [protocolRevisions, setProtocolRevisions] = useState<OfficialProtocolRevision[]>([]);
  const [revisionNote, setRevisionNote] = useState("");
  const [revisionBusy, setRevisionBusy] = useState(false);
  const [protocolReadiness, setProtocolReadiness] = useState<OfficialProtocolReadiness | null>(null);
  const [exportBusy, setExportBusy] = useState(false);
  const [scoringEngine, setScoringEngine] = useState<ScoringEngineMeta | null>(null);
  const [judgeScores, setJudgeScores] = useState<
    Awaited<ReturnType<typeof listJudgeScores>>
  >([]);
  const [scoreParticipantId, setScoreParticipantId] = useState("");
  const [scoreAttemptNo, setScoreAttemptNo] = useState(1);
  const [criteriaValues, setCriteriaValues] = useState<Record<string, string>>({});
  const [scoreBusy, setScoreBusy] = useState(false);
  const [scoreDrafts, setScoreDrafts] = useState<LocalScoreDraft[]>([]);
  const [judgeAssignEmail, setJudgeAssignEmail] = useState("");
  const [judgeAssignments, setJudgeAssignments] = useState<
    Awaited<ReturnType<typeof listJudgeAssignments>>
  >([]);
  const [results, setResults] = useState<ResultOut[]>([]);
  const [resultParticipantId, setResultParticipantId] = useState("");
  const [resultScore, setResultScore] = useState("");
  const [resultPlace, setResultPlace] = useState("");
  const [officials, setOfficials] = useState<OfficialOut[]>([]);
  const [training, setTraining] = useState<TrainingSlotOut[]>([]);
  const [hint, setHint] = useState<ScheduleHint | null>(null);
  const [onlyBooked, setOnlyBooked] = useState(false);
  const [filter, setFilter] = useState("");
  const [slotsLoading, setSlotsLoading] = useState(false);
  const [myApp, setMyApp] = useState<ApplicationOut | null>(null);
  const [pendingApps, setPendingApps] = useState<ApplicationOut[]>([]);
  const [categoryId, setCategoryId] = useState<string>("");
  const [region, setRegion] = useState("");
  const [club, setClub] = useState("");
  const [appMessage, setAppMessage] = useState<string | null>(null);
  const [appBusy, setAppBusy] = useState(false);
  const [tab, setTab] = useState<TabId>("overview");
  const user = getStoredUser();
  const isGuest = !user;
  const isArchived = Boolean(detail?.archived);
  const canOrganize = isStaffRole(user?.role ?? "");
  const canModerate = canOrganize && !isArchived;
  const canUploadProtocol = !isArchived && (canModerate || user?.role === "judge");
  const canJudge = canUploadProtocol;
  const allowedTabs = visibleTabs(user?.role, isGuest);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      const token = getStoredToken();
      try {
        const [d, cats, offs, schedule] = await Promise.all([
          getEventDetail(token, eventId),
          listCategories(token, eventId),
          listOfficials(token, eventId),
          getScheduleHint(token, eventId).catch(() => null),
        ]);
        if (cancelled) return;
        setDetail(d);
        setCategories(cats);
        setOfficials(offs);
        setHint(schedule);
        rememberLastEvent(eventId);

        if (!token) {
          const [published, heatItems] = await Promise.all([
            listResults(null, eventId, "published").catch(() => []),
            listHeats(null, eventId).catch(() => []),
          ]);
          if (!cancelled) {
            setResults(published);
            setHeats(heatItems);
          }
          return;
        }

        const [parts, docs, mine, checks, heatItems, resultItems, profile, protoItems, engine, scores] =
          await Promise.all([
          listParticipants(token, eventId),
          listDocuments(token, eventId),
          getMyApplication(token, eventId).catch(() => null),
          listChecklist(token, eventId).catch(() => ({ items: [], total: 0, done_count: 0 })),
          listHeats(token, eventId).catch(() => []),
          listResults(token, eventId).catch(() => []),
          getEventRulesProfile(token, eventId).catch(() => null),
          listProtocolCaptures(token, eventId).catch(() => []),
          getScoringEngine(token, eventId).catch(() => null),
          listJudgeScores(token, eventId).catch(() => []),
        ]);
        if (cancelled) return;
        setParticipants(parts);
        setDocuments(docs);
        setMyApp(mine);
        setChecklist(checks.items);
        setChecklistDone(checks.done_count);
        setHeats(heatItems);
        setResults(resultItems);
        setRulesProfile(profile);
        setProtocols(protoItems);
        setScoringEngine(engine);
        setJudgeScores(scores);
        setScoreDrafts(listScoreDrafts(String(getStoredUser()?.id ?? ""), eventId));
        if (engine?.criteria?.length) {
          setCriteriaValues(Object.fromEntries(engine.criteria.map((c) => [c, ""])));
        }
        if (heatItems.length > 0) {
          setSelectedHeatId(heatItems[0].id);
          try {
            setStartList(await listStartList(token, eventId, heatItems[0].id));
          } catch {
            setStartList([]);
          }
        }
        const stored = getStoredUser();
        if (stored && isStaffRole(stored.role)) {
          try {
            setPendingApps(await listEventApplications(token, eventId, "pending"));
          } catch {
            setPendingApps([]);
          }
          try {
            const bundle = await getOfficialProtocol(token, eventId);
            setProtocolReadiness(bundle.readiness);
          } catch {
            setProtocolReadiness(null);
          }
          try {
            setJudgeAssignments(await listJudgeAssignments(token, eventId));
          } catch {
            setJudgeAssignments([]);
          }
        }
      } catch (err) {
        if (cancelled) return;
        if (isSessionExpiredError(err)) {
          setSessionExpired(true);
          try {
            const [d, cats, offs, schedule, published, heatItems] = await Promise.all([
              getEventDetail(null, eventId),
              listCategories(null, eventId),
              listOfficials(null, eventId),
              getScheduleHint(null, eventId).catch(() => null),
              listResults(null, eventId, "published").catch(() => []),
              listHeats(null, eventId).catch(() => []),
            ]);
            if (cancelled) return;
            setDetail(d);
            setCategories(cats);
            setOfficials(offs);
            setHint(schedule);
            setResults(published);
            setHeats(heatItems);
            setError(null);
          } catch {
            if (!cancelled) {
              setError("Сессия истекла. Войдите снова, чтобы продолжить.");
            }
          }
          return;
        }
        setError(err instanceof ApiError ? err.message : "Ошибка загрузки события");
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [eventId]);

  const loadSlots = useCallback(
    async (bookedOnly: boolean) => {
      const token = getStoredToken();
      if (!token) return;
      setSlotsLoading(true);
      try {
        const slots = await listTrainingSlots(token, eventId, { onlyBooked: bookedOnly });
        setTraining(slots);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : "Не удалось загрузить слоты");
      } finally {
        setSlotsLoading(false);
      }
    },
    [eventId],
  );

  useEffect(() => {
    if (!detail) return;
    void loadSlots(onlyBooked);
  }, [detail, onlyBooked, loadSlots]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return participants;
    return participants.filter((p) => {
      const hay = `${p.full_name} ${p.name_latin || ""} ${p.region || ""} ${p.city || ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [filter, participants]);

  const medicalStats = useMemo(() => medicalSummary(participants), [participants]);

  const catById = useMemo(() => {
    const map = new Map<number, CategoryOut>();
    for (const c of categories) map.set(c.id, c);
    return map;
  }, [categories]);

  async function downloadDoc(doc: DocumentOut) {
    const token = getStoredToken();
    if (!token) return;
    const res = await fetch(documentDownloadUrl(eventId, doc.id), {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      setError("Не удалось скачать документ");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = doc.file_name;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function onSubmitApplication() {
    const token = getStoredToken();
    if (!token) return;
    if (!categoryId) {
      setError("Выберите категорию — без неё заявку не примем.");
      return;
    }
    setAppBusy(true);
    setAppMessage(null);
    setError(null);
    try {
      const created = await submitApplication(token, eventId, {
        category_id: categoryId ? Number(categoryId) : null,
        region: region.trim() || null,
        club: club.trim() || null,
      });
      setMyApp(created);
      setAppMessage("Заявка отправлена и ждёт решения организатора.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось подать заявку");
    } finally {
      setAppBusy(false);
    }
  }

  async function onDecideApp(id: number, status: "accepted" | "rejected") {
    const token = getStoredToken();
    if (!token) return;
    setAppBusy(true);
    try {
      await decideEventApplication(token, eventId, id, status);
      setPendingApps(await listEventApplications(token, eventId, "pending"));
      setParticipants(await listParticipants(token, eventId));
      setAppMessage(status === "accepted" ? "Заявка принята." : "Заявка отклонена.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Ошибка решения по заявке");
    } finally {
      setAppBusy(false);
    }
  }

  async function refreshChecklist(token: string) {
    const checks = await listChecklist(token, eventId);
    setChecklist(checks.items);
    setChecklistDone(checks.done_count);
  }

  async function onToggleChecklist(item: ChecklistItemOut) {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    try {
      await updateChecklistItem(token, eventId, item.id, !item.is_done);
      await refreshChecklist(token);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось обновить чеклист");
    }
  }

  async function onUploadProtocol(file: File | null) {
    const token = getStoredToken();
    if (!token || !file || !canUploadProtocol) return;
    setProtocolBusy(true);
    setError(null);
    try {
      await uploadProtocolCapture(token, eventId, file, {
        title: protocolTitle.trim() || file.name,
        kind: protocolKind,
        heat_id: selectedHeatId ?? undefined,
      });
      setProtocolTitle("");
      setProtocolFileName(null);
      setProtocols(await listProtocolCaptures(token, eventId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось загрузить протокол");
    } finally {
      setProtocolBusy(false);
    }
  }

  async function downloadProtocol(item: ProtocolCaptureOut) {
    const token = getStoredToken();
    if (!token) return;
    const res = await fetch(protocolCaptureFileUrl(eventId, item.id), {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!res.ok) {
      setError("Не удалось скачать протокол");
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = item.file_name;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function onVerifyProtocol(item: ProtocolCaptureOut, status: "verified" | "published" | "rejected") {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    try {
      await updateProtocolCapture(token, eventId, item.id, { status });
      setProtocols(await listProtocolCaptures(token, eventId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось обновить статус протокола");
    }
  }

  async function refreshProtocolReadiness() {
    const token = getStoredToken();
    if (!token || !canOrganize) return;
    try {
      const bundle = await getOfficialProtocol(token, eventId);
      setProtocolReadiness(bundle.readiness);
    } catch {
      setProtocolReadiness(null);
    }
  }

  const refreshProtocolRevisions = useCallback(async () => {
    const token = getStoredToken();
    if (!token || !canOrganize) return;
    try {
      setProtocolRevisions(await listProtocolRevisions(token, eventId));
    } catch {
      setProtocolRevisions([]);
    }
  }, [canOrganize, eventId]);

  useEffect(() => {
    void refreshProtocolRevisions();
  }, [refreshProtocolRevisions]);

  async function onApproveProtocolRevision() {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    setRevisionBusy(true);
    setError(null);
    try {
      await approveProtocolRevision(token, eventId, revisionNote);
      setRevisionNote("");
      await refreshProtocolRevisions();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось утвердить ревизию протокола");
    } finally {
      setRevisionBusy(false);
    }
  }

  async function downloadAuthorizedFile(url: string, filename: string) {
    const token = getStoredToken();
    if (!token) return;
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) throw new ApiError("Не удалось скачать файл", response.status);
    const blob = await response.blob();
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    link.click();
    URL.revokeObjectURL(objectUrl);
  }

  async function downloadProtocolRevision(
    revision: OfficialProtocolRevision,
    format: "json" | "pdf" | "docx" = "json",
  ) {
    try {
      const slug = detail?.slug || `event-${eventId}`;
      const base = `${slug}-protocol-r${revision.revision_no}`;
      if (format === "pdf") {
        await downloadAuthorizedFile(downloadProtocolRevisionPdfUrl(eventId, revision.id), `${base}.pdf`);
      } else if (format === "docx") {
        await downloadAuthorizedFile(downloadProtocolRevisionDocxUrl(eventId, revision.id), `${base}.docx`);
      } else {
        await downloadAuthorizedFile(downloadProtocolRevisionUrl(eventId, revision.id), `${base}.json`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось скачать ревизию");
    }
  }

  async function downloadLiveProtocolDoc(format: "pdf" | "docx") {
    if (!canOrganize) return;
    setExportBusy(true);
    setError(null);
    try {
      const slug = detail?.slug || `event-${eventId}`;
      const url = format === "pdf" ? officialProtocolPdfUrl(eventId) : officialProtocolDocxUrl(eventId);
      await downloadAuthorizedFile(url, `${slug}-protocol-live.${format}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось скачать протокол");
    } finally {
      setExportBusy(false);
    }
  }

  async function downloadOfficialProtocolJson() {
    const token = getStoredToken();
    if (!token || !canOrganize) return;
    setExportBusy(true);
    setError(null);
    try {
      const res = await fetch(officialProtocolDownloadUrl(eventId), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new ApiError("Не удалось скачать официальный протокол", res.status);
      }
      const blob = await res.blob();
      const slug = detail?.slug || `event-${eventId}`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${slug}-official-protocol.json`;
      a.click();
      URL.revokeObjectURL(url);
      await refreshProtocolReadiness();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось экспортировать протокол");
    } finally {
      setExportBusy(false);
    }
  }

  async function openOfficialProtocolHtml() {
    const token = getStoredToken();
    if (!token || !canOrganize) return;
    setExportBusy(true);
    setError(null);
    try {
      const res = await fetch(officialProtocolHtmlUrl(eventId), {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) {
        throw new ApiError("Не удалось открыть печатную версию", res.status);
      }
      const html = await res.text();
      const w = window.open("", "_blank");
      if (w) {
        w.document.write(html);
        w.document.close();
      }
      await refreshProtocolReadiness();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось открыть HTML-протокол");
    } finally {
      setExportBusy(false);
    }
  }

  function refreshScoreDrafts() {
    const uid = getStoredUser()?.id;
    if (!uid) {
      setScoreDrafts([]);
      return;
    }
    setScoreDrafts(listScoreDrafts(String(uid), eventId));
  }

  async function onSubmitJudgeScore() {
    const token = getStoredToken();
    if (!token || !canJudge || !scoringEngine) return;
    const pid = Number(scoreParticipantId);
    if (!pid) {
      setError("Выберите участника для оценки.");
      return;
    }
    const criteria: Record<string, number> = {};
    for (const key of scoringEngine.criteria) {
      const raw = criteriaValues[key];
      const num = Number(raw);
      if (raw === "" || Number.isNaN(num)) {
        setError(`Заполните критерий: ${scoringEngine.criteria_labels_ru[key] || key}`);
        return;
      }
      criteria[key] = num;
    }
    const existingMine = judgeScores.find(
      (s) =>
        s.participant_id === pid &&
        s.attempt_no === scoreAttemptNo &&
        (selectedHeatId == null || s.heat_id === selectedHeatId) &&
        user &&
        String(s.judge_user_id) === String(user.id),
    );
    const idempotencyKey = crypto.randomUUID();
    const payload = {
      participant_id: pid,
      heat_id: selectedHeatId,
      attempt_no: scoreAttemptNo,
      criteria,
      expected_version: existingMine?.version ?? null,
      idempotency_key: idempotencyKey,
    };
    setScoreBusy(true);
    setError(null);
    try {
      await submitJudgeScore(token, eventId, payload);
      setJudgeScores(await listJudgeScores(token, eventId));
      refreshScoreDrafts();
    } catch (err) {
      const offline =
        typeof navigator !== "undefined" && navigator.onLine === false;
      const networkish =
        !(err instanceof ApiError) ||
        err.status === 0 ||
        err.status >= 500 ||
        /Failed to fetch|NetworkError|network/i.test(err.message);
      if (offline || networkish) {
        const uid = String(user?.id ?? "");
        saveScoreDraft(uid, eventId, {
          participant_id: pid,
          heat_id: selectedHeatId,
          attempt_no: scoreAttemptNo,
          criteria,
          expected_version: existingMine?.version ?? null,
          idempotency_key: idempotencyKey,
          status: "queued",
          lastError: err instanceof Error ? err.message : "offline",
        });
        refreshScoreDrafts();
        setAppMessage("Нет сети: оценка сохранена локально. Отправьте очередь, когда связь вернётся.");
      } else if (err instanceof ApiError && err.status === 409) {
        setError(err.message);
      } else {
        setError(err instanceof ApiError ? err.message : "Не удалось сохранить оценку судьи");
      }
    } finally {
      setScoreBusy(false);
    }
  }

  async function flushScoreDrafts() {
    const token = getStoredToken();
    if (!token || !canJudge) return;
    setScoreBusy(true);
    setError(null);
    try {
      const uid = String(getStoredUser()?.id ?? "");
      const drafts = listScoreDrafts(uid, eventId);
      for (const draft of drafts) {
        if (draft.status === "conflict" || draft.status === "blocked") continue;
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
          removeScoreDraft(uid, eventId, draft.id);
        } catch (err) {
          if (err instanceof ApiError && err.status === 409) {
            markScoreDraftConflict(uid, eventId, draft.id, err.message);
            setError(err.message);
          } else if (err instanceof ApiError && err.status === 403) {
            markScoreDraftBlocked(uid, eventId, draft.id, err.message);
            setError(err.message);
          } else {
            throw err;
          }
        }
      }
      setJudgeScores(await listJudgeScores(token, eventId));
      refreshScoreDrafts();
      setAppMessage("Очередь оценок синхронизирована.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось отправить очередь оценок");
    } finally {
      setScoreBusy(false);
    }
  }

  async function onAggregateScores() {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    const pid = Number(scoreParticipantId);
    if (!pid) {
      setError("Выберите участника для агрегации.");
      return;
    }
    setScoreBusy(true);
    setError(null);
    try {
      const panel = await aggregateJudgeScores(token, eventId, {
        participant_id: pid,
        heat_id: selectedHeatId,
        attempt_no: scoreAttemptNo,
        write_result_draft: true,
      });
      setJudgeScores(await listJudgeScores(token, eventId));
      setResults(await listResults(token, eventId));
      setAppMessage(
        `Панель: ${panel.panel_score} (${panel.judge_count} судей). Черновик result #${panel.result_id ?? "—"}.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось агрегировать оценки");
    } finally {
      setScoreBusy(false);
    }
  }

  async function onUploadDoc(file: File | null) {
    const token = getStoredToken();
    if (!token || !file || !canModerate) return;
    setUploadBusy(true);
    setError(null);
    try {
      await uploadDocument(token, eventId, file, {
        title: uploadTitle.trim() || file.name,
        kind: uploadKind,
        language: "ru",
      });
      setDocuments(await listDocuments(token, eventId));
      setUploadTitle("");
      await refreshChecklist(token);
      const d = await getEventDetail(token, eventId);
      setDetail(d);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось загрузить документ");
    } finally {
      setUploadBusy(false);
    }
  }

  async function onDeleteDoc(doc: DocumentOut) {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    if (!window.confirm(`Удалить «${doc.title}»?`)) return;
    try {
      await deleteDocument(token, eventId, doc.id);
      setDocuments(await listDocuments(token, eventId));
      await refreshChecklist(token);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось удалить документ");
    }
  }

  async function onCreateHeat() {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    if (!heatCode.trim() || !heatTitle.trim()) {
      setError("Укажите код и название heat");
      return;
    }
    try {
      const heat = await createHeat(token, eventId, {
        code: heatCode.trim(),
        title: heatTitle.trim(),
        heat_number: heats.length + 1,
        category_id: categoryId ? Number(categoryId) : null,
      });
      const items = await listHeats(token, eventId);
      setHeats(items);
      setSelectedHeatId(heat.id);
      setHeatCode("");
      setHeatTitle("");
      await refreshChecklist(token);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось создать heat");
    }
  }

  async function loadStartList(heatId: number) {
    const token = getStoredToken();
    if (!token) return;
    try {
      setStartList(await listStartList(token, eventId, heatId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось загрузить start list");
    }
  }

  async function onSelectHeat(heatId: number) {
    setSelectedHeatId(heatId);
    await loadStartList(heatId);
    const token = getStoredToken();
    if (token && canModerate) {
      try {
        setJudgeAssignments(await listJudgeAssignments(token, eventId));
      } catch {
        setJudgeAssignments([]);
      }
    }
  }

  async function onAssignJudge() {
    const token = getStoredToken();
    if (!token || !canModerate || !selectedHeatId) return;
    const email = judgeAssignEmail.trim();
    if (!email) {
      setError("Укажите email судьи, который уже входил в приложение");
      return;
    }
    try {
      await assignJudgeToHeat(token, eventId, { judge_email: email, heat_id: selectedHeatId });
      setJudgeAssignments(await listJudgeAssignments(token, eventId));
      setJudgeAssignEmail("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось назначить судью");
    }
  }

  async function onAddToStartList() {
    const token = getStoredToken();
    if (!token || !canModerate || !selectedHeatId) return;
    const pid = Number(addParticipantId);
    if (!pid) {
      setError("Выберите участника");
      return;
    }
    try {
      await addStartListEntry(token, eventId, selectedHeatId, {
        participant_id: pid,
        start_order: startList.length + 1,
      });
      await loadStartList(selectedHeatId);
      setAddParticipantId("");
      await refreshChecklist(token);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось добавить в start list");
    }
  }

  async function onFillStartList() {
    const token = getStoredToken();
    if (!token || !canModerate || !selectedHeatId) return;
    try {
      await fillStartList(
        token,
        eventId,
        selectedHeatId,
        categoryId ? Number(categoryId) : null,
      );
      await loadStartList(selectedHeatId);
      await refreshChecklist(token);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось заполнить start list");
    }
  }

  async function onSaveResultDraft() {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    const pid = Number(resultParticipantId);
    if (!pid) {
      setError("Выберите участника для результата");
      return;
    }
    try {
      await upsertResultDraft(token, eventId, {
        participant_id: pid,
        score: resultScore ? Number(resultScore) : null,
        place: resultPlace ? Number(resultPlace) : null,
        heat_id: selectedHeatId,
      });
      setResults(await listResults(token, eventId));
      setResultScore("");
      setResultPlace("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось сохранить draft result");
    }
  }

  async function onResultStatus(row: ResultOut, status: "verified" | "published" | "void" | "draft") {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    try {
      await updateResultStatus(token, eventId, row.id, status);
      setResults(await listResults(token, eventId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось сменить статус результата");
    }
  }

  async function onCallNextAthlete() {
    const token = getStoredToken();
    if (!token || !canModerate || !queueStartListLinked || queueHeatId == null) return;
    const nextId = dayControl.nextEntryId;
    if (nextId == null) return;
    const entry = startList.find((e) => e.id === nextId);
    if (!entry) return;
    if (selectedHeatId !== queueHeatId) {
      setSelectedHeatId(queueHeatId);
    }
    await onEntryStatus(entry, "on_water");
  }

  async function onEntryStatus(entry: StartListEntryOut, status: string) {
    const token = getStoredToken();
    if (!token || !canModerate || !selectedHeatId) return;
    try {
      await updateStartListStatus(token, eventId, selectedHeatId, entry.id, status);
      await loadStartList(selectedHeatId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось обновить статус");
    }
  }

  async function onHeatStatus(heat: HeatOut, status: string) {
    const token = getStoredToken();
    if (!token || !canModerate) return;
    try {
      await updateHeatStatus(token, eventId, heat.id, status);
      setHeats(await listHeats(token, eventId));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось обновить heat");
    }
  }

  useEffect(() => {
    if (selectedHeatId != null) {
      void loadStartList(selectedHeatId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedHeatId, eventId]);

  useEffect(() => {
    const raw = typeof window !== "undefined" ? window.location.hash.replace("#", "") : "";
    if (raw && (allowedTabs as string[]).includes(raw)) {
      setTab(raw as TabId);
      return;
    }
    // Staff land on day control + phase tabs; guests stay on overview.
    if ((allowedTabs as string[]).includes("heats") && tab === "overview") {
      setTab("heats");
    } else if (!(allowedTabs as string[]).includes(tab)) {
      setTab((allowedTabs[0] as TabId) || "overview");
    }
  }, [eventId, allowedTabs.join("|")]);

  function selectTab(id: TabId) {
    setTab(id);
    if (typeof window !== "undefined") {
      history.replaceState(null, "", `#${id}`);
    }
  }

  const liveHeat = heats.find((h) => h.status === "on_water") ?? heats.find((h) => h.status === "ready");
  const publishedResults = results.filter((r) => r.status === "published");
  const judgesNeededPerAttempt = 3;
  const queueHeatId = liveHeat?.id ?? selectedHeatId;
  const queueStartListLinked =
    Boolean(getStoredToken()) &&
    queueHeatId != null &&
    selectedHeatId === queueHeatId &&
    heats.some((h) => h.id === queueHeatId);

  const dayControl = useMemo(() => {
    if (!queueStartListLinked || queueHeatId == null) {
      return {
        dataConnected: false as const,
        nowOnWater: null as string | null,
        nextAthlete: null as string | null,
        nextEntryId: null as number | null,
        awaitingScoresCount: undefined as number | undefined,
        unassignedJudgesCount: undefined as number | undefined,
        judgesAssigned: 0,
      };
    }
    const onWaterEntry = startList.find((e) => e.status === "on_water");
    const onWaterAthlete = onWaterEntry
      ? participants.find((p) => p.id === onWaterEntry.participant_id)
      : null;
    const nowOnWater = onWaterAthlete
      ? `${onWaterEntry?.bib_number ? `№${onWaterEntry.bib_number} ` : ""}${onWaterAthlete.full_name} — на воде`
      : liveHeat?.status === "on_water"
        ? `${liveHeat.code} · ${liveHeat.title} — на воде`
        : null;
    const activeIdx = onWaterEntry ? startList.indexOf(onWaterEntry) : -1;
    const nextEntry =
      startList
        .slice(activeIdx + 1)
        .find((e) => !["dns", "dnf", "completed"].includes(e.status)) ??
      (activeIdx < 0
        ? startList.find((e) => !["dns", "dnf", "completed", "on_water"].includes(e.status))
        : undefined);
    const nextAthleteRow = nextEntry
      ? participants.find((p) => p.id === nextEntry.participant_id)
      : null;
    const nextAthlete = nextAthleteRow
      ? `${nextEntry?.bib_number ? `№${nextEntry.bib_number} ` : ""}${nextAthleteRow.full_name}`
      : null;
    const judgesAssigned = judgeAssignments.filter((a) => a.heat_id === queueHeatId).length;
    const unassignedJudgesCount = Math.max(0, judgesNeededPerAttempt - judgesAssigned);
    const awaitingScoresCount = startList.filter((entry) => {
      if (!["completed", "on_water"].includes(entry.status)) return false;
      const sheetCount = judgeScores.filter(
        (s) =>
          s.participant_id === entry.participant_id &&
          s.heat_id === queueHeatId &&
          s.attempt_no === scoreAttemptNo,
      ).length;
      return sheetCount < judgesNeededPerAttempt;
    }).length;
    return {
      dataConnected: true as const,
      nowOnWater,
      nextAthlete,
      nextEntryId: nextEntry?.id ?? null,
      awaitingScoresCount,
      unassignedJudgesCount,
      judgesAssigned,
    };
  }, [
    judgeAssignments,
    judgeScores,
    liveHeat,
    participants,
    queueHeatId,
    queueStartListLinked,
    scoreAttemptNo,
    startList,
  ]);

  const protocolBlockers = useMemo(() => {
    if (!protocolReadiness?.blockers?.length) return undefined;
    const LABELS: Record<string, { label: string; owner: string }> = {
      training_or_draft_event: {
        label: "Учебное или черновое событие — официальное утверждение запрещено",
        owner: "организатор",
      },
      rules_profile_missing: {
        label: "Не задан профиль правил события",
        owner: "организатор",
      },
      draft_rules_pack: {
        label: "Пакет правил в черновике — нужно подтверждение главного судьи",
        owner: "главный судья",
      },
      no_published_results_or_protocol_captures: {
        label: "Нет опубликованных результатов или вложений протокола",
        owner: "организатор / секретарь",
      },
      chief_judge_required: {
        label: "Назначить главного судьи в составе официальных лиц",
        owner: "главный судья",
      },
    };
    return protocolReadiness.blockers.map((raw, index) => {
      const key = raw.replace(/\s+/g, "_");
      const mapped = LABELS[key] ?? LABELS[raw];
      return {
        code: key.slice(0, 48) || `blocker-${index}`,
        label: mapped?.label ?? raw,
        owner: mapped?.owner,
      };
    });
  }, [protocolReadiness]);

  const scoringAttemptMax = scoringEngine?.max_attempt_no ?? 1;
  const scoringAttemptNumbers = useMemo(
    () => Array.from({ length: Math.max(1, scoringAttemptMax) }, (_, i) => i + 1),
    [scoringAttemptMax],
  );

  useEffect(() => {
    const token = getStoredToken();
    if (!token || selectedHeatId == null) return;
    const heat = heats.find((h) => h.id === selectedHeatId);
    let cancelled = false;
    getScoringEngine(token, eventId, {
      category_id: heat?.category_id ?? null,
      heat_id: selectedHeatId,
    })
      .then((meta) => {
        if (!cancelled) setScoringEngine(meta);
      })
      .catch(() => {
        if (!cancelled) setScoringEngine(null);
      });
    return () => {
      cancelled = true;
    };
  }, [eventId, heats, selectedHeatId]);

  const scheduleSection = useMemo(
    () => (detail ? resolveScheduleSection(detail, hint) : null),
    [detail, hint],
  );

  const tabs: { id: TabId; label: string }[] = [
    { id: "overview", label: "Обзор" },
    { id: "feed", label: "Лента" },
    { id: "checklist", label: `Подготовка (${checklistDone}/${checklist.length || 7})` },
    { id: "participants", label: `Состав (${participants.length})` },
    { id: "slots", label: "Слоты" },
    { id: "docs", label: `Документы (${documents.length})` },
    { id: "protocol", label: `Протокол (${protocols.length})` },
    { id: "report", label: "Отчёт" },
    { id: "scoring", label: "Судейство" },
    { id: "heats", label: `Заезды (${heats.length})` },
    { id: "results", label: "Результаты" },
    { id: "scoreboard", label: "Табло" },
    {
      id: "apps",
      label: canModerate ? `Заявки (${pendingApps.length})` : "Заявка",
    },
  ];

  return (
    <>
      <AppHeader subtitle="Карточка события" />
      <main id="main" className={`${styles.main} ${canOrganize && detail ? styles.staffWorkspace : ""}`}>
        <p className={styles.muted}>
          <Link href="/events">← К списку событий</Link>
        </p>

        {sessionExpired ? (
          <div className={styles.nextAction} role="status">
            <strong>Сессия истекла</strong>
            <p className={styles.muted}>Войдите снова — вернёмся на эту карточку события.</p>
            <Link href={loginHref(`/events/${eventId}`)} className="btn btnPrimary btnSm">
              Войти снова
            </Link>
          </div>
        ) : null}

        {error && !sessionExpired ? (
          <div className={styles.panel} role="alert">
            <p className={styles.error}>{error}</p>
          </div>
        ) : null}

        {detail ? (
          <>
            <section className={styles.eventBanner}>
              <div className={styles.itemHead}>
                <h1 className={styles.bannerTitle}>{detail.title}</h1>
                <StatusBadge status={detail.status} />
              </div>
              {detail.archived ? (
                <div className={styles.panel} role="status">
                  <strong>Архив</strong>
                  <p className={styles.muted}>
                    Событие завершено или отменено — только просмотр. Экспорт протокола доступен.
                  </p>
                  {canOrganize ? (
                    <button
                      type="button"
                      className="btn btnPrimary btnSm"
                      onClick={() => {
                        const token = getStoredToken();
                        if (!token) return;
                        void updateEventStatus(token, eventId, "live")
                          .then(() => getEventDetail(token, eventId))
                          .then((d) => setDetail(d))
                          .catch((err) =>
                            setError(err instanceof ApiError ? err.message : "Не удалось открыть событие"),
                          );
                      }}
                    >
                      Вернуть в работу
                    </button>
                  ) : null}
                </div>
              ) : null}
              {detail.description ? <p className={styles.itemDesc}>{detail.description}</p> : null}
              <dl className={styles.meta}>
                <div>
                  <dt>Город</dt>
                  <dd>{detail.city || "—"}</dd>
                </div>
                <div>
                  <dt>Даты</dt>
                  <dd>{formatEventPeriod(detail.starts_at, detail.ends_at)}</dd>
                </div>
                <div>
                  <dt>Дисциплины</dt>
                  <dd>{detail.disciplines || "—"}</dd>
                </div>
                <div>
                  <dt>Состав</dt>
                  <dd>
                    {detail.participants_count} участников · {detail.categories_count} категорий
                  </dd>
                </div>
              </dl>
            </section>

            <DayControlPanel
              eventId={String(eventId)}
              canJudge={Boolean(user && isJudgeRole(user.role))}
              canModerate={canModerate}
              isTrainingEvent={
                Boolean(scoringEngine?.training_scale) ||
                detail.status === "draft" ||
                Boolean(detail.archived)
              }
              dataConnected={dayControl.dataConnected}
              nowOnWater={dayControl.dataConnected ? dayControl.nowOnWater : null}
              nextAthlete={dayControl.dataConnected ? dayControl.nextAthlete : null}
              notEligibleCount={participants.filter((p) => p.has_medical_cert === false).length}
              medicalConfirmed={participants.filter((p) => p.has_medical_cert === true).length}
              medicalTotal={participants.length}
              judgesAssigned={dayControl.judgesAssigned}
              judgesNeeded={judgesNeededPerAttempt}
              awaitingScoresCount={dayControl.awaitingScoresCount}
              unassignedJudgesCount={dayControl.unassignedJudgesCount}
              protocolBlockers={protocolBlockers}
              roundReadyHint={
                protocolReadiness?.official_ready
                  ? "Официальный протокол готов к экспорту."
                  : "Перед публикацией проверьте результаты и вложения протокола."
              }
              onCallNext={
                canModerate && dayControl.dataConnected ? () => void onCallNextAthlete() : undefined
              }
              onCheckMedical={canModerate ? () => selectTab("participants") : undefined}
              onAssignJudge={canModerate ? () => selectTab("heats") : undefined}
            />

            <EventSectionNav
              activeTab={tab}
              tabs={tabs.filter((t) => allowedTabs.includes(t.id))}
              onSelect={(id) => selectTab(id as TabId)}
            />

            <JourneyGuidancePanel eventId={String(eventId)} />

            {liveHeat ? (
              <div className={styles.liveBar} role="status">
                <div>
                  <strong>Сейчас: {liveHeat.title}</strong>
                  <p className={styles.muted} style={{ margin: "0.25rem 0 0" }}>
                    Стартовая группа {liveHeat.code}
                    {liveHeat.status === "on_water" ? " — на воде" : " — готов к старту"}
                  </p>
                </div>
                {allowedTabs.includes("heats") ? (
                  <button type="button" className="btn btnPrimary btnSm" onClick={() => selectTab("heats")}>
                    К группам
                  </button>
                ) : null}
              </div>
            ) : null}

            {isGuest && !sessionExpired ? (
              <div className={styles.nextAction}>
                <strong>Хотите участвовать?</strong>
                <p className={styles.muted}>Войдите, чтобы подать заявку и увидеть свой слот.</p>
                <Link href={loginHref(`/events/${eventId}`)} className="btn btnPrimary btnSm">
                  Войти
                </Link>
              </div>
            ) : null}

            {!isGuest &&
            !canOrganize &&
            !myApp &&
            detail.status === "registration_open" &&
            allowedTabs.includes("apps") ? (
              <div className={styles.nextAction}>
                <strong>Следующий шаг: заявка</strong>
                <p className={styles.muted}>Выберите категорию и отправьте заявку организатору.</p>
                <button type="button" className="btn btnPrimary btnSm" onClick={() => selectTab("apps")}>
                  Подать заявку
                </button>
              </div>
            ) : null}

            {!isGuest && myApp ? (
              <div className={styles.nextAction}>
                <strong>Ваша заявка</strong>
                <p className={styles.muted} style={{ margin: "0.35rem 0 0" }}>
                  <StatusBadge status={myApp.status} kind="application" /> {myApp.full_name}
                </p>
              </div>
            ) : null}

            {tab === "overview" ? (
              <>
                <h2 className={styles.itemTitle}>Расписание</h2>
                {scheduleSection?.kind === "no_dates" ? (
                  <p className={styles.muted} role="status">
                    Даты не заданы. Укажите период события — расписание появится после загрузки данных.
                  </p>
                ) : scheduleSection?.kind === "not_loaded" ? (
                  <p className={styles.muted} role="status">
                    Расписание для этого события ещё не загружено.
                  </p>
                ) : scheduleSection?.kind === "show" ? (
                  <>
                    <p className={styles.itemDesc}>{scheduleSection.hint.summary}</p>
                    <ul className={styles.list}>
                      {scheduleSection.hint.notes.map((note) => (
                        <li key={note} className={styles.item}>
                          <span className={styles.muted}>{note}</span>
                        </li>
                      ))}
                    </ul>
                  </>
                ) : null}

                <h2 className={styles.itemTitle}>Судейский корпус</h2>
                <ul className={styles.list}>
                  {officials.length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>Судейский состав пока не загружен.</span>
                    </li>
                  ) : (
                    officials.map((o) => (
                      <li key={o.id} className={styles.item}>
                        <strong>
                          {o.sort_order}. {o.full_name}
                        </strong>
                        <div className={styles.muted}>
                          {[o.position, o.region, o.judge_category].filter(Boolean).join(" · ")}
                        </div>
                      </li>
                    ))
                  )}
                </ul>

                <h2 className={styles.itemTitle}>Категории</h2>
                <ul className={styles.list}>
                  {categories.map((c) => (
                    <li key={c.id} className={styles.item}>
                      <strong>{categoryDisplayLabel(c)}</strong>
                      <div className={styles.muted}>{disciplineDisplayLabel(c.discipline)}</div>
                    </li>
                  ))}
                </ul>
              </>
            ) : null}

            {tab === "feed" ? (
              <PublicationFeedPanel eventId={String(eventId)} isArchived={isArchived} />
            ) : null}

            {tab === "scoreboard" ? (
              <LiveScoreboardPanel
                eventId={String(eventId)}
                includeUnofficial={canOrganize || user?.role === "judge"}
              />
            ) : null}

            {tab === "apps" ? (
              <>
                <h2 className={styles.itemTitle}>Моя заявка</h2>
                {appMessage ? <p className={styles.muted}>{appMessage}</p> : null}
                {myApp ? (
                  <div className={styles.panel}>
                    <p>
                      Статус: <StatusBadge status={myApp.status} kind="application" /> · {myApp.full_name}
                    </p>
                    <p className={styles.muted}>
                      {[myApp.region, myApp.club].filter(Boolean).join(" · ") || "—"}
                    </p>
                  </div>
                ) : detail.status === "registration_open" ? (
                  <div className={styles.panel}>
                    <p className={styles.muted}>
                      Подать заявку на участие (ФИО берётся из профиля аккаунта).
                    </p>
                    <label className={styles.muted}>
                      Категория{" "}
                      <select
                        value={categoryId}
                        onChange={(e) => setCategoryId(e.target.value)}
                        style={{ marginLeft: "0.4rem" }}
                      >
                        <option value="">Выберите категорию</option>
                        {categories.map((c) => (
                          <option key={c.id} value={String(c.id)}>
                            {c.discipline ? `${c.discipline}: ` : ""}
                            {c.title}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div style={{ display: "grid", gap: "0.5rem", marginTop: "0.75rem" }}>
                      <input
                        placeholder="Регион"
                        value={region}
                        onChange={(e) => setRegion(e.target.value)}
                      />
                      <input
                        placeholder="Клуб"
                        value={club}
                        onChange={(e) => setClub(e.target.value)}
                      />
                      <button
                        type="button"
                        className="btn btnPrimary"
                        disabled={appBusy}
                        onClick={() => void onSubmitApplication()}
                      >
                        {appBusy ? "Отправка…" : "Отправить заявку"}
                      </button>
                    </div>
                  </div>
                ) : (
                  <p className={styles.muted}>Регистрация на событие сейчас закрыта.</p>
                )}

                {canModerate ? (
                  <>
                    <h2 className={styles.itemTitle}>
                      Заявки на участие ({pendingApps.length})
                    </h2>
                    <ul className={styles.list}>
                      {pendingApps.length === 0 ? (
                        <li className={styles.item}>
                          <span className={styles.muted}>Нет новых заявок.</span>
                        </li>
                      ) : (
                        pendingApps.map((a) => (
                          <li key={a.id} className={styles.item}>
                            <div className={styles.itemHead}>
                              <strong>{a.full_name}</strong>
                              <span>
                                <button
                                  type="button"
                                  className="btn btnPrimary btnSm"
                                  disabled={appBusy}
                                  onClick={() => void onDecideApp(a.id, "accepted")}
                                >
                                  Принять
                                </button>{" "}
                                <button
                                  type="button"
                                  className="btn btnDanger btnSm"
                                  disabled={appBusy}
                                  onClick={() => {
                                    if (window.confirm(`Отклонить заявку ${a.full_name}?`)) {
                                      void onDecideApp(a.id, "rejected");
                                    }
                                  }}
                                >
                                  Отклонить
                                </button>
                              </span>
                            </div>
                            <div className={styles.muted}>
                              {[a.region, a.club, a.status].filter(Boolean).join(" · ")}
                            </div>
                          </li>
                        ))
                      )}
                    </ul>
                  </>
                ) : null}
              </>
            ) : null}

            {tab === "slots" ? (
              <>
                <div className={styles.itemHead}>
                  <h2 className={styles.itemTitle}>Тренировочные слоты</h2>
                  <label className={styles.muted}>
                    <input
                      type="checkbox"
                      checked={onlyBooked}
                      onChange={(e) => setOnlyBooked(e.target.checked)}
                    />{" "}
                    только занятые
                  </label>
                </div>
                {slotsLoading ? <p className={styles.muted}>Обновляем слоты…</p> : null}
                <ul className={styles.list}>
                  {training.length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>
                        {onlyBooked
                          ? "Нет занятых слотов. Снимите фильтр, чтобы увидеть все."
                          : "Слоты ещё не загружены."}
                      </span>
                    </li>
                  ) : (
                    training.map((s) => (
                      <li key={s.id} className={styles.item}>
                        <strong>
                          {s.slot_date} {s.slot_time || ""} — {s.athlete_name || s.status}
                        </strong>
                        <div className={styles.muted}>
                          {[s.discipline, s.venue, s.notes].filter(Boolean).join(" · ")}
                        </div>
                      </li>
                    ))
                  )}
                </ul>
              </>
            ) : null}

            {tab === "checklist" ? (
              <>
                <PreparationActionList
                  items={checklist}
                  doneCount={checklistDone}
                  canModerate={canModerate}
                  onToggle={(item) => void onToggleChecklist(item)}
                  onOpenTab={(id) => selectTab(id as TabId)}
                />
                <div className={styles.checklistDaylight}>
                  <OrganizerChecklistPanel
                    eventId={eventId}
                    token={getStoredToken()}
                    canModerate={canModerate}
                  />
                </div>
              </>
            ) : null}

            {tab === "docs" ? (
              <>
                <h2 className={styles.itemTitle}>Документы</h2>
                {canModerate ? (
                  <div className={styles.panel}>
                    <p className={styles.muted}>Загрузка PDF / XLSX / XLS (до 25 МБ).</p>
                    <label className={styles.muted}>
                      Название{" "}
                      <input
                        value={uploadTitle}
                        onChange={(e) => setUploadTitle(e.target.value)}
                        placeholder="Бюллетень №1"
                        className={styles.fieldControl} style={{marginLeft: "0.5rem"}}
                      />
                    </label>{" "}
                    <label className={styles.muted}>
                      Тип{" "}
                      <select
                        value={uploadKind}
                        onChange={(e) => setUploadKind(e.target.value)}
                        className={styles.fieldControl} style={{marginLeft: "0.35rem"}}
                      >
                        <option value="bulletin">Бюллетень</option>
                        <option value="protocol">Протокол</option>
                        <option value="schedule">Расписание</option>
                        <option value="rules">Правила</option>
                        <option value="start_list">Стартовый список</option>
                        <option value="other">Другое</option>
                      </select>
                    </label>{" "}
                    <input
                      type="file"
                      accept=".pdf,.xlsx,.xls,application/pdf"
                      disabled={uploadBusy}
                      onChange={(e) => {
                        const f = e.target.files?.[0] ?? null;
                        void onUploadDoc(f);
                        e.target.value = "";
                      }}
                    />
                  </div>
                ) : null}
                <ul className={styles.list}>
                  {documents.length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>Документов пока нет.</span>
                    </li>
                  ) : (
                    documents.map((d) => (
                      <li key={d.id} className={styles.item}>
                        <div className={styles.itemHead}>
                          <strong>{d.title}</strong>
                          <span>
                            <button
                              type="button"
                              className="btn btnPrimary btnSm"
                              onClick={() => void downloadDoc(d)}
                            >
                              Скачать
                            </button>
                            {canModerate ? (
                              <button
                                type="button"
                                className="btn btnDanger btnSm"
                                style={{ marginLeft: "0.5rem" }}
                                onClick={() => void onDeleteDoc(d)}
                              >
                                Удалить
                              </button>
                            ) : null}
                          </span>
                        </div>
                        <div className={styles.muted}>
                          {labelOf(DOCUMENT_KIND_LABELS, d.kind)} · {d.file_name}
                        </div>
                      </li>
                    ))
                  )}
                </ul>
              </>
            ) : null}

            {tab === "protocol" ? (
              <>
                <h2 className={styles.itemTitle}>Фото / PDF протокола</h2>
                <p className={styles.muted}>
                  Листы судей WSWS (DRIVE) или бумажный протокол. Загрузка: JPG/PNG/WebP/PDF до 15 МБ.
                </p>
                {canOrganize ? (
                  <div className={styles.panel}>
                    <strong>Официальный протокол (export)</strong>
                    <p className={styles.muted}>
                      JSON-файл для федерации и печатная версия. Нужны опубликованные результаты
                      или опубликованные вложения протокола.
                      {protocolReadiness ? (
                        <>
                          {" "}
                          Статус:{" "}
                          <strong>{protocolReadiness.official_ready ? "готов" : "черновик"}</strong>
                          {" · "}
                          результатов: {protocolReadiness.published_results_count}
                          {" · "}
                          вложений: {protocolReadiness.published_protocol_captures_count}
                        </>
                      ) : null}
                    </p>
                    <button
                      type="button"
                      className="btn btnSecondary btnSm"
                      disabled={exportBusy}
                      onClick={() => void downloadOfficialProtocolJson()}
                    >
                      Файл для федерации
                    </button>{" "}
                    <button
                      type="button"
                      className="btn btnPrimary btnSm"
                      disabled={exportBusy}
                      onClick={() => void openOfficialProtocolHtml()}
                    >
                      Открыть для печати
                    </button>{" "}
                    <button
                      type="button"
                      className="btn btnSecondary btnSm"
                      disabled={exportBusy}
                      onClick={() => void downloadLiveProtocolDoc("pdf")}
                    >
                      PDF (текущий)
                    </button>{" "}
                    <button
                      type="button"
                      className="btn btnSecondary btnSm"
                      disabled={exportBusy}
                      onClick={() => void downloadLiveProtocolDoc("docx")}
                    >
                      DOCX (текущий)
                    </button>
                  </div>
                ) : null}
                {canOrganize ? (
                  <div className={styles.panel}>
                    <div className={styles.itemHead}>
                      <strong>Утверждённые ревизии</strong>
                      <span className={styles.muted}>{protocolRevisions.length}</span>
                    </div>
                    {canModerate ? (
                      <div className={styles.fieldRow}>
                        <label className={styles.muted}>
                          Примечание{" "}
                          <input
                            className={styles.fieldControl}
                            value={revisionNote}
                            maxLength={512}
                            onChange={(event) => setRevisionNote(event.target.value)}
                            placeholder="Например, итоги первого дня"
                          />
                        </label>
                        <button
                          type="button"
                          className="btn btnPrimary btnSm"
                          disabled={revisionBusy}
                          onClick={() => void onApproveProtocolRevision()}
                        >
                          {revisionBusy ? "Утверждаем…" : "Утвердить ревизию протокола"}
                        </button>
                      </div>
                    ) : null}
                    {protocolRevisions.length ? (
                      <ul className={styles.list}>
                        {protocolRevisions.map((revision) => (
                          <li key={revision.id} className={styles.item}>
                            <div className={styles.itemHead}>
                              <strong>Ревизия {revision.revision_no}</strong>
                              <span className={styles.fieldRow}>
                                <button
                                  type="button"
                                  className="btn btnSecondary btnSm"
                                  onClick={() => void downloadProtocolRevision(revision, "json")}
                                >
                                  JSON
                                </button>
                                <button
                                  type="button"
                                  className="btn btnSecondary btnSm"
                                  onClick={() => void downloadProtocolRevision(revision, "pdf")}
                                >
                                  PDF
                                </button>
                                <button
                                  type="button"
                                  className="btn btnSecondary btnSm"
                                  onClick={() => void downloadProtocolRevision(revision, "docx")}
                                >
                                  DOCX
                                </button>
                              </span>
                            </div>
                            <div className={styles.muted}>
                              {new Date(revision.created_at).toLocaleString("ru-RU")}
                              {" · SHA-256 "}
                              <code title={revision.content_sha256}>
                                {revision.content_sha256.slice(0, 8)}
                              </code>
                              {revision.note ? ` · ${revision.note}` : ""}
                            </div>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className={styles.muted}>Утверждённых ревизий пока нет.</p>
                    )}
                  </div>
                ) : null}
                {canUploadProtocol ? (
                  <div className={styles.panel}>
                    <div className={styles.fieldStack}>
                      <label className={styles.fieldBlock} htmlFor="protocol-title">
                        <span className={styles.fieldLabel}>Название</span>
                        <input
                          id="protocol-title"
                          value={protocolTitle}
                          onChange={(e) => setProtocolTitle(e.target.value)}
                          placeholder="Лист судьи 1 · Heat A"
                          className={styles.fieldControl}
                          disabled={protocolBusy}
                        />
                      </label>
                      <label className={styles.fieldBlock} htmlFor="protocol-kind">
                        <span className={styles.fieldLabel}>Тип</span>
                        <select
                          id="protocol-kind"
                          value={protocolKind}
                          onChange={(e) => setProtocolKind(e.target.value)}
                          className={styles.fieldControl}
                          disabled={protocolBusy}
                        >
                          <option value="judge_sheet">Лист судьи</option>
                          <option value="chief_protocol">Протокол главного судьи</option>
                          <option value="photo_result">Фото табло</option>
                          <option value="other">Другое</option>
                        </select>
                      </label>
                      <div className={styles.filePicker}>
                        <input
                          id="protocol-file"
                          className={styles.fileInputNative}
                          type="file"
                          accept="image/jpeg,image/png,image/webp,application/pdf,.jpg,.jpeg,.png,.webp,.pdf"
                          capture="environment"
                          disabled={protocolBusy}
                          onChange={(e) => {
                            const f = e.target.files?.[0] ?? null;
                            setProtocolFileName(f?.name ?? null);
                            void onUploadProtocol(f);
                            e.target.value = "";
                          }}
                        />
                        <label
                          htmlFor="protocol-file"
                          className={`btn btnSecondary btnSm ${styles.fileInputButton}`}
                          aria-disabled={protocolBusy || undefined}
                        >
                          {protocolBusy ? "Загрузка…" : "Выберите файл"}
                        </label>
                        <span className={styles.fileInputName} aria-live="polite">
                          {protocolFileName ?? "Файл не выбран"}
                        </span>
                      </div>
                    </div>
                  </div>
                ) : null}
                <ul className={styles.list}>
                  {protocols.length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>Протоколы ещё не загружены.</span>
                    </li>
                  ) : (
                    protocols.map((p) => (
                      <li key={p.id} className={styles.item}>
                        <div className={styles.itemHead}>
                          <strong>
                            {p.title}{" "}
                            <StatusBadge status={p.status} kind="protocol" />
                          </strong>
                          <span>
                            <button
                              type="button"
                              className="btn btnPrimary btnSm"
                              onClick={() => void downloadProtocol(p)}
                            >
                              Открыть
                            </button>
                            {canModerate && p.status === "draft" ? (
                              <button
                                type="button"
                                className="btn btnPrimary btnSm"
                                style={{ marginLeft: "0.5rem" }}
                                onClick={() => void onVerifyProtocol(p, "verified")}
                              >
                                Проверить
                              </button>
                            ) : null}
                            {canModerate && p.status === "verified" ? (
                              <button
                                type="button"
                                className="btn btnPrimary btnSm"
                                style={{ marginLeft: "0.5rem" }}
                                onClick={() => void onVerifyProtocol(p, "published")}
                              >
                                Опубликовать
                              </button>
                            ) : null}
                          </span>
                        </div>
                        <div className={styles.muted}>
                          {labelOf(PROTOCOL_KIND_LABELS, p.kind)} · {p.file_name}
                          {p.heat_id ? ` · заезд ${heats.find((h) => h.id === p.heat_id)?.code || p.heat_id}` : ""}
                          {p.notes ? ` · ${p.notes}` : ""}
                        </div>
                      </li>
                    ))
                  )}
                </ul>
              </>
            ) : null}

            {tab === "report" ? (
              <EventReportPanel
                eventId={String(eventId)}
                eventSlug={detail?.slug || `event-${eventId}`}
                canEdit={canOrganize || isBroadcastRole(user?.role)}
                canPublish={canModerate}
                isArchived={isArchived}
                onError={setError}
              />
            ) : null}

            {tab === "scoring" ? (
              <>
                <h2 className={styles.itemTitle}>Судейство в приложении</h2>
                {scoringEngine?.training_scale ? (
                  <p className={styles.error} role="status">
                    Учебная шкала. Не для официального протокола
                  </p>
                ) : null}
                <p className={styles.muted}>
                  {scoringEngine?.placement_overrides_score || scoringEngine?.engine === "MANUAL_PLACE"
                    ? "Для этой программы главное — место в протоколе; баллы вторичны."
                    : "Каждый судья вносит оценки по критериям; организатор сводит итог и публикует результат."}
                </p>
                {scoringEngine ? (
                  <details className={styles.panel} style={{ marginTop: "0.5rem" }}>
                    <summary className={styles.muted}>Подробнее (технические сведения)</summary>
                    <p className={styles.muted} style={{ marginTop: "0.5rem" }}>
                      Режим: {scoringEngine.engine}
                      {scoringEngine.ui_label_ru ? ` · ${scoringEngine.ui_label_ru}` : ""}
                      {scoringEngine.rules_pack ? ` · набор ${scoringEngine.rules_pack}` : ""}
                      {scoringEngine.pack_status ? ` · статус ${scoringEngine.pack_status}` : ""}
                      {scoringEngine.performance_model_id
                        ? ` · модель ${scoringEngine.performance_model_id}`
                        : ""}
                    </p>
                  </details>
                ) : (
                  <p className={styles.muted}>Параметры оценки появятся после подключения API события.</p>
                )}
                {canJudge ? (
                  <p>
                    <Link className="btn btnPrimary" href={`/events/${eventId}/judge`}>
                      Открыть рабочее место судьи
                    </Link>
                  </p>
                ) : null}
                {scoringEngine && scoringEngine.engine !== "MANUAL_PLACE" && canJudge ? (
                  <div className={styles.panel}>
                    <label className={styles.muted}>
                      Заезд{" "}
                      <select
                        value={selectedHeatId ?? ""}
                        onChange={(e) => void onSelectHeat(Number(e.target.value))}
                        className={styles.fieldControl} style={{marginLeft: "0.35rem"}}
                      >
                        {heats.map((heat) => (
                          <option key={heat.id} value={heat.id}>
                            {heat.code}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className={styles.muted} style={{ marginLeft: "0.75rem" }}>
                      Выступление{" "}
                      <select
                        value={scoreAttemptNo}
                        onChange={(e) => setScoreAttemptNo(Number(e.target.value))}
                        className={styles.fieldControl} style={{marginLeft: "0.35rem"}}
                      >
                        {scoringAttemptNumbers.map((n) => (
                          <option key={n} value={n}>
                            {scoringEngine?.ui_label_ru ? `${scoringEngine.ui_label_ru} ${n}` : n}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className={styles.muted}>
                      Участник{" "}
                      <select
                        value={scoreParticipantId}
                        onChange={(e) => setScoreParticipantId(e.target.value)}
                        className={styles.fieldControl} style={{marginLeft: "0.35rem"}}
                      >
                        <option value="">— выберите —</option>
                        {(startList.length > 0
                          ? startList.map((entry) => {
                              const athlete = participants.find((p) => p.id === entry.participant_id);
                              return (
                                <option key={entry.id} value={entry.participant_id}>
                                  {entry.start_order}. {athlete?.full_name || `Участник ${entry.participant_id}`}
                                </option>
                              );
                            })
                          : participants.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.full_name}
                              </option>
                            )))}
                      </select>
                    </label>
                    <div style={{ marginTop: "0.75rem", display: "grid", gap: "0.5rem" }}>
                      {scoringEngine.criteria.map((key) => (
                        <label key={key} className={styles.muted}>
                          {scoringEngine.criteria_labels_ru[key] || key}{" "}
                          <input
                            type="number"
                            min={scoringEngine.min_score ?? 0}
                            max={scoringEngine.max_score ?? 100}
                            step={scoringEngine.score_step ?? 0.1}
                            value={criteriaValues[key] ?? ""}
                            onChange={(e) =>
                              setCriteriaValues((prev) => ({ ...prev, [key]: e.target.value }))
                            }
                            className={styles.fieldControl} style={{width: "6rem", marginLeft: "0.35rem"}}
                          />
                        </label>
                      ))}
                    </div>
                    <div style={{ marginTop: "0.75rem" }}>
                      <button
                        type="button"
                        className="btn btnPrimary"
                        disabled={scoreBusy}
                        onClick={() => void onSubmitJudgeScore()}
                      >
                        Сохранить лист судьи
                      </button>
                      {canModerate ? (
                        <button
                          type="button"
                          className="btn btnSecondary"
                          style={{ marginLeft: "0.75rem" }}
                          disabled={scoreBusy}
                          onClick={() => void onAggregateScores()}
                        >
                          Посчитать итог
                        </button>
                      ) : null}
                      {scoreDrafts.length > 0 ? (
                        <button
                          type="button"
                          className="btn btnSecondary"
                          style={{ marginLeft: "0.75rem" }}
                          disabled={scoreBusy}
                          onClick={() => void flushScoreDrafts()}
                        >
                          Отправить очередь ({scoreDrafts.length})
                        </button>
                      ) : null}
                    </div>
                    {scoreDrafts.length > 0 ? (
                      <p className={styles.muted} style={{ marginTop: "0.5rem" }}>
                        Локальная очередь оценок: {scoreDrafts.filter((d) => d.status === "queued").length}{" "}
                        к отправке
                        {scoreDrafts.some((d) => d.status === "conflict")
                          ? `, ${scoreDrafts.filter((d) => d.status === "conflict").length} конфликт(ов) 409`
                          : ""}
                        . Официальный publish offline недоступен.
                      </p>
                    ) : null}
                  </div>
                ) : null}
                <ul className={styles.list}>
                  {judgeScores.length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>Оценок судей пока нет.</span>
                    </li>
                  ) : (
                    judgeScores.map((s) => {
                      const athlete = participants.find((x) => x.id === s.participant_id);
                      const mine = user && String(s.judge_user_id) === String(user.id);
                      return (
                      <li key={s.id} className={styles.item}>
                        <div className={styles.scoreHead}>
                          <strong className={styles.scoreHeadTitle}>
                            {athlete?.full_name || `Участник ${s.participant_id}`}
                            {" · "}
                            {mine ? "ваша оценка" : "оценка судьи"}
                          </strong>
                          <span className={styles.scoreHeadTotal}>итог {s.total}</span>
                        </div>
                        <div className={styles.muted}>
                          выступление {s.attempt_no}
                          {s.heat_id ? ` · заезд ${heats.find((h) => h.id === s.heat_id)?.code || s.heat_id}` : ""}
                        </div>
                      </li>
                      );
                    })
                  )}
                </ul>
              </>
            ) : null}

            {tab === "heats" ? (
              <>
                <h2 className={styles.itemTitle}>Заезды и стартовый список</h2>
                <p className={styles.muted}>
                  День старта: заезд — это не тренировочный слот. Статусы: регистрация → готов → на
                  воде → финиш / не стартовал / не финишировал.
                </p>
                <FormNextRoundPanel
                  eventId={eventId}
                  canModerate={canModerate}
                  participantCount={participants.length}
                  onDone={() => {
                    const token = getStoredToken();
                    if (!token) return;
                    void listHeats(token, eventId).then(setHeats).catch(() => undefined);
                  }}
                />
                {canModerate ? (
                  <div className={styles.panel}>
                    <input
                      value={heatCode}
                      onChange={(e) => setHeatCode(e.target.value)}
                      placeholder="Код (Q1)"
                      className={styles.fieldControl} style={{marginRight: "0.5rem"}}
                    />
                    <input
                      value={heatTitle}
                      onChange={(e) => setHeatTitle(e.target.value)}
                      placeholder="Название заезда"
                      className={styles.fieldControl} style={{marginRight: "0.5rem"}}
                    />
                    <button type="button" className="btn btnPrimary btnSm" onClick={() => void onCreateHeat()}>
                      Создать заезд
                    </button>
                  </div>
                ) : null}
                <ul className={styles.list}>
                  {heats.length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>Заезды ещё не созданы.</span>
                    </li>
                  ) : (
                    heats.map((h) => (
                      <li key={h.id} className={styles.item}>
                        <div className={styles.itemHead}>
                          <strong>
                            #{h.heat_number} {h.code} — {h.title}
                          </strong>
                          <button
                            type="button"
                            className="btn btnPrimary btnSm"
                            onClick={() => void onSelectHeat(h.id)}
                          >
                            {selectedHeatId === h.id ? "Открыт" : "Открыть"}
                          </button>
                        </div>
                        <div className={styles.muted}>
                          <StatusBadge status={h.status} kind="heat" />
                        </div>
                        {canModerate ? (
                          <div className={styles.actions}>
                            {["planned", "ready", "on_water", "completed"].map((st) => (
                              <button
                                key={st}
                                type="button"
                                className={`btn btnSm ${h.status === st ? "btnActive" : "btnSecondary"}`}
                                onClick={() => void onHeatStatus(h, st)}
                              >
                                {st === "planned"
                                  ? "План"
                                  : st === "ready"
                                    ? "Готов"
                                    : st === "on_water"
                                      ? "На воде"
                                      : "Финиш"}
                              </button>
                            ))}
                          </div>
                        ) : null}
                      </li>
                    ))
                  )}
                </ul>

                {selectedHeatId != null ? (
                  <>
                    <h2 className={styles.itemTitle}>Стартовый список</h2>
                    {canModerate ? (
                      <div className={styles.panel}>
                        <select
                          value={addParticipantId}
                          onChange={(e) => setAddParticipantId(e.target.value)}
                          className={styles.fieldControl} style={{marginRight: "0.5rem"}}
                        >
                          <option value="">Участник…</option>
                          {participants.map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.full_name}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          className="btn btnPrimary btnSm"
                          onClick={() => void onAddToStartList()}
                        >
                          В список
                        </button>
                        <button
                          type="button"
                          className="btn btnSecondary btnSm"
                          style={{ marginLeft: "0.5rem" }}
                          onClick={() => void onFillStartList()}
                        >
                          Добавить всех из состава
                        </button>
                      </div>
                    ) : null}
                    {canModerate ? (
                      <div className={styles.panel}>
                        <p className={styles.muted}>
                          Назначение судьи: Judge ID → событие → этот заезд. Без назначения судья не
                          видит ФИО и не пишет лист.
                        </p>
                        <input
                          value={judgeAssignEmail}
                          onChange={(e) => setJudgeAssignEmail(e.target.value)}
                          placeholder="email судьи"
                          className={styles.fieldControl}
                          style={{ marginRight: "0.5rem" }}
                        />
                        <button
                          type="button"
                          className="btn btnPrimary btnSm"
                          onClick={() => void onAssignJudge()}
                        >
                          Назначить судью на заезд
                        </button>
                        <ul className={styles.list}>
                          {judgeAssignments
                            .filter((row) => row.heat_id === selectedHeatId)
                            .map((row) => (
                              <li key={row.id} className={styles.item}>
                                Судья #{row.judge_user_id} назначен на заезд #{row.heat_id}
                              </li>
                            ))}
                        </ul>
                      </div>
                    ) : null}
                    <ul className={styles.list}>
                      {startList.length === 0 ? (
                        <li className={styles.item}>
                          <span className={styles.muted}>Список пуст.</span>
                        </li>
                      ) : (
                        startList.map((e) => {
                          const p = participants.find((x) => x.id === e.participant_id);
                          return (
                            <li key={e.id} className={styles.item}>
                              <div className={styles.itemHead}>
                                <strong>
                                  {e.start_order}. {p?.full_name || `#${e.participant_id}`}
                                  {p?.athlete_id ? ` · ${p.athlete_id}` : ""}
                                  {e.bib_number ? ` · №${e.bib_number}` : ""}
                                </strong>
                                <span className={styles.muted}>
                                  <StatusBadge status={e.status} kind="entry" />
                                </span>
                              </div>
                              {canModerate ? (
                                <div className={styles.actions}>
                                  {["checked_in", "ready", "on_water", "completed", "dns", "dnf"].map(
                                    (st) => (
                                      <button
                                        key={st}
                                        type="button"
                                        className={`btn btnSm ${e.status === st ? "btnActive" : st === "dns" || st === "dnf" ? "btnDanger" : "btnSecondary"}`}
                                        onClick={() => void onEntryStatus(e, st)}
                                      >
                                        {labelOf(ENTRY_STATUS_LABELS, st)}
                                      </button>
                                    ),
                                  )}
                                </div>
                              ) : null}
                            </li>
                          );
                        })
                      )}
                    </ul>
                  </>
                ) : null}
              </>
            ) : null}

            {tab === "results" ? (
              <>
                <h2 className={styles.itemTitle}>Результаты</h2>
                <p className={styles.muted}>
                  Путь: черновик → проверен → опубликован. Аннулирование видно только организатору.
                </p>
                {canModerate ? (
                  <div className={styles.panel}>
                    <select
                      value={resultParticipantId}
                      onChange={(e) => setResultParticipantId(e.target.value)}
                      className={styles.fieldControl} style={{marginRight: "0.5rem"}}
                    >
                      <option value="">Участник…</option>
                      {participants.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.full_name}
                        </option>
                      ))}
                    </select>
                    <input
                      value={resultScore}
                      onChange={(e) => setResultScore(e.target.value)}
                      placeholder="Балл"
                      className={styles.fieldControl} style={{width: "5rem", marginRight: "0.5rem"}}
                    />
                    <input
                      value={resultPlace}
                      onChange={(e) => setResultPlace(e.target.value)}
                      placeholder="Место"
                      className={styles.fieldControl} style={{width: "5rem", marginRight: "0.5rem"}}
                    />
                    <button
                      type="button"
                      className="btn btnPrimary btnSm"
                      onClick={() => void onSaveResultDraft()}
                    >
                      Сохранить черновик
                    </button>
                  </div>
                ) : null}
                <ul className={styles.list}>
                  {(canModerate ? results : publishedResults).length === 0 ? (
                    <li className={styles.item}>
                      <span className={styles.muted}>
                        {canModerate ? "Результатов пока нет." : "Опубликованных результатов пока нет."}
                      </span>
                    </li>
                  ) : (
                    (canModerate ? results : publishedResults)
                      .slice()
                      .sort((a, b) => (a.place ?? 999) - (b.place ?? 999))
                      .map((r) => {
                      const p = participants.find((x) => x.id === r.participant_id);
                      return (
                        <li key={r.id} className={styles.item}>
                          <div className={styles.itemHead}>
                            <strong>
                              {r.place ? `${r.place} место · ` : ""}
                              {p?.full_name || `Участник ${r.participant_id}`}
                              {r.score != null ? ` · ${r.score}` : ""}
                            </strong>
                            <StatusBadge status={r.status} kind="result" />
                          </div>
                          {canModerate ? (
                            <div className={styles.actions}>
                              {r.status === "draft" ? (
                                <button
                                  type="button"
                                  className="btn btnPrimary btnSm"
                                  onClick={() => void onResultStatus(r, "verified")}
                                >
                                  Проверить
                                </button>
                              ) : null}
                              {r.status === "verified" ? (
                                <button
                                  type="button"
                                  className="btn btnPrimary btnSm"
                                  onClick={() => void onResultStatus(r, "published")}
                                >
                                  Опубликовать
                                </button>
                              ) : null}
                              {r.status !== "void" ? (
                                <button
                                  type="button"
                                  className="btn btnDanger btnSm"
                                  onClick={() => {
                                    if (window.confirm("Аннулировать результат?")) {
                                      void onResultStatus(r, "void");
                                    }
                                  }}
                                >
                                  Аннулировать
                                </button>
                              ) : null}
                            </div>
                          ) : null}
                        </li>
                      );
                    })
                  )}
                </ul>
              </>
            ) : null}

            {tab === "participants" ? (
              <>
                <h2 className={styles.itemTitle}>Участники ({filtered.length})</h2>
                <p className={styles.muted}>{medicalStats}</p>
                <label className={styles.muted}>
                  Поиск{" "}
                  <input
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    placeholder="ФИО или регион"
                    className={styles.fieldControl} style={{marginLeft: "0.5rem"}}
                  />
                </label>
                {canOrganize ? (
                  <EligibilityStaffPanel
                    eventId={eventId}
                    participants={participants}
                    disabled={isArchived}
                  />
                ) : null}
                <ul className={styles.list}>
                  {filtered.map((p) => {
                    const cat = p.category_id ? catById.get(p.category_id) : null;
                    const medical = medicalStatus(p.has_medical_cert);
                    return (
                      <li key={p.id} className={styles.item}>
                        <div className={styles.itemHead}>
                          <strong>{p.full_name}</strong>
                          <span
                            className={
                              medical === "present"
                                ? styles.medOk
                                : medical === "absent"
                                  ? styles.medMiss
                                  : styles.muted
                            }
                          >
                            {medical === "present"
                              ? "Справка есть"
                              : medical === "absent"
                                ? "Справки нет"
                                : "Сведения недоступны"}
                          </span>
                        </div>
                        {p.name_latin ? (
                          <div className={styles.muted}>{p.name_latin}</div>
                        ) : null}
                        <div className={styles.muted}>
                          {[
                            p.athlete_id,
                            cat?.discipline,
                            cat?.title,
                            p.region,
                            p.gender,
                            p.birth_year,
                            p.user_id != null ? `user ${p.user_id}` : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </>
            ) : null}
          </>
        ) : !error ? (
          <p className={styles.muted}>Загрузка события…</p>
        ) : null}
      </main>
    </>
  );
}
