"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { BrandMark } from "./BrandMark";
import { ExamPreview } from "./ExamPreview";
import { tr, useT } from "@/lib/i18n";

/** Split layout for the public account pages: what the product does + form. */
export function AuthLayout({
  eyebrow,
  title,
  subtitle,
  children,
  footer,
}: {
  /** A short line above the title, where the title alone does not say enough. */
  eyebrow?: string;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  useT(); // redraw in the saved language after hydration
  const brand = (
    <Link href="/" className="brand">
      <BrandMark />
      {tr("authLayout.masterminds")}
    </Link>
  );
  return (
    <div className="auth-split">
      <aside className="auth-aside">
        {brand}
        <p className="auth-aside-title">{tr("authLayout.headline")}</p>
        <ul className="auth-points">
          <li>{tr("authLayout.pointSaved")}</li>
          <li>{tr("authLayout.pointChecked")}</li>
          <li>{tr("authLayout.pointSeparate")}</li>
        </ul>
        <ExamPreview />
      </aside>

      <div className="auth-main">
        {/* Only where the panel beside the form is hidden. */}
        <header className="public-nav">{brand}</header>
        <main
          className="grow"
          style={{ display: "grid", placeItems: "center", padding: "var(--s-6) var(--s-4) var(--s-12)" }}
        >
          <div className="auth-panel">
            <div style={{ marginBottom: "var(--s-6)" }}>
              {eyebrow && <span className="muted text-sm">{eyebrow}</span>}
              <h1>{title}</h1>
              {subtitle && (
                <p className="muted" style={{ marginTop: "var(--s-2)" }}>
                  {subtitle}
                </p>
              )}
            </div>
            <div className="card card-pad">{children}</div>
            {footer && (
              <p className="muted text-sm" style={{ marginTop: "var(--s-5)" }}>
                {footer}
              </p>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
