"use client";

import { fmtDateWeekday } from "@/lib/p1-05/dates";
import styles from "./p105.module.css";

type OfficialView = {
  banner_ru: string;
  title: string;
  organizer_label_ru: string;
  event_type_ru: string;
  competition_format_ru: string;
  level_ru: string;
  official_status_ru: string;
  region_ru: string;
  conduct_method_ru: string;
  towing_method_ru: string;
  dates_ru: string;
  venue_name_ru: string;
  venue_detail_ru: string;
  venue_safety_label_ru?: string;
  program: { discipline_ru: string; categories: string[]; rules_ru: string; requirements_ru?: string }[];
  eligibility: string[];
  safety: string[];
  responsible_person: string;
  judging_ru: string;
  athlete_fee_ru: string;
  version_label_ru: string;
  jump_links?: { step: number; label_ru: string }[];
};

type AthleteView = {
  banner_ru: string;
  title: string;
  dates_ru: string;
  venue_name_ru: string;
  athlete_fee_ru: string;
  program: { discipline_ru: string; categories: string[] }[];
  eligibility: string[];
  safety: string[];
  how_to_get: string;
  example_program?: { label_ru: string; items: { day: string; time: string; title_ru: string; highlight?: boolean }[] };
  version_label_ru: string;
};

type SpectatorView = {
  banner_ru: string;
  title: string;
  dates_ru: string;
  venue_name_ru: string;
  venue_city_ru: string;
  spectator_entry_ru: string;
  highlights: { time: string; title_ru: string }[];
  example_program?: AthleteView["example_program"];
  how_to_get: string;
  reserved_blocks: { title_ru: string; body_ru: string }[];
  version_label_ru: string;
  registration_available?: boolean;
  livestream_available?: boolean;
};

type Props = {
  kind: "official" | "athlete" | "spectator";
  previews: {
    official: Record<string, unknown>;
    athlete: Record<string, unknown>;
    spectator: Record<string, unknown>;
  };
  onJumpEdit?: (step: number) => void;
};

function Miss({ value }: { value?: string }) {
  if (value?.trim()) return <>{value}</>;
  return <span className={styles.missing}>не заполнено</span>;
}

