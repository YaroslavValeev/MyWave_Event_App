"use client";

import { combineIsoDateTime, fmtRange, isoToRu, normTime, ruToIso, splitIsoDateTime, validIsoDate } from "@/lib/p1-05/dates";
import { itemGate, isTraining } from "@/lib/p1-05/validation";
import type {
  BriefContent,
  BriefPayload,
  KnowledgeOption,
  P105Catalogs,
  P105Context,
  ProgramItem,
  ReadinessPayload,
  RulesCatalogItem,
  SpotCatalogItem,
} from "@/lib/p1-05/types";
import { CatalogCheckboxes } from "./CatalogCheckboxes";
import { P105ApiPreviews } from "./P105ApiPreviews";
import styles from "./p105.module.css";

type Patch = (p: Partial<BriefContent>) => void;
type InvalidFn = (field: string) => boolean;

function entries(map: Record<string, string> | undefined) {
  return Object.entries(map || {});
}

function ChoiceTiles({
  name,
  label,
  options,
  value,
  onChange,
  cols = true,
  required,
}: {
  name: string;
  label: string;
  options: [string, string, string?][];
  value: string;
  onChange: (v: string) => void;
  cols?: boolean;
  required?: boolean;
}) {
  return (
    <LabelField name={name} label={label} required={required}>
      {renderChoiceGrid({ cols, name, options, value, onChange })}
    </LabelField>
  );
}

function LabelField({
  name,
  label,
  required,
  children,
}: {
  name: string;
  label: string;
  required?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className={styles.field} data-field={name}>
      <span className={styles.lbl}>
        {label}
        {required ? <span className={styles.req}> *</span> : null}
      </span>
      {children}
    </div>
  );
}

function renderChoiceGrid({
  cols,
  name,
  options,
  value,
  onChange,
}: {
  cols: boolean;
  name: string;
  options: [string, string, string?][];
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <div className={`${styles.choices} ${cols ? styles.choicesCols : ""}`}>
      {options.map(([code, title, sub]) => (
        <label
          key={code}
          className={`${styles.choice} ${value === code ? styles.choiceChecked : ""}`}
        >
          <input
            className={styles.choiceInput}
            type="radio"
            name={name}
            checked={value === code}
            onChange={() => onChange(code)}
          />
          <span>
            <span className={styles.choiceTitle}>{title}</span>
            {sub ? <span className={styles.choiceSub}>{sub}</span> : null}
          </span>
        </label>
      ))}
    </div>
  );
}

function DatePair({
  fieldKey,
  label,
  isoValue,
  onChange,
  invalid,
  optionalTraining,
  content,
}: {
  fieldKey: string;
  label: string;
  isoValue: string;
  onChange: (iso: string) => void;
  invalid: InvalidFn;
  optionalTraining?: boolean;
  content: BriefContent;
}) {
  const { date, time } = splitIsoDateTime(isoValue);
  return (
    <div className={styles.field} data-field={fieldKey}>
      <span className={styles.lbl}>
        {label}
        {optionalTraining && isTraining(content) ? (
          <span className={styles.opt}> (необязательно для тренировки)</span>
        ) : (
          <span className={styles.req}> *</span>
        )}
      </span>
      <div className={styles.row2}>
        <input
          className={`${styles.input} ${invalid(fieldKey) ? styles.invalid : ""}`}
          placeholder="ДД.ММ.ГГГГ"
          value={isoToRu(date)}
          onChange={(e) => {
            const iso = ruToIso(e.target.value);
            onChange(combineIsoDateTime(validIsoDate(iso) ? iso : date, time || "00:00"));
          }}
        />
        <input
          className={styles.input}
          placeholder="ЧЧ:ММ"
          value={time}
          onChange={(e) => {
            const t = normTime(e.target.value);
            onChange(combineIsoDateTime(date || "1970-01-01", t));
          }}
        />
      </div>
    </div>
  );
}

