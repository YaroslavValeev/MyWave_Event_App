"use client";

import Link from "next/link";
import styles from "./DayControlPanel.module.css";

export type ProtocolBlocker = {
  code: string;
  label: string;
  owner?: string;
};

type Props = {
  eventId: string;
  canJudge: boolean;
  canModerate: boolean;
  isTrainingEvent?: boolean;
  dataConnected?: boolean;
  nowOnWater?: string | null;
  nextAthlete?: string | null;
  notEligibleCount?: number;
  medicalConfirmed?: number;
  medicalTotal?: number;
  judgesAssigned?: number;
  judgesNeeded?: number;
  awaitingScoresCount?: number;
  unassignedJudgesCount?: number;
  roundReadyHint?: string | null;
  protocolBlockers?: ProtocolBlocker[];
  onCallNext?: () => void;
  onCheckMedical?: () => void;
  onAssignJudge?: () => void;
};

/** Пульт проведения организатора (CHAMP-03.1). */
export function DayControlPanel({
  eventId,
  canJudge,
  canModerate,
  isTrainingEvent = false,
  dataConnected = false,
  nowOnWater,
  nextAthlete,
  notEligibleCount = 0,
  medicalConfirmed = 0,
  medicalTotal = 0,
  judgesAssigned = 0,
  judgesNeeded = 3,
  awaitingScoresCount,
  unassignedJudgesCount,
  roundReadyHint,
  protocolBlockers,
  onCallNext,
  onCheckMedical,
  onAssignJudge,
}: Props) {
  if (!canModerate && !canJudge) return null;
  const medicalLeft = Math.max(0, medicalTotal - medicalConfirmed);
  const linked = dataConnected || Boolean(onCallNext || onCheckMedical || onAssignJudge);
  const nextLabel =
    nextAthlete ?? (linked ? "Очередь пуста" : "Данные не подключены");
  const disabledHint = linked ? undefined : "Данные не подключены";

  return (
    <section className={styles.wrap} aria-labelledby="day-control-title">
      <div className={styles.head}>
        <h2 id="day-control-title">Пульт проведения</h2>
        {isTrainingEvent ? (
          <p className={styles.trainingBanner} role="status">
            Учебная шкала. Не для официального протокола
          </p>
        ) : null}
      </div>

      <div className={styles.grid}>
        <article className={styles.card}>
          <h3>Сейчас на воде</h3>
          <p>{nowOnWater || "Нет активного спортсмена в статусе «На воде»"}</p>
        </article>
        <article className={styles.card}>
          <h3>Следующий</h3>
          <p>{nextLabel}</p>
          {nextAthlete ? (
            <p className={styles.hint}>
              Следующий спортсмен {nextAthlete}. Пригласите его в зону старта.
            </p>
          ) : null}
          {onCallNext ? (
            <button
              type="button"
              className={styles.btn}
              disabled={!nextAthlete || !linked}
              onClick={onCallNext}
            >
              {linked ? "Вызвать" : disabledHint}
            </button>
          ) : linked ? (
            <button
              type="button"
              className={styles.btn}
              disabled
              title="Следующий спортсмен будет доступен, когда очередь заезда подключена к API"
            >
              Вызвать недоступно
            </button>
          ) : (
            <p className={styles.hint}>{disabledHint ?? "Данные не подключены"}</p>
          )}
        </article>
        <article className={`${styles.card} ${styles.secondaryCards}`}>
          <h3>Не допущены</h3>
          <p>{notEligibleCount} спортсмен(ов)</p>
          {medicalTotal > 0 ? (
            <p className={styles.hint}>
              Проверить допуск — {medicalConfirmed} из {medicalTotal} подтверждены.
              Осталось {medicalLeft} спортсмена.
            </p>
          ) : (
            <p className={styles.hint}>Судья видит только факт допуска, без медицинских документов.</p>
          )}
          {onCheckMedical ? (
            <button
              type="button"
              className={styles.btn}
              disabled={!linked || (medicalLeft === 0 && medicalTotal > 0)}
              onClick={onCheckMedical}
            >
              {linked ? "Проверить допуск" : disabledHint}
            </button>
          ) : linked ? (
            <button
              type="button"
              className={styles.btn}
              disabled={medicalLeft === 0 && medicalTotal > 0}
            >
              Проверить допуск
            </button>
          ) : null}
        </article>
        <article className={`${styles.card} ${styles.secondaryCards}`}>
          <h3>Ожидают оценок</h3>
          <p>
            {awaitingScoresCount != null
              ? `${awaitingScoresCount} спортсмен(ов)`
              : linked
                ? "—"
                : "Данные не подключены"}
          </p>
          {linked && judgesNeeded > 0 ? (
            <p className={styles.hint}>Норма: {judgesNeeded} судей на попытку.</p>
          ) : null}
        </article>
        <article className={`${styles.card} ${styles.secondaryCards}`}>
          <h3>Не назначены судьи</h3>
          <p>
            {unassignedJudgesCount != null
              ? unassignedJudgesCount > 0
                ? `Не хватает ${unassignedJudgesCount} из ${judgesNeeded}`
                : judgesAssigned >= judgesNeeded
                  ? "Состав судей на группу полный"
                  : `Назначено ${judgesAssigned} из ${judgesNeeded}`
              : linked
                ? `Назначено ${judgesAssigned} из ${judgesNeeded}`
                : "Данные не подключены"}
          </p>
          {canModerate && onAssignJudge ? (
            <button type="button" className={styles.btn} disabled={!linked} onClick={onAssignJudge}>
              {linked ? "Назначить судью" : disabledHint}
            </button>
          ) : canModerate && linked ? (
            <button type="button" className={styles.btn} disabled>
              Назначить судью
            </button>
          ) : null}
        </article>
        <article className={`${styles.card} ${styles.secondaryCards}`}>
          <h3>Готовность протокола</h3>
          {protocolBlockers && protocolBlockers.length > 0 ? (
            <ul className={styles.blockerList}>
              {protocolBlockers.map((b) => (
                <li key={b.code}>
                  {b.label}
                  {b.owner ? ` (${b.owner})` : ""}
                </li>
              ))}
            </ul>
          ) : (
            <p>{roundReadyHint || "Блокеров не зафиксировано."}</p>
          )}
        </article>
      </div>

      {canJudge ? (
        <p className={styles.judgeLink}>
          <Link href={`/events/${eventId}/judge`}>Открыть рабочее место судьи</Link>
        </p>
      ) : null}
    </section>
  );
}
