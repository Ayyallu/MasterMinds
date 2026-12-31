import type { Metadata } from "next";
import type { ReactNode } from "react";

// It shows names, so search engines must not list it, and the number in its
// address must not be passed on to other sites.
export const metadata: Metadata = {
  title: "Check a certificate | MasterMinds",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default function CertificateLayout({ children }: { children: ReactNode }) {
  return children;
}