export function Step1({
  content,
  context,
  catalogs,
  patch,
  invalid,
}: {
  content: BriefContent;
  context: P105Context | null;
  catalogs: P105Catalogs | null;
  patch: Patch;
  invalid: InvalidFn;
}) {
  const org = context?.organization?.label_ru || "";
  return (
    <>
      <Block title="Организатор">
        <div className={styles.infoBox}>
          <strong>{org}</strong>
          <p className={styles.hint}>
            Определяется сервером · Роль: {context?.role_ru || "Организатор"}
          </p>
        </div>
      </Block>
      <Block title="Вид мероприятия">
        <input
          className={`${styles.input} ${invalid("event_title") ? styles.invalid : ""}`}
          value={content.event_title}
          onChange={(e) => patch({ event_title: e.target.value })}
          data-field="event_title"
          placeholder="Название"
        />
        <ChoiceTiles
          name="event_type"
          label="Тип мероприятия"
          value={content.event_type}
          onChange={(event_type) =>
            patch({
              event_type,
              competition_format:
                event_type === "training" ? "not_applicable" : content.competition_format,
            })
          }
          options={entries(catalogs?.event_types)}
          required
        />
        <ChoiceTiles
          name="competition_format"
          label="Соревновательный формат"
          value={content.competition_format}
          onChange={(competition_format) => patch({ competition_format })}
          options={entries(catalogs?.competition_formats).filter(
            ([k]) => isTraining(content) || k !== "not_applicable",
          )}
          required
        />
        <ChoiceTiles
          name="event_level"
          label="Уровень"
          value={content.event_level}
          onChange={(event_level) => patch({ event_level })}
          options={entries(catalogs?.event_levels)}
          required
        />
        {content.event_level === "local" ? (
          <label className={`${styles.choice} ${styles.choiceCompact}`}>
            <input
              type="checkbox"
              className={styles.choiceInput}
              checked={content.municipal_level_confirmed}
              onChange={(e) => patch({ municipal_level_confirmed: e.target.checked })}
            />
            <span className={styles.choiceTitle}>Муниципальный уровень подтверждён</span>
          </label>
        ) : null}
        <ChoiceTiles
          name="official_status"
          label="Официальный статус"
          value={content.official_status}
          onChange={(official_status) => patch({ official_status })}
          options={entries(catalogs?.official_status)}
          required
        />
        <ChoiceTiles
          name="region"
          label="Регион"
          value={content.region}
          onChange={(region) => patch({ region })}
          options={entries(catalogs?.regions)}
          required
        />
      </Block>
      <Block title="Как проводится">
        <ChoiceTiles
          name="conduct_method"
          label="Способ проведения"
          value={content.conduct_method}
          onChange={(conduct_method) => patch({ conduct_method, spot_id: "", installation_id: "" })}
          options={entries(catalogs?.conduct_methods)}
          required
        />
        <ChoiceTiles
          name="towing_method"
          label="Способ буксировки"
          value={content.towing_method}
          onChange={(towing_method) => patch({ towing_method })}
          options={[
            ["cable", "Электротяга", "Кабельная дорога"],
            ["boat", "Катер", "Буксировка за катером"],
          ]}
          required
        />
      </Block>
      <Block title="Контакт оргкомитета">
        <input
          className={styles.input}
          type="email"
          placeholder="Почта"
          value={content.org_contact_email}
          onChange={(e) => patch({ org_contact_email: e.target.value })}
        />
        <input
          className={styles.input}
          type="tel"
          style={{ marginTop: "0.5rem" }}
          placeholder="Телефон"
          value={content.org_contact_phone}
          onChange={(e) => patch({ org_contact_phone: e.target.value })}
        />
      </Block>
    </>
  );
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className={styles.block}>
      <h3>{title}</h3>
      {children}
    </div>
  );
}

