"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { EventCard } from "@/components/EventCard";
import { ApiError, EventOut, getStoredToken, getStoredUser, listEvents } from "@/lib/api";
import { isStaffRole } from "@/lib/roles";
import styles from "./events.module.css";

type LoadState =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "empty" }
  | { kind: "ok"; events: EventOut[] };

export default function EventsPage() {
  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [canCreate, setCanCreate] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const user = getStoredUser();
    setCanCreate(Boolean(user && isStaffRole(user.role)));

    async function load() {
      try {
        const events = await listEvents(getStoredToken()).catch(() => listEvents());
        if (cancelled) return;
        const list = Array.isArray(events) ? events : [];
        if (list.length === 0) {
          setState({ kind: "empty" });
        } else {
          setState({ kind: "ok", events: list });
        }
      } catch (err) {
        if (cancelled) return;
        const message =
          err instanceof ApiError ? err.message : "Не удалось загрузить события.";
        setState({ kind: "error", message });
      }
    }

    void load();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <>
      <AppHeader subtitle="Соревнования" />
      <main id="main" className={styles.main}>
        <section className={styles.posterHero} aria-labelledby="events-title">
          <p className={styles.posterKicker}>Афиша стартов</p>
          <div className={styles.itemHead}>
            <h1 id="events-title" className={styles.posterTitle}>
              События
            </h1>
            {canCreate ? (
              <Link href="/events/new" className="btn btnPrimary btnSm">
                Создать соревнование
              </Link>
            ) : null}
          </div>
          <p className={styles.posterLead}>
            Здесь только реальные события из системы. Гость видит опубликованные старты, черновики остаются у команды.
          </p>
        </section>

        {state.kind === "loading" ? (
          <div className={styles.posterEmpty} aria-live="polite">
            Загружаем афишу…
          </div>
        ) : null}

        {state.kind === "error" ? (
          <div className={styles.panel} role="alert">
            <p className={styles.error}>{state.message}</p>
            <p className={styles.muted}>Если страница пустая — проверьте, что API запущен.</p>
          </div>
        ) : null}

        {state.kind === "empty" ? (
          <div className={styles.posterEmpty} role="status">
            <strong>Пока нет открытых событий</strong>
            <p>
              {canCreate ? (
                <>
                  Черновик можно создать сейчас. Гости увидят старт только после публикации.{" "}
                  <Link href="/events/new">Создать черновик</Link>
                </>
              ) : (
                "Организатор опубликует старт здесь."
              )}
            </p>
          </div>
        ) : null}

        {state.kind === "ok" ? (
          <ul className={styles.posterList}>
            {state.events.map((event) => (
              <EventCard key={event.id} event={event} />
            ))}
          </ul>
        ) : null}
      </main>
    </>
  );
}
