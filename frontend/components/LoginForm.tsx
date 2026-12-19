"use client";

import Link from "next/link";
import { useState } from "react";
import { api, setToken } from "@/lib/api";
import { AuthLayout } from "./AuthLayout";
import { Alert, Button, Field, Input } from "./ui";

const LOGIN_FAILED = "Email/roll number or password is incorrect";

/** True when the identifier is an email (staff); otherwise it is a roll number. */
export function isEmail(identifier: string): boolean {
  return identifier.includes("@");
}

/**
 * One sign-in form for everyone (US-47): email or roll number plus password.
 * A roll number also needs the college code. Super Admins get the MFA step.
 */
export function LoginForm({
  initialCollege = "",
  onSignedIn,
}: {
  initialCollege?: string;
  onSignedIn: () => void;
}) {
  const [identifier, setIdentifier] = useState("");
  const [college, setCollege] = useState(initialCollege);
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [mfaNeeded, setMfaNeeded] = useState(false);
  const [useRecovery, setUseRecovery] = useState(false);
  const [recovery, setRecovery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ access_token: string; mfa_required: boolean }>(
        "/auth/login",
        {
          method: "POST",
          auth: false,
          body: {
            ...(isEmail(identifier)
              ? { email: identifier.trim() }
              : { institution_code: college.trim(), register_number: identifier.trim() }),
            password,
            ...(useRecovery && recovery.trim()
              ? { recovery_code: recovery.trim() }
              : totp.trim()
                ? { totp_code: totp.trim() }
                : {}),
          },
        },
      );
      if (res.mfa_required) {
        setMfaNeeded(true);
        setError("Enter your authenticator code to continue.");
        return;
      }
      setToken(res.access_token);
      setPassword("");
      setTotp("");
      setRecovery("");
      onSignedIn();
    } catch (err) {
      const message = err instanceof Error ? err.message : "Sign in failed.";
      // The API intentionally returns 401 after validating the password when
      // MFA is enabled but no TOTP code was supplied. Reveal the code field
      // for that response so the user can retry without changing the API
      // authentication contract or weakening password verification.
      if (message.toLowerCase().includes("mfa code required")) {
        setMfaNeeded(true);
        setError("Enter your authenticator code to continue.");
      } else if (message === "Invalid credentials") {
        setError(LOGIN_FAILED); // older API wording
      } else {
        setError(message);
      }
    } finally {
      setBusy(false);
    }
  }

  const rollNumber = identifier.trim() !== "" && !isEmail(identifier);

  return (
    <AuthLayout
      eyebrow="MasterMinds"
      title="Sign in"
      subtitle="Students use their roll number. Faculty and admins use their email."
      footer={
        <>
          <Link href="/forgot-password">Forgot password?</Link> · New student?{" "}
          <Link href="/student/register">Register for admin approval</Link>
        </>
      }
    >
      <form className="stack gap-4" onSubmit={submit}>
        <Field label="Email or roll number">
          <Input
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            value={identifier}
            aria-label="Email or roll number"
            onChange={(e) => setIdentifier(e.target.value)}
            placeholder="you@college.edu or 23CS001"
          />
        </Field>
        {(rollNumber || (initialCollege && !isEmail(identifier))) && (
          <Field label="College code" hint="Given by your college, for example ABC.">
            <Input
              autoComplete="organization"
              autoCapitalize="characters"
              required
              value={college}
              aria-label="College code"
              onChange={(e) => setCollege(e.target.value)}
            />
          </Field>
        )}
        <Field label="Password">
          <Input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            aria-label="Password"
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
          />
        </Field>
        {mfaNeeded && !useRecovery && (
          <Field label="Authenticator code" hint="6-digit code from your authenticator app.">
            <Input
              inputMode="numeric"
              autoComplete="one-time-code"
              value={totp}
              aria-label="Authenticator code"
              onChange={(e) => setTotp(e.target.value)}
              placeholder="123456"
            />
          </Field>
        )}
        {mfaNeeded && useRecovery && (
          <Field label="Recovery code" hint="One of the codes you saved when you set up MFA. Each works once.">
            <Input
              autoComplete="off"
              value={recovery}
              aria-label="Recovery code"
              onChange={(e) => setRecovery(e.target.value)}
              placeholder="abcde-12345"
              className="mono"
            />
          </Field>
        )}
        {mfaNeeded && (
          <button
            type="button"
            className="link-button text-sm"
            style={{ width: "fit-content" }}
            onClick={() => {
              setUseRecovery((v) => !v);
              setError(null);
            }}
          >
            {useRecovery ? "Use your authenticator app instead" : "Lost your authenticator? Use a recovery code"}
          </button>
        )}
        {error && <Alert tone={mfaNeeded ? "info" : "error"}>{error}</Alert>}
        <Button type="submit" block loading={busy} size="lg">
          Sign in
        </Button>
      </form>
    </AuthLayout>
  );
}