export function Step2({
  content,
  catalogs,
  knowledge,
  rulesCatalog,
  patch,
  invalid,
  rulesForDiscipline,
}: {
  content: BriefContent;
  catalogs: P105Catalogs | null;
  knowledge: KnowledgeOption[];
  rulesCatalog: RulesCatalogItem[];
  patch: Patch;
  invalid: InvalidFn;
  rulesForDiscipline: (code: string) => RulesCatalogItem[];
}) {
  const used = new Set(content.program_items.map((p) => p.discipline));
  const avail = (catalogs?.disciplines || []).filter((d) => !used.has(d.code));

  const updateItem = (id: string, partial: Partial<ProgramItem>) => {
    patch({
      program_items: content.program_items.map((p) =>
        (p.program_item_id || p.discipline) === id ? { ...p, ...partial } : p,
      ),
    });
  };

  const addDiscipline = (code: string) => {
    const rules = rulesForDiscipline(code);
    patch({
      program_items: [
        ...content.program_items,
        {
          program_item_id: `tmp-${Date.now()}`,
          discipline: code,
          categories: [],
          gender_divisions: [],
          rules_id: rules[0]?.rules_id || null,
          knowledge_template: knowledge[0]?.key || null,
        },
      ],
    });
  };

  const setGenderAll = (gender_divisions: ProgramItem["gender_divisions"]) => {
    patch({
      program_items: content.program_items.map((p) => ({ ...p, gender_divisions })),
    });
  };

  return (
    <>
      <p className={styles.actionHint}>Выберите дисциплину — от неё зависят категории и правила.</p>
      {content.program_items.map((p, i) => {
        const label = catalogs?.disciplines.find((d) => d.code === p.discipline)?.label_ru || p.discipline;
        const rulesMeta = rulesCatalog.find((r) => r.rules_id === p.rules_id);
        const gate = itemGate(p.knowledge_template, knowledge, Boolean(rulesMeta?.confirms_sport_rules));
        const pid = p.program_item_id || p.discipline;
        return (
          <div key={pid} className={styles.pitem}>
            <div className={styles.pitemHead}>
              <h4>{label}</h4>
              <button
                type="button"
                className={styles.btnQuiet}
                onClick={() =>
                  patch({ program_items: content.program_items.filter((x) => (x.program_item_id || x.discipline) !== pid) })
                }
              >
                Убрать
              </button>
            </div>
            <CatalogCheckboxes
              label="Категории"
              required
              suggestions={catalogs?.category_suggestions || []}
              selected={p.categories}
              customValue=""
              onChange={(categories) => updateItem(pid, { categories })}
              onCustomChange={() => {}}
              invalid={invalid(`cat-${i}`)}
              fieldId={`cat-${i}`}
            />
            <LabelField name={`rules-${i}`} label="Версия правил" required>
              <select
                className={`${styles.select} ${invalid(`rules-${i}`) ? styles.invalid : ""}`}
                value={p.rules_id || ""}
                onChange={(e) => updateItem(pid, { rules_id: e.target.value || null })}
              >
                <option value="">Выберите из каталога</option>
                {rulesForDiscipline(p.discipline).map((r) => (
                  <option key={r.rules_id} value={r.rules_id}>
                    {r.label_ru}
                  </option>
                ))}
              </select>
              {rulesMeta ? (
                <div className={styles.source}>
                  <span className={styles.srcChip}>{rulesMeta.source_label_ru}</span>
                </div>
              ) : null}
            </LabelField>
            <LabelField name={`tpl-${i}`} label="Требования Knowledge" required>
              <select
                className={styles.select}
                value={p.knowledge_template || ""}
                onChange={(e) => updateItem(pid, { knowledge_template: e.target.value || null })}
              >
                {knowledge.map((t) => (
                  <option key={t.key} value={t.key}>
                    {t.label_ru}
                  </option>
                ))}
              </select>
              <span className={gate.ok ? styles.badgeOk : styles.badgeWarn}>{gate.text}</span>
            </LabelField>
          </div>
        );
      })}
      {avail.length ? (
        <div className={styles.choices}>
          {avail.map((d) => (
            <button key={d.code} type="button" className={styles.btn} onClick={() => addDiscipline(d.code)}>
              + {d.label_ru}
            </button>
          ))}
        </div>
      ) : null}
      <CatalogCheckboxes
        label="Гендер / дивизион"
        suggestions={catalogs?.gender_division_suggestions || []}
        selected={content.program_items[0]?.gender_divisions || []}
        customValue=""
        onChange={setGenderAll}
        onCustomChange={() => {}}
        fieldId="gender_division"
      />
      <textarea
        className={styles.textarea}
        value={content.program_note}
        onChange={(e) => patch({ program_note: e.target.value })}
        placeholder="Описание программы"
      />
    </>
  );
}

