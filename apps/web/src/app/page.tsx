"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { EventCard } from "@/components/EventCard";
import { getLastEventId, postLoginPath } from "@/lib/format";
import { getStoredUser, listEvents, type EventOut } from "@/lib/api";
import styles from "./home.module.css";

export default function HomePage() {
  const [signedIn, setSignedIn] = useState(false);
  const [events, setEvents] = useState<EventOut[]>([]);
  const [eventsState, setEventsState] = useState<"loading" | "ok" | "error">("loading");
  const [continueHref, setContinueHref] = useState("/events");

  useEffect(() => {
    setSignedIn(Boolean(getStoredUser()));
    setContinueHref(getLastEventId() ? postLoginPath() : "/events");
    void listEvents()
      .then((items) => {
        setEvents(items.slice(0, 3));
        setEventsState("ok");
      })
      .catch(() => {
        setEvents([]);
        setEventsState("error");
      });
  }, []);

  return (
    <>
      <AppHeader />
      <main id="main" className={styles.page}>
        <section className={styles.hero} aria-labelledby="hero-title">
          <div className={styles.heroInner}>
            <p className={styles.kicker}>Водный спорт · соревнования</p>
            <h1 id="hero-title" className={styles.headline}>
              Заявка, старт и протокол — в одном месте
            </h1>
            <p className={styles.lead}>
              Цифровая сцена соревнования для участников, судей и организаторов. Без привязки к
              сайту MyWave.
            </p>
            <div className={styles.ctaGroup}>
              {signedIn ? (
                <Link href={continueHref} className={styles.ctaPrimary}>
                  Продолжить
                </Link>
              ) : (
                <>
                  <Link href="/login" className={styles.ctaPrimary}>
                    Войти
                  </Link>
                  <Link href="/register" className={styles.ctaSecondary}>
                    Создать аккаунт
                  </Link>
                </>
              )}
              <Link href="/events" className={styles.ctaSecondary}>
                Смотреть события
              </Link>
            </div>
          </div>
          <svg className={styles.waves} viewBox="0 0 1440 120" preserveAspectRatio="none" aria-hidden="true">
            <path
              d="M0 64c120 32 240 32 360 0s240-32 360 0 240 32 360 0 240-32 360 0v56H0z"
              fill="#eef7f6"
            />
            <path
              d="M0 84c140 24 280 24 420 0s280-24 420 0 280 24 420 0 180-16 180-16v52H0z"
              fill="#f7fffe"
              opacity="0.72"
            />
          </svg>
        </section>

        <section className={styles.section} aria-labelledby="featured-title">
          <div className={styles.sectionHead}>
            <div>
              <h2 id="featured-title" className={styles.sectionTitle}>
                Открытые старты
              </h2>
              <p className={styles.sectionLead}>На витрине только события, которые уже опубликованы.</p>
            </div>
            <Link href="/events" className="btn btnSecondary btnSm">
              Все события
            </Link>
          </div>
          {eventsState === "loading" ? (
            <p className={styles.emptyNote} aria-live="polite">
              Загружаем открытые старты…
            </p>
          ) : null}
          {eventsState === "error" ? (
            <p className={styles.emptyNote} role="alert">
              Не удалось загрузить старты. Проверьте, что API запущен, или откройте раздел «События».
            </p>
          ) : null}
          {eventsState === "ok" && events.length > 0 ? (
            <ul className={styles.featuredList}>
              {events.map((event) => (
                <EventCard key={event.id} event={event} cta={signedIn ? "Открыть" : "Смотреть"} />
              ))}
            </ul>
          ) : null}
          {eventsState === "ok" && events.length === 0 ? (
            <p className={styles.emptyNote}>
              Сейчас нет опубликованных стартов. Когда организатор откроет событие, оно появится здесь.
            </p>
          ) : null}
        </section>

        <section className={styles.section} aria-labelledby="roles-title">
          <div className={styles.sectionHead}>
            <div>
              <h2 id="roles-title" className={styles.sectionTitle}>
                Для кого эта сцена
              </h2>
              <p className={styles.sectionLead}>Один контур соревнования, разные роли на воде и на берегу.</p>
            </div>
          </div>
          <ul className={styles.roleGrid}>
            <li className={styles.roleCard}>
              <h3>Участник</h3>
              <p>Заявка, согласия, слоты и свои результаты — без таблиц в чатах.</p>
            </li>
            <li className={styles.roleCard}>
              <h3>Судья</h3>
              <p>Заезды, оценки и табло в день старта, с крупными действиями на телефоне.</p>
            </li>
            <li className={styles.roleCard}>
              <h3>Организатор</h3>
              <p>Подготовка, состав, протокол и отчётный пакет в одном кабинете события.</p>
            </li>
          </ul>
        </section>
      </main>
    </>
  );
}
