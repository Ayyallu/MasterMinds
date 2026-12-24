"use client";

import { useCallback, useEffect, useState } from "react";
import { LoginForm } from "@/components/LoginForm";
import { LoadingState } from "@/components/ui";
import { api, clearTokens, getToken, isAuthFailure } from "@/lib/api";
import { homeFor, safeNext } from "@/lib/loginRedirect";
import { tr } from "@/lib/i18n";

type Me = { roles: string[]; is_super_admin: boolean; must_change_password?: boolean };

/** The single sign-in page (US-47). `?next=` returns to a bookmarked page. */
export default function LoginPage() {
  const [ready, setReady] = useState(false);
  const [college, setCollege] = useState("");

  const goHome = useCallback(async () => {
    const params = new URLSearchParams(window.location.search);
    const me = await api<Me>("/auth/me");
    // After a reset the portal home asks for a new password first (US-57).
    window.location.replace((me.must_change_password ? null : safeNext(params.get("next"))) ?? homeFor(me));
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setCollege((params.get("college") ?? "").trim().toUpperCase());
    if (!getToken()) {
      setReady(true);
      return;
    }
    // Already signed in: skip the form.
    goHome().catch((err) => {
      if (isAuthFailure(err)) clearTokens();
      setReady(true);
    });
  }, [goHome]);

  if (!ready) {
    return (
      <div style={{ display: "grid", placeItems: "center", minHeight: "100vh" }}>
        <LoadingState label={tr("login.loading")} />
      </div>
    );
  }

  return <LoginForm initialCollege={college} onSignedIn={() => void goHome()} />;
}
