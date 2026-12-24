"use client";

import { AuthLayout } from "./AuthLayout";
import { PasswordCard } from "./ChangePassword";
import { Alert, Button } from "./ui";
import { useT } from "@/lib/i18n";

/** US-57: the only screen after an administrator reset the password. The API
 * refuses everything else until a new password is chosen. */
export function MustChangePassword({ onChanged, onSignOut }: { onChanged: () => void; onSignOut: () => void }) {
  const { t } = useT();
  return (
    <AuthLayout eyebrow={t("mustChange.eyebrow")} title={t("mustChange.title")} subtitle={t("mustChange.subtitle")}>
      <div className="stack gap-4">
        <Alert tone="info">{t("mustChange.hint")}</Alert>
        <PasswordCard onChanged={onChanged} />
        <Button variant="ghost" block onClick={onSignOut}>{t("common.signOut")}</Button>
      </div>
    </AuthLayout>
  );
}
