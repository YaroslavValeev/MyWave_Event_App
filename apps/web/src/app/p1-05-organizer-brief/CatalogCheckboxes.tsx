"use client";

import { useState } from "react";
import {
  addAssumption,
  isOptionSelected,
  optionKey,
  removeOption,
  toggleSuggestion,
} from "@/lib/p1-05/catalog-items";
import type { CatalogOption, SuggestionItem } from "@/lib/p1-05/types";
import styles from "./p105.module.css";

type Props = {
  label: string;
  required?: boolean;
  suggestions: SuggestionItem[];
  selected: CatalogOption[];
  customValue: string;
  customPlaceholder?: string;
  onChange: (items: CatalogOption[]) => void;
  onCustomChange: (value: string) => void;
  invalid?: boolean;
  fieldId: string;
};

export function CatalogCheckboxes({
  label,
  required,
  suggestions,
  selected,
  customValue,
  customPlaceholder = "Свой вариант",
  onChange,
  onCustomChange,
  invalid,
  fieldId,
}: Props) {
  const [customLocal, setCustomLocal] = useState(customValue);
  return (
    <div className={styles.field} data-field={fieldId}>
      <span className={styles.lbl} id={`${fieldId}-lbl`}>
        {label}
        {required ? (
          <>
            {" "}
            <span className={styles.req} aria-hidden="true">
              *
            </span>
          </>
        ) : null}
      </span>
      <div className={styles.catalogChecks} role="group" aria-labelledby={`${fieldId}-lbl`}>
        {suggestions.map((s) => (
          <label key={s.code} className={styles.checkRow}>
            <input
              className={styles.choiceInput}
              type="checkbox"
              checked={isOptionSelected(selected, s)}
              onChange={() => onChange(toggleSuggestion(selected, s))}
            />
            <span>{s.label_ru}</span>
          </label>
        ))}
        {selected
          .filter((o) => o.source === "assumption")
          .map((o) => (
            <label key={optionKey(o)} className={styles.checkRow}>
              <input
                className={styles.choiceInput}
                type="checkbox"
                checked
                onChange={() => onChange(removeOption(selected, optionKey(o)))}
              />
              <span>
                {o.label_ru} (свой вариант)
              </span>
            </label>
          ))}
      </div>
      <div className={styles.row2} style={{ marginTop: "0.35rem" }}>
        <input
          className={styles.input}
          type="text"
          value={customLocal}
          placeholder={customPlaceholder}
          onChange={(e) => {
            setCustomLocal(e.target.value);
            onCustomChange(e.target.value);
          }}
          aria-label={customPlaceholder}
        />
        <button
          type="button"
          className={styles.btn}
          onClick={() => {
            onChange(addAssumption(selected, customLocal));
            setCustomLocal("");
          }}
        >
          Добавить свой вариант
        </button>
      </div>
      {invalid ? (
        <p className={styles.err}>Выберите хотя бы один пункт или добавьте свой вариант.</p>
      ) : null}
    </div>
  );
}