export function Step3({
  content,
  catalogs,
  spots,
  patch,
  invalid,
}: {
  content: BriefContent;
  catalogs: P105Catalogs | null;
  spots: SpotCatalogItem[];
  patch: Patch;
  invalid: InvalidFn;
}) {
  const filtered = spots.filter(
    (s) => !content.conduct_method || s.conduct_methods.includes(content.conduct_method),
  );
  const spot = filtered.find((s) => s.spot_id === content.spot_id);
  return (
    <>
      <Block title="Даты">
        <div className={styles.row2}>
          <DatePair
            fieldKey="starts_at"
            label="Начало"
            isoValue={content.starts_at}
            onChange={(starts_at) => patch({ starts_at })}
            invalid={invalid}
            content={content}
          />
          <DatePair
            fieldKey="ends_at"
            label="Окончание"
            isoValue={content.ends_at}
            onChange={(ends_at) => patch({ ends_at })}
            invalid={invalid}
            content={content}
          />
        </div>
        <DatePair
          fieldKey="registration_deadline"
          label="Регистрация до"
          isoValue={content.registration_deadline}
          onChange={(registration_deadline) => patch({ registration_deadline })}
          invalid={invalid}
          optionalTraining
          content={content}
        />
      </Block>
      <Block title="Площадка">
        <ChoiceTiles
          name="venue_source"
          label="Источник площадки"
          value={content.venue_source}
          onChange={(venue_source) =>
            patch({ venue_source: venue_source as BriefContent["venue_source"] })
          }
          options={[
            ["spotmap", "Справочник SpotMap"],
            ["manual", "Вручную · Не проверена"],
          ]}
        />
        {content.venue_source === "spotmap" ? (
          <>
            <select
              className={`${styles.select} ${invalid("spot_id") ? styles.invalid : ""}`}
              value={content.spot_id}
              onChange={(e) => patch({ spot_id: e.target.value, installation_id: "" })}
              data-field="spot_id"
            >
              <option value="">Площадка</option>
              {filtered.map((s) => (
                <option key={s.spot_id} value={s.spot_id}>
                  {s.label_ru}
                </option>
              ))}
            </select>
            {spot ? (
              <select
                className={`${styles.select} ${invalid("installation_id") ? styles.invalid : ""}`}
                style={{ marginTop: "0.5rem" }}
                value={content.installation_id}
                onChange={(e) => patch({ installation_id: e.target.value })}
                data-field="installation_id"
              >
                <option value="">Установка</option>
                {spot.installations.map((inst) => (
                  <option key={inst.installation_id} value={inst.installation_id}>
                    {inst.label_ru}
                  </option>
                ))}
              </select>
            ) : null}
            <p className={styles.hint}>SpotMap ≠ подтверждение безопасности площадки.</p>
            <label className={`${styles.choice} ${styles.choiceCompact}`}>
              <input
                type="checkbox"
                className={styles.choiceInput}
                checked={content.venue_safety_confirmed}
                onChange={(e) => patch({ venue_safety_confirmed: e.target.checked })}
              />
              <span className={styles.choiceTitle}>Документы безопасности подтверждены (тест)</span>
            </label>
          </>
        ) : (
          <>
            <input
              className={styles.input}
              value={content.venue_manual_name}
              onChange={(e) => patch({ venue_manual_name: e.target.value })}
              data-field="venue_manual_name"
              placeholder="Название"
            />
            <input
              className={styles.input}
              style={{ marginTop: "0.5rem" }}
              value={content.venue_manual_address}
              onChange={(e) => patch({ venue_manual_address: e.target.value })}
              data-field="venue_manual_address"
              placeholder="Адрес"
            />
          </>
        )}
      </Block>
      <p className={styles.small}>
        Даты: {fmtRange(
          splitIsoDateTime(content.starts_at).date,
          splitIsoDateTime(content.ends_at).date,
        )}
      </p>
    </>
  );
}

