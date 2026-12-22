import Link from "next/link";
import { StatusBadge } from "@/components/StatusBadge";
import { formatEventPeriod } from "@/lib/format";
import type { EventOut } from "@/lib/api";
import styles from "./EventCard.module.css";

type EventCardProps = {
  event: EventOut;
  cta?: string;
};

export function EventCard({ event, cta = "Открыть" }: EventCardProps) {
  return (
    <li className={styles.card}>
      <div className={styles.top}>
        <p className={styles.kicker}>{event.city || "Площадка уточняется"}</p>
        <StatusBadge status={event.status} />
      </div>
      <h2 className={styles.title}>
        <Link href={`/events/${event.id}`}>{event.title}</Link>
      </h2>
      {event.description ? <p className={styles.desc}>{event.description}</p> : null}
      <dl className={styles.meta}>
        <div>
          <dt>Город</dt>
          <dd>{event.city || "—"}</dd>
        </div>
        <div>
          <dt>Даты</dt>
          <dd>{formatEventPeriod(event.starts_at, event.ends_at)}</dd>
        </div>
        <div>
          <dt>Дисциплины</dt>
          <dd>{event.disciplines || "—"}</dd>
        </div>
      </dl>
      <Link href={`/events/${event.id}`} className={`btn btnPrimary btnSm ${styles.cta}`}>
        {cta}
      </Link>
    </li>
  );
}
