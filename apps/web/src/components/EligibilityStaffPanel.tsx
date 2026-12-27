"use client";

import { FormEvent, useState } from "react";
import {
  ApiError,
  PURPOSE_GUARDIAN_SPORT,
  ParticipantOut,
  activateGuardianLink,
  createGuardianLink,
  evaluateParticipantEligibility,
  getStoredToken,
  type EligibilityDecisionOut,
  type GuardianLinkOut,
} from "@/lib/api";
import { CONSENT_PURPOSE_LABELS, labelOf } from "@/lib/labels";
import styles from "../app/events/events.module.css";

const GUARDIAN_SPORT_LABEL = labelOf(
  CONSENT_PURPOSE_LABELS,
  PURPOSE_GUARDIAN_SPORT,
);

type EligibilityStaffPanelProps = {
  eventId: string;
  participants: ParticipantOut[];
  disabled?: boolean;
};

export function EligibilityStaffPanel({
  eventId,
  participants,
  disabled = false,
}: EligibilityStaffPanelProps) {
  const [participantId, setParticipantId] = useState<string>("");
  const [minorUserId, setMinorUserId] = useState("");
  const [guardianUserId, setGuardianUserId] = useState("");
  const [relation, setRelation] = useState("parent");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [decision, setDecision] = useState<EligibilityDecisionOut | null>(null);
  const [link, setLink] = useState<GuardianLinkOut | null>(null);

  const withUserId = participants.filter((p) => p.user_id != null);

  async function onCheckEligibility() {
    const token = getStoredToken();
    if (!token || !participantId) {
      setError("Выберите участника.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const result = await evaluateParticipantEligibility(token, eventId, Number(participantId));
      setDecision(result);
      setMessage(result.allowed ? "Допуск разрешён." : "Допуск запрещён — см. основание.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось проверить допуск.");
    } finally {
      setBusy(false);
    }
  }

  async function onCreateLink(event: FormEvent) {
    event.preventDefault();
    const token = getStoredToken();
    const minor = Number(minorUserId);
    const guardian = Number(guardianUserId);
    if (!token || !Number.isFinite(minor) || !Number.isFinite(guardian)) {
      setError("Укажите числовые user_id несовершеннолетнего и представителя.");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const created = await createGuardianLink(token, eventId, {
        minor_user_id: minor,
        guardian_user_id: guardian,
        relation: relation.trim() || "parent",
      });
      setLink(created);
      setMessage(`Связь создана (id=${created.id}, статус=${created.status}).`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось создать guardian link.");
    } finally {
      setBusy(false);
    }
  }

  async function onActivateLink() {
    const token = getStoredToken();
    if (!token || !link) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await activateGuardianLink(token, eventId, link.id);
      setLink(updated);
      setMessage(
        `Связь активирована (статус=${updated.status}). Представитель должен иметь ${GUARDIAN_SPORT_LABEL}.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось активировать связь.");
    } finally {
      setBusy(false);
    }
  }

  function onSelectParticipant(id: string) {
    setParticipantId(id);
    const row = participants.find((p) => String(p.id) === id);
    if (row?.user_id != null) {
      setMinorUserId(String(row.user_id));
    }
  }

  return (
    <section className={styles.item} aria-labelledby="eligibility-staff-title">
      <h3 id="eligibility-staff-title" className={styles.itemTitle}>
        Допуск и представитель (staff)
      </h3>
      <p className={styles.muted}>
        Медиа-согласия не блокируют спорт. Для несовершеннолетних нужны активная связь
        представителя и {GUARDIAN_SPORT_LABEL} в профиле представителя (не в публичном
        каталоге).
      </p>

      <div className={styles.fieldRow}>
        <label className={styles.muted}>
          Участник{" "}
          <select
            className={styles.fieldControl}
            value={participantId}
            disabled={disabled || busy}
            onChange={(e) => onSelectParticipant(e.target.value)}
          >
            <option value="">— выбрать —</option>
            {participants.map((p) => (
              <option key={p.id} value={p.id}>
                #{p.id} {p.full_name}
                {p.birth_year ? ` (${p.birth_year})` : ""}
                {p.user_id != null ? ` · user ${p.user_id}` : " · без user_id"}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="btn btnPrimary btnSm"
          disabled={disabled || busy || !participantId}
          onClick={() => void onCheckEligibility()}
        >
          Проверить допуск
        </button>
      </div>

      {decision ? (
        <p className={decision.allowed ? styles.medOk : styles.medMiss} role="status">
          {decision.allowed ? "allowed" : "denied"}
          {decision.legal_basis_code ? ` · ${decision.legal_basis_code}` : ""} — {decision.reason}
        </p>
      ) : null}

      <form className={styles.fieldRow} onSubmit={onCreateLink}>
        <label className={styles.muted}>
          Minor user_id{" "}
          <input
            className={styles.fieldControl}
            value={minorUserId}
            onChange={(e) => setMinorUserId(e.target.value)}
            disabled={disabled || busy}
            inputMode="numeric"
            placeholder={withUserId.length ? String(withUserId[0].user_id) : "123"}
          />
        </label>
        <label className={styles.muted}>
          Guardian user_id{" "}
          <input
            className={styles.fieldControl}
            value={guardianUserId}
            onChange={(e) => setGuardianUserId(e.target.value)}
            disabled={disabled || busy}
            inputMode="numeric"
          />
        </label>
        <label className={styles.muted}>
          Связь{" "}
          <input
            className={styles.fieldControl}
            value={relation}
            onChange={(e) => setRelation(e.target.value)}
            disabled={disabled || busy}
          />
        </label>
        <button type="submit" className="btn btnPrimary btnSm" disabled={disabled || busy}>
          Создать связь
        </button>
        {link ? (
          <button
            type="button"
            className="btn btnPrimary btnSm"
            disabled={disabled || busy || link.status === "active"}
            onClick={() => void onActivateLink()}
          >
            Активировать #{link.id}
          </button>
        ) : null}
      </form>

      {error ? (
        <p className={styles.error} role="alert">
          {error}
        </p>
      ) : null}
      {message ? (
        <p className={styles.muted} role="status">
          {message}
        </p>
      ) : null}
    </section>
  );
}