export function Step4({
  content,
  catalogs,
  patch,
  invalid,
}: {
  content: BriefContent;
  catalogs: P105Catalogs | null;
  patch: Patch;
  invalid: InvalidFn;
}) {
  return (
    <>
      <CatalogCheckboxes
        label="Документы допуска"
        required
        suggestions={catalogs?.eligibility_suggestions || []}
        selected={content.eligibility_docs}
        customValue=""
        onChange={(eligibility_docs) => patch({ eligibility_docs })}
        onCustomChange={() => {}}
        invalid={invalid("eligibility_docs")}
        fieldId="eligibility_docs"
      />
      <label className={`${styles.choice} ${styles.choiceCompact}`}>
        <input
          type="checkbox"
          className={styles.choiceInput}
          checked={content.minors_allowed}
          onChange={(e) => patch({ minors_allowed: e.target.checked })}
        />
        <span className={styles.choiceTitle}>Участвуют несовершеннолетние</span>
      </label>
      {content.minors_allowed ? (
        <textarea
          className={styles.textarea}
          value={content.guardian_consent_note}
          onChange={(e) => patch({ guardian_consent_note: e.target.value })}
          data-field="guardian_consent_note"
        />
      ) : null}
      <CatalogCheckboxes
        label="Меры безопасности"
        required
        suggestions={catalogs?.safety_suggestions || []}
        selected={content.safety_measures}
        customValue=""
        onChange={(safety_measures) => patch({ safety_measures })}
        onCustomChange={() => {}}
        invalid={invalid("safety_measures")}
        fieldId="safety_measures"
      />
      <input
        className={`${styles.input} ${invalid("responsible_person") ? styles.invalid : ""}`}
        placeholder="Ответственный за проведение"
        value={content.responsible_person}
        onChange={(e) => patch({ responsible_person: e.target.value })}
        data-field="responsible_person"
      />
      {!isTraining(content) ? (
        <>
          <ChoiceTiles
            name="judging_panel"
            label="Судейство"
            value={content.judging_panel}
            onChange={(judging_panel) => patch({ judging_panel })}
            options={entries(catalogs?.judging_panels)}
            required
          />
          {content.judging_panel === "custom" ? (
            <input
              className={styles.input}
              type="number"
              placeholder="Число судей"
              value={content.judges_count ?? ""}
              onChange={(e) =>
                patch({ judges_count: e.target.value ? Number(e.target.value) : null })
              }
              data-field="judges_count"
            />
          ) : null}
          <CatalogCheckboxes
            label="Роли судейства"
            suggestions={catalogs?.judging_role_suggestions || []}
            selected={content.judging_roles}
            customValue=""
            onChange={(judging_roles) => patch({ judging_roles })}
            onCustomChange={() => {}}
            fieldId="judging_roles"
          />
        </>
      ) : null}
    </>
  );
}

export function Step5({
  content,
  catalogs,
  patch,
  invalid,
}: {
  content: BriefContent;
  catalogs: P105Catalogs | null;
  patch: Patch;
  invalid: InvalidFn;
}) {
  return (
    <>
      <ChoiceTiles
        name="athlete_fee"
        label="Спортивный взнос"
        value={content.athlete_fee}
        onChange={(athlete_fee) => patch({ athlete_fee })}
        options={entries(catalogs?.athlete_fees)}
        required
      />
      {content.athlete_fee === "paid" ? (
        <input
          className={`${styles.input} ${invalid("athlete_fee_amount") ? styles.invalid : ""}`}
          type="number"
          value={content.athlete_fee_amount ?? ""}
          onChange={(e) =>
            patch({ athlete_fee_amount: e.target.value ? Number(e.target.value) : null })
          }
          data-field="athlete_fee_amount"
        />
      ) : null}
      <ChoiceTiles
        name="spectator_entry"
        label="Вход для зрителей"
        value={content.spectator_entry}
        onChange={(spectator_entry) => patch({ spectator_entry })}
        options={entries(catalogs?.spectator_entry)}
        required
      />
      {content.spectator_entry === "paid" ? (
        <input
          className={styles.input}
          type="number"
          value={content.spectator_ticket_price ?? ""}
          onChange={(e) =>
            patch({ spectator_ticket_price: e.target.value ? Number(e.target.value) : null })
          }
          data-field="spectator_ticket_price"
        />
      ) : null}
      {content.spectator_entry && content.spectator_entry !== "none" ? (
        <textarea
          className={styles.textarea}
          value={content.spectator_zones}
          onChange={(e) => patch({ spectator_zones: e.target.value })}
          data-field="spectator_zones"
        />
      ) : null}
      <textarea
        className={`${styles.textarea} ${invalid("how_to_get") ? styles.invalid : ""}`}
        value={content.how_to_get}
        onChange={(e) => patch({ how_to_get: e.target.value })}
        data-field="how_to_get"
        placeholder="Как добраться"
      />
    </>
  );
}

