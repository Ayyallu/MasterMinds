"use client";

import { AuthLayout } from "@/components/AuthLayout";
import { DeletionPanel } from "@/components/DeleteAccount";
import { tr, useT } from "@/lib/i18n";

/** US-105: public, because the stores ask for a page that works without the app. */
export default function DeleteAccountPage() {
  useT();
  return (
    <AuthLayout eyebrow={tr("forgotPassword.accountHelp")} title={tr("deletion.title")} subtitle={tr("deletion.subtitle")}>
      <DeletionPanel />
    </AuthLayout>
  );
}
