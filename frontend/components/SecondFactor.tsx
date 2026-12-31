"use client";

import { Field, Input } from "./ui";
import { useT } from "@/lib/i18n";

export type SecondFactorCode = { value: string; recovery: boolean };

/** How the API takes the code; nothing while the field is empty. */
export function secondFactorBody({ value, recovery }: SecondFactorCode): Record<string, string> {
  const code = value.trim();
  if (!code) return {};
  return recovery ? { recovery_code: code } : { totp_code: code };
}

/** The authenticator code of a Super Admin, or one of the recovery codes. */
export function SecondFactorFields({ code, onChange }: { code: SecondFactorCode; onChange: (code: SecondFactorCode) => void }) {
  const { t } = useT();
  const type = (value: string) => onChange({ ...code, value });
  return (
    <>
      {code.recovery ? (
        <Field label={t("login.recovery")} hint={t("login.recoveryHint")}>
          <Input
            autoComplete="off"
            value={code.value}
            aria-label={t("login.recovery")}
            onChange={(e) => type(e.target.value)}
            placeholder="abcde-12345"
            className="mono"
          />
        </Field>
      ) : (
        <Field label={t("login.totp")} hint={t("login.totpHint")}>
          <Input
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code.value}
            aria-label={t("login.totp")}
            onChange={(e) => type(e.target.value)}
            placeholder="123456"
          />
        </Field>
      )}
      <button
        type="button"
        className="link-button text-sm"
        style={{ width: "fit-content" }}
        onClick={() => onChange({ value: "", recovery: !code.recovery })}
      >
        {code.recovery ? t("login.useApp") : t("login.useRecovery")}
      </button>
    </>
  );
}
