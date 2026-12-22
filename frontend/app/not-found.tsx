"use client";

import Link from "next/link";
import { Icon } from "@/components/icons";
import { tr, useT } from "@/lib/i18n";

export default function NotFound() {
  useT(); // redraw in the saved language after hydration
  return (
    <main
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        padding: "var(--s-6)",
      }}
    >
      <div className="card card-pad" style={{ maxWidth: 460, width: "100%", textAlign: "center" }}>
        <div className="stack gap-4" style={{ alignItems: "center" }}>
          <span className="stat-icon">
            <Icon.Search size={20} />
          </span>
          <h1 style={{ margin: 0, color: "var(--text-strong)" }}>{tr("notFound.pageNotFound")}</h1>
          <p className="muted" style={{ margin: 0 }}>
            {tr("notFound.thePageYouWereLooking")}
          </p>
          <div className="row gap-3 wrap" style={{ justifyContent: "center" }}>
            <Link href="/" className="btn btn-primary">
              {tr("notFound.goToHome")}
            </Link>
            <Link href="/login" className="btn btn-secondary">
              {tr("notFound.signIn")}
            </Link>
          </div>
        </div>
      </div>
    </main>
  );
}
