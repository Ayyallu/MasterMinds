"use client";

import Link from "next/link";
import HealthStatus from "@/components/HealthStatus";
import { Icon } from "@/components/icons";
import { tr, useT } from "@/lib/i18n";

const features = [
  {
    icon: <Icon.Shield size={20} />,
    get title() {
    return tr("home.secureTenantIsolated");
  },
    get body() {
    return tr("home.serverEnforcedRoleBasedAccess");
  },
  },
  {
    icon: <Icon.ClipboardCheck size={20} />,
    get title() {
    return tr("home.reliableExamDelivery");
  },
    get body() {
    return tr("home.serverAuthoritativeTimingIdempotentAutos");
  },
  },
  {
    icon: <Icon.Sparkles size={20} />,
    get title() {
    return tr("home.aiAssistedAuthoring");
  },
    get body() {
    return tr("home.generateReviewedQuestionCandidatesPre");
  },
  },
  {
    icon: <Icon.Chart size={20} />,
    get title() {
    return tr("home.scoringReporting");
  },
    get body() {
    return tr("home.deterministicReproducibleScoringWithCont");
  },
  },
];

const highlights = [
  { value: "4", get label() {
    return tr("home.questionTypes");
  } },
  { value: "100%", get label() {
    return tr("home.serverTimedAttempts");
  } },
  { value: "2-step", get label() {
    return tr("home.humanReviewGates");
  } },
  { value: "0", get label() {
    return tr("home.answerKeysSentToStudents");
  } },
];

export default function Home() {
  useT(); // redraw in the saved language after hydration
  return (
    <div style={{ minHeight: "100vh", display: "flex", flexDirection: "column", position: "relative", overflow: "hidden", isolation: "isolate" }}>
      <span className="blob" style={{ width: 520, height: 520, background: "#818cf8", top: -200, left: "50%", marginLeft: -520 }} />
      <span className="blob" style={{ width: 460, height: 460, background: "#e879f9", top: -120, left: "50%", marginLeft: 40, animationDelay: "-7s" }} />

      <header className="public-nav">
        <span className="brand">
          <span className="sidebar-logo">
            <Icon.GraduationCap size={20} />
          </span>
          {tr("home.masterminds")}
        </span>
        <div className="row gap-3">
          <Link href="/login" className="btn btn-primary btn-sm">
            {tr("home.signIn")}
          </Link>
        </div>
      </header>

      <main className="grow">
        {/* Hero */}
        <section className="hero">
          <span className="badge badge-accent">
            <Icon.Sparkles size={14} />{" "}{tr("home.onlineExaminationPlatform")}
          </span>
          <h1 className="hero-title">
            {tr("home.onlineExaminationsMade")}{" "}<span className="gradient-text">{tr("home.simplerAndSecure")}</span>
          </h1>
          <p className="hero-sub">
            {tr("home.aSecureExaminationPlatformFor")}
          </p>
          <div className="hero-actions">
            <Link href="/student" className="btn btn-primary btn-lg">
              {tr("home.takeAnExam")}{" "}<Icon.ArrowRight size={18} />
            </Link>
            <Link href="/student/register" className="btn btn-secondary btn-lg">
              {tr("home.registerAsAStudent")}
            </Link>
            <Link href="/admin" className="btn btn-ghost btn-lg">
              {tr("home.manageAnInstitution")}
            </Link>
            <Link href="/register-institution" className="btn btn-ghost btn-lg">
              {tr("home.registerYourInstitution")}
            </Link>
          </div>
        </section>

        {/* Highlights strip */}
        <section style={{ maxWidth: "var(--maxw)", margin: "0 auto", padding: "0 var(--s-6) var(--s-10)" }}>
          <div className="card" style={{ background: "var(--bg-glass)", backdropFilter: "blur(14px)" }}>
            <div className="grid grid-stats card-pad" style={{ textAlign: "center" }}>
              {highlights.map((h) => (
                <div key={h.label} className="stack gap-1">
                  <span className="stat-value gradient-text" style={{ fontSize: "var(--text-2xl)" }}>
                    {h.value}
                  </span>
                  <span className="muted text-sm">{h.label}</span>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Features */}
        <section style={{ maxWidth: "var(--maxw)", margin: "0 auto", padding: "0 var(--s-6) var(--s-16)" }}>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(250px, 1fr))" }}>
            {features.map((f) => (
              <div className="card card-interactive feature-card" key={f.title}>
                <span className="stat-icon">{f.icon}</span>
                <h3>{f.title}</h3>
                <p className="muted text-sm">{f.body}</p>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer style={{ borderTop: "1px solid var(--border)", background: "var(--bg-glass)", backdropFilter: "blur(12px)" }}>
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