export function Step6({
  readiness,
  previews,
  preview,
  setPreview,
  reviewed,
  setReviewed,
  onJumpStep,
  onAckReview,
  onRequestApproval,
  canRequest,
}: {
  readiness: ReadinessPayload;
  previews: BriefPayload["previews"];
  preview: "official" | "athlete" | "spectator";
  setPreview: (p: "official" | "athlete" | "spectator") => void;
  reviewed: boolean;
  setReviewed: (v: boolean) => void;
  onJumpStep: (n: number) => void;
  onAckReview: () => void;
  onRequestApproval: () => void;
  canRequest: boolean;
}) {
  const tabs: ("official" | "athlete" | "spectator")[] = ["official", "athlete", "spectator"];
  const tabShort = ["Документ", "Спортсмен", "Зритель"];
  return (
    <>
      <div className={styles.tabs} role="tablist" aria-label="Предпросмотры">
        {tabs.map((t, i) => (
          <button
            key={t}
            type="button"
            role="tab"
            aria-selected={preview === t}
            className={`${styles.tabBtn} ${preview === t ? styles.tabActive : ""}`}
            onClick={() => setPreview(t)}
          >
            {tabShort[i]}
          </button>
        ))}
      </div>
      <P105ApiPreviews kind={preview} previews={previews} onJumpEdit={onJumpStep} />
      <h3 className={styles.readinessHeading}>Готовность</h3>
      <ul className={styles.reasons}>
        <li>
          <span className={readiness.fields.ok ? styles.badgeOk : styles.badgeErr}>✓</span>
          <div>
            <strong>{readiness.fields.ok ? "Поля заполнены" : readiness.fields.label_ru}</strong>
          </div>
        </li>
        <li>
          <span className={readiness.requirements.ok ? styles.badgeOk : styles.badgeWarn}>✓</span>
          <div>
            <strong>{readiness.requirements.label_ru}</strong>
          </div>
        </li>
        <li>
          <span className={styles.badgeNeutral}>◎</span>
          <div>
            <strong>{readiness.venue.label_ru}</strong>
          </div>
        </li>
        <li>
          <span className={styles.badgeInfo}>…</span>
          <div>
            <strong>{readiness.approval.label_ru}</strong>
          </div>
        </li>
        <li>
          <span className={styles.badgeInfo}>P1-04</span>
          <div>
            <strong>{readiness.multi_discipline_exchange.label_ru}</strong>
            <p className={styles.small}>{readiness.multi_discipline_exchange.note_ru}</p>
          </div>
        </li>
      </ul>
      <label className={`${styles.choice} ${styles.choiceCompact}`}>
        <input
          type="checkbox"
          className={styles.choiceInput}
          checked={reviewed}
          onChange={(e) => {
            setReviewed(e.target.checked);
            if (e.target.checked) onAckReview();
          }}
        />
        <span className={styles.choiceTitle}>
          Я просмотрел три предпросмотра (отметка не заменяет запрос на согласование).
        </span>
      </label>
      <button
        type="button"
        className={`${styles.btnPrimary} ${!canRequest ? styles.btnDisabled : ""}`}
        disabled={!canRequest}
        onClick={onRequestApproval}
      >
        Запросить согласование
      </button>
    </>
  );
}