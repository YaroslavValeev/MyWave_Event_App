"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { AppHeader } from "@/components/AppHeader";
import { AuthNeeded } from "@/components/AuthNeeded";
import {
  ApiError,
  ChecklistImportPreview,
  consumeChecklistImport,
  getChecklistImportPreview,
  getStoredToken,
  getStoredUser,
} from "@/lib/api";
import { isStaffRole } from "@/lib/roles";

function ChecklistImportInner() {
  const router = useRouter();
  const params = useSearchParams();
  const importId = (params.get("import_id") || "").trim();
  const [preview, setPreview] = useState<ChecklistImportPreview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const token = typeof window !== "undefined" ? getStoredToken() : null;
  const user = typeof window !== "undefined" ? getStoredUser() : null;

  useEffect(() => {
    if (!importId) {
      setError("Не указан идентификатор импорта.");
      return;
    }
    getChecklistImportPreview(importId)
      .then(setPreview)
      .catch((err) => setError(err instanceof ApiError ? err.message : "Не удалось загрузить предпросмотр."));
  }, [importId]);

  async function onCreateDraft() {
    if (!token || !importId) return;
    setPending(true);
    setError(null);
    try {
      const result = await consumeChecklistImport(token, importId);
      router.replace(`/events/${result.event_id}#checklist`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Не удалось создать черновик.");
    } finally {
      setPending(false);
    }
  }

  return (
    <>
      <AppHeader subtitle="Импорт чек-листа" />
      <main id="main" className="container" style={{ padding: "1.25rem 0 2rem" }}>
        <p>
          <Link href="/events">← К событиям</Link>
        </p>
        <h1>Черновик соревнования из чек-листа</h1>
        <p>
          Отметки с бесплатной страницы сайта переносятся как исходные пожелания.
          Они не считаются подтверждённым выполнением.
        </p>
        {error ? <p role="alert">{error}</p> : null}
        {preview ? (
          <>
            <p>
              Шаблон {preview.template_id} · версия {preview.template_version}. Пунктов: {preview.item_count}.
              Пожеланий с сайта: {preview.wished_count}.
            </p>
            <ul>
              {preview.items.filter((item) => item.wished).map((item) => (
                <li key={item.id}>
                  {item.title} <small>({item.section_title})</small>
                </li>
              ))}
            </ul>
            {preview.consumed_event_id ? (
              <p>
                Черновик уже создан.{" "}
                <Link href={`/events/${preview.consumed_event_id}#checklist`}>Открыть событие</Link>
              </p>
            ) : null}
            {!token ? (
              <AuthNeeded next={`/checklist-import?import_id=${encodeURIComponent(importId)}`}>
                Войдите как организатор, чтобы создать один черновик с одним Event ID.
              </AuthNeeded>
            ) : !isStaffRole(user?.role || "") ? (
              <p>Создать соревнование может организатор или администратор.</p>
            ) : (
              <button type="button" className="btn btnPrimary" disabled={pending} onClick={() => void onCreateDraft()}>
                {pending ? "Создаём…" : preview.consumed_event_id ? "Открыть существующий черновик" : "Создать черновик"}
              </button>
            )}
          </>
        ) : null}
      </main>
    </>
  );
}

export default function ChecklistImportPage() {
  return (
    <Suspense fallback={<p>Загрузка импорта…</p>}>
      <ChecklistImportInner />
    </Suspense>
  );
}
