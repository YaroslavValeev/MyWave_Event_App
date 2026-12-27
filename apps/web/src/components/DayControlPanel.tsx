"use client";

import Link from "next/link";
import styles from "./DayControlPanel.module.css";

type Props = {
  eventId: string;
  canJudge: boolean;
  canModerate: boolean;
  isTrainingEvent?: boolean;
  nowOnWater?: string | null;
  nextAthlete?: string | null;
  notEligibleCount?: number;
  medicalConfirmed?: number;
  medicalTotal?: number;
  judgesAssigned?: number;
  judgesNeeded?: number;
  roundReadyHint?: string | null;
};

/**
 * Пульт проведения организатора (CHAMP-03, этап 2 — каркас).
 * Полноценная привязка к live start-list — следующий инкремент.
 */
export function DayControlPanel({
  eventId,
  canJudge,
  canModerate,
  isTrainingEvent = true,
  nowOnWater,
  nextAthlete,
  notEligibleCount = 0,
  medicalConfirmed = 0,
  medicalTotal = 0,
  judgesAssigned = 0,
  judgesNeeded = 3,
  roundReadyHint,
}: Props) {
  if (!canModerate && !canJudge) return null;
  const medicalLeft = Math.max(0, medicalTotal - medicalConfirmed);

  return (
    <section className={styles.wrap} aria-labelledby="day-control-title">
      <div className={styles.head}>
        <h2 id="day-control-title">Пульт проведения</h2>
        {isTrainingEvent ? (
          <p className={styles.trainingBanner} role="status">
            Учебный старт. Не официальный протокол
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
          <p>{nextAthlete || "Очередь пуста"}</p>
          {nextAthlete ? (
            <p className={styles.hint}>
              Следующий спортсмен {nextAthlete}. Пригласите его в зону старта.
            </p>
          ) : null}
          <button type="button" className={styles.btn} disabled={!nextAthlete}>
            Вызвать
          </button>
        </article>
        <article className={styles.card}>
          <h3>Не допущены</h3>
          <p>{notEligibleCount} спортсмен(ов)</p>
          {medicalTotal > 0 ? (
            <p className={styles.hint}>
              Проверить медицинский допуск — {medicalConfirmed} из {medicalTotal} подтверждены.
              Осталось {medicalLeft} спортсмена.
            </p>
          ) : (
            <p className={styles.hint}>Судья видит только факт допуска, без медицинских документов.</p>
          )}
          <button type="button" className={styles.btn} disabled={medicalLeft === 0 && medicalTotal > 0}>
            Проверить допуск
          </button>
        </article>
        <article className={styles.card}>
          <h3>Ожидают оценок</h3>
          <p className={styles.hint}>
            Квалификация, группа 1: назначено {judgesAssigned} из {judgesNeeded} судей.
          </p>
          {canModerate ? (
            <button type="button" className={styles.btn}>
              Назначить судью
            </button>
          ) : null}
        </article>
        <article className={styles.card}>
          <h3>Готовность следующего круга</h3>
          <p>{roundReadyHint || "Решение о последнем шансе принимает главный судья."}</p>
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