export function P105ApiPreviews({ kind, previews, onJumpEdit }: Props) {
  if (kind === "official") {
    const v = previews.official as unknown as OfficialView;
    return (
      <article className={styles.pv}>
        <div className={styles.pvBanner}>{v.banner_ru}</div>
        <div className={`${styles.pvBody} ${styles.doc}`}>
          <p style={{ textAlign: "center" }}>ПРОЕКТ · ЧЕРНОВИК</p>
          <h2 style={{ textAlign: "center" }}>
            Положение
            <br />
            <Miss value={v.title} />
          </h2>
          <p style={{ textAlign: "center" }}>
            <Miss value={v.dates_ru} /> · <Miss value={v.venue_name_ru} />
          </p>
          <h3>
            1. Общие положения
            {onJumpEdit ? (
              <button type="button" className={styles.docJump} onClick={() => onJumpEdit(1)}>
                изменить
              </button>
            ) : null}
          </h3>
          <p>
            Организатор: <Miss value={v.organizer_label_ru} />. Тип: <Miss value={v.event_type_ru} />. Уровень:{" "}
            <Miss value={v.level_ru} />.
          </p>
          <p>
            Проведение: <Miss value={v.conduct_method_ru} />, буксировка: <Miss value={v.towing_method_ru} />.
          </p>
          <h3>
            2. Программа
            {onJumpEdit ? (
              <button type="button" className={styles.docJump} onClick={() => onJumpEdit(2)}>
                изменить
              </button>
            ) : null}
          </h3>
          <ul>
            {v.program?.map((p) => (
              <li key={p.discipline_ru}>
                {p.discipline_ru}: {p.categories?.join(", ") || "—"} · {p.rules_ru}
              </li>
            ))}
          </ul>
          <h3>
            3. Допуск и безопасность
            {onJumpEdit ? (
              <button type="button" className={styles.docJump} onClick={() => onJumpEdit(4)}>
                изменить
              </button>
            ) : null}
          </h3>
          <p>
            Допуск: {v.eligibility?.join("; ") || "—"}. Безопасность: {v.safety?.join("; ") || "—"}.
          </p>
          <p>
            Площадка: <Miss value={v.venue_name_ru} /> {v.venue_detail_ru ? `· ${v.venue_detail_ru}` : ""}{" "}
            {v.venue_safety_label_ru ? `· ${v.venue_safety_label_ru}` : ""}
          </p>
          <p className={styles.small}>{v.version_label_ru}</p>
          {v.jump_links?.length ? (
            <p className={styles.small}>
              Перейти к редактированию:{" "}
              {v.jump_links.map((j) => (
                <button
                  key={j.label_ru}
                  type="button"
                  className={styles.docJump}
                  onClick={() => onJumpEdit?.(j.step)}
                >
                  {j.label_ru}
                </button>
              ))}
            </p>
          ) : null}
        </div>
      </article>
    );
  }

  if (kind === "athlete") {
    const v = previews.athlete as unknown as AthleteView;
    return (
      <article className={styles.pv}>
        <div className={styles.pvBanner}>{v.banner_ru}</div>
        <div className={styles.pvBody}>
          <div className={styles.hero}>
            <h2>
              <Miss value={v.title} />
            </h2>
            <p>
              <Miss value={v.dates_ru} />
            </p>
            <p>
              <Miss value={v.venue_name_ru} />
            </p>
          </div>
          <p>
            Взнос: <Miss value={v.athlete_fee_ru} />
          </p>
          <ExampleProgram example={v.example_program} />
          <p className={styles.small}>{v.version_label_ru}</p>
        </div>
      </article>
    );
  }

  const v = previews.spectator as unknown as SpectatorView;
  return (
    <article className={styles.pv}>
      <div className={styles.pvBanner}>{v.banner_ru}</div>
      <div className={styles.pvBody}>
        <div className={styles.hero}>
          <h2>
            <Miss value={v.title} />
          </h2>
          <p>
            <strong>Когда:</strong> <Miss value={v.dates_ru} />
          </p>
          <p>
            <strong>Где:</strong> <Miss value={v.venue_name_ru} />
            {v.venue_city_ru ? `, ${v.venue_city_ru}` : ""}
          </p>
          <p>
            <strong>Вход:</strong> <Miss value={v.spectator_entry_ru} />
          </p>
        </div>
        <h3>Что смотреть</h3>
        <div className={styles.highlightCards}>
          {(v.highlights || []).map((h) => (
            <div key={`${h.time}-${h.title_ru}`} className={styles.highlightCard}>
              <strong>{h.time}</strong>
              <span>{h.title_ru}</span>
            </div>
          ))}
        </div>
        <ExampleProgram example={v.example_program} audienceSpectator />
        <h3>Как добраться</h3>
        <p>
          <Miss value={v.how_to_get} />
        </p>
        <h3>Зарезервировано</h3>
        <div className={styles.reserved}>
          {(v.reserved_blocks || []).map((b) => (
            <div key={b.title_ru}>
              <strong>{b.title_ru}</strong>
              {b.body_ru}
            </div>
          ))}
        </div>
        <p className={styles.small}>{v.version_label_ru}</p>
      </div>
    </article>
  );
}

function ExampleProgram({
  example,
  audienceSpectator,
}: {
  example?: AthleteView["example_program"];
  audienceSpectator?: boolean;
}) {
  if (!example?.items?.length) return null;
  const days = [...new Set(example.items.map((i) => i.day))];
  return (
    <>
      <span className={styles.exampleLabel}>{example.label_ru}</span>
      {days.map((d) => (
        <div key={d}>
          <p style={{ fontWeight: 700 }}>{fmtDateWeekday(d)}</p>
          <ul className={styles.sched}>
            {example.items
              .filter((it) => it.day === d)
              .map((it) => (
                <li
                  key={`${it.day}-${it.time}-${it.title_ru}`}
                  className={audienceSpectator && it.highlight ? styles.schedHl : undefined}
                >
                  <span className={styles.schedTime}>{it.time}</span>
                  <span>{it.title_ru}</span>
                </li>
              ))}
          </ul>
        </div>
      ))}
    </>
  );
}