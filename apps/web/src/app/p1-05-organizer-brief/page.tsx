import { Suspense } from "react";
import { notFound } from "next/navigation";
import { P105BriefApp } from "./P105BriefApp";

export const metadata = {
  title: "Создать соревнование",
};

export default function P105OrganizerBriefPage() {
  if (!process.env.NEXT_PUBLIC_P1_05_API_BASE_URL) {
    notFound();
  }

  return (
    <Suspense
      fallback={
        <p style={{ padding: "1.5rem", textAlign: "center" }}>Загрузка мастера брифа…</p>
      }
    >
      <P105BriefApp />
    </Suspense>
  );
}