import type { Metadata } from "next";
import type { ReactNode } from "react";
import { display, displayExt, inter, interExt, interGreek } from "@/app/fonts";
import { ToastProvider } from "@/components/ui";
import { THEME_BOOT_SCRIPT } from "@/lib/theme";
import { LANG_BOOT_SCRIPT } from "@/lib/langBoot";
import { LanguageHydration } from "@/lib/i18n";
import "katex/dist/katex.min.css";
import "./globals.css";

const FONT_VARIABLES = [inter, interExt, interGreek, display, displayExt].map((f) => f.variable).join(" ");

export const metadata: Metadata = {
  title: "MasterMinds: online exams for colleges",
  description:
    "A secure online examination platform for colleges and universities.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // data-theme is set by the boot script before React hydrates.
    <html lang="en" className={FONT_VARIABLES} data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: LANG_BOOT_SCRIPT }} />
      </head>
      <body>
        <LanguageHydration />
        <ToastProvider>{children}</ToastProvider>
      </body>
    </html>
  );
}
