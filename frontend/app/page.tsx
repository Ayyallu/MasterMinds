"use client";

import Link from "next/link";
import { BrandMark } from "@/components/BrandMark";
import { ExamPreview } from "@/components/ExamPreview";
import HealthStatus from "@/components/HealthStatus";
import { tr, useT } from "@/lib/i18n";

export default function Home() {
  useT(); // redraw in the saved language after hydration
  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column" }}>
      <header className="public-nav">
        <span className="brand">
          <BrandMark />
          {tr("home.masterminds")}
        </span>
        <Link href="/login" className="btn btn-secondary btn-sm">
          {tr("home.signIn")}
        </Link>
      </header>

      <main className="grow">
        <section className="hero">
          <div>
            <h1 className="hero-title">{tr("home.title")}</h1>
            <p className="hero-sub">{tr("home.subtitle")}</p>
            <div className="hero-actions">
              <Link href="/student" className="btn btn-primary btn-lg">
                {tr("home.takeAnExam")}
              </Link>
              <Link href="/student/register" className="btn btn-secondary btn-lg">
                {tr("home.registerAsAStudent")}
              </Link>
            </div>
          </div>
          <div className="hero-visual">
            <ExamPreview />
          </div>
        </section>

        <section className="public-section">
          <div className="facts">
            {(["Types", "Clock", "Checked", "Hidden"] as const).map((k) => (
              <div key={k}>
                <h2>{tr(`home.fact${k}`)}</h2>
                <p className="muted text-sm">{tr(`home.fact${k}Body`)}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="public-section">
          <div className="points">
            {(["Separate", "Saved", "Ai", "Marks"] as const).map((k) => (
              <div key={k}>
                <h2>{tr(`home.point${k}`)}</h2>
                <p className="muted">{tr(`home.point${k}Body`)}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="public-section">
          <div className="college-band">
            <h2>{tr("home.forColleges")}</h2>
            <div className="hero-actions">
              <Link href="/register-institution" className="btn btn-secondary">
                {tr("home.registerYourInstitution")}
              </Link>
              <Link href="/admin" className="btn btn-ghost">
                {tr("home.manageAnInstitution")}
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer style={{ borderTop: "1px solid var(--border)" }}>
        <div
          className="row between wrap gap-3"
          style={{ maxWidth: "var(--maxw)", margin: "0 auto", padding: "var(--s-5) var(--s-6)" }}
        >
          <span className="muted text-sm">{tr("home.masterminds2", { v: new Date().getFullYear() })}</span>
          <HealthStatus />
        </div>
      </footer>
    </div>
  );
}
