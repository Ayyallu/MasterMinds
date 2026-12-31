"use client";

import { useCallback, useEffect, useState } from "react";
import { api, clearTokens, getToken, isAuthFailure, signOutSession } from "@/lib/api";
import { signOutToLogin } from "@/lib/loginRedirect";

export type CollegeRef = { id: number; code: string; name: string; chat_available?: boolean; internal_marks?: boolean };

export type Me = {
  id: number;
  email: string | null;
  full_name: string;
  is_super_admin: boolean;
  /** Roles in the active college plus platform roles (see scopeMe). */
  roles: string[];
  institution_ids: number[];
  /** US-49: the college every page works in (last used, else the first). */
  active_institution_id?: number;
  /** Roles across all colleges, as the API sent them. */
  all_roles?: string[];
  roles_by_institution?: Record<string, string[]>;
  hod_by_institution?: Record<string, number[]>;
  platform_roles?: string[];
  last_institution_id?: number | null;
  /** The user's own screen language; null follows the college default. */
  language?: string | null;
  colleges?: CollegeRef[];
  /** US-33: departments this user heads (may approve/reject their exams). */
  hod_department_ids?: number[];
  mfa_enabled?: boolean;
  /** A Super Admin without MFA: only MFA setup is reachable until it is on. */
  mfa_setup_required?: boolean;
  /** US-57: an administrator reset the password; a new one must be chosen first. */
  must_change_password?: boolean;
  /** The Super Admin has made the chatbot available to the active college. */
  chat_available?: boolean;
  /** US-122: students of the active college see their internal marks. */
  internal_marks?: boolean;
};

/** Roles the user holds in one college, plus platform roles. */
export function rolesIn(me: Me, institutionId: number | undefined): string[] {
  const all = me.all_roles ?? me.roles;
  if (institutionId === undefined || !me.roles_by_institution) return all;
  const college = me.roles_by_institution[String(institutionId)] ?? [];
  return Array.from(new Set([...(me.platform_roles ?? []), ...college])).sort();
}

/** US-49: narrow /auth/me to the active college so every page shows that
 * college's data with the user's role there. The server checks roles per
 * college on every request; this only keeps the UI consistent with it. */
export function scopeMe(raw: Me, prefer?: (me: Me, id: number) => boolean): Me {
  const ids = raw.institution_ids;
  const ok = (id: number | null | undefined): id is number =>
    typeof id === "number" && ids.includes(id) && (!prefer || prefer(raw, id));
  let active: number | undefined = ok(raw.last_institution_id) ? raw.last_institution_id : ids.find((id) => ok(id));
  if (active === undefined) active = ids[0];
  const base = { ...raw, all_roles: raw.roles };
  if (active === undefined) return base;
  return {
    ...base,
    active_institution_id: active,
    roles: rolesIn(base, active),
    chat_available: raw.colleges?.find((c) => c.id === active)?.chat_available ?? raw.chat_available,
    internal_marks: raw.colleges?.find((c) => c.id === active)?.internal_marks ?? false,
    hod_department_ids: raw.hod_by_institution ? raw.hod_by_institution[String(active)] ?? [] : raw.hod_department_ids,
  };
}

/** Remember the college to work in, then reopen the right portal for the
 * user's role there. */
export async function switchCollege(me: Me, institutionId: number): Promise<void> {
  await api("/auth/me/college", { method: "PUT", body: { institution_id: institutionId } });
  const roles = rolesIn(me, institutionId);
  const staff = me.is_super_admin || roles.some((r) => r !== "student");
  window.location.assign(staff ? "/admin" : "/student");
}

export type SessionState = {
  me: Me | null;
  loading: boolean;
  error: string | null;
  reload: () => Promise<void>;
  signOut: () => void;
};

/** Loads the current user from /auth/me, exposing role/tenant info. */
export function useSession(): SessionState {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      setMe(scopeMe(await api<Me>("/auth/me")));
      setError(null);
    } catch (err) {
      // Only a rejected session signs the user out. A network error or a
      // backend that is still starting must not discard a valid session.
      if (isAuthFailure(err)) clearTokens();
      setMe(null);
      setError(err instanceof Error ? err.message : "Session expired.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  const signOut = useCallback(() => {
    void signOutToLogin(signOutSession);
  }, []);

  return { me, loading, error, reload, signOut };
}

export function hasRole(me: Me | null, ...roles: string[]): boolean {
  if (!me) return false;
  if (me.is_super_admin) return true;
  return roles.some((r) => me.roles.includes(r));
}

export function primaryRoleLabel(me: Me | null): string {
  if (!me) return "";
  if (me.is_super_admin) return "Super Admin";
  if (me.roles.includes("institution_admin")) return "Institution Admin";
  if (me.roles.includes("central_academic_reviewer")) return "Central Reviewer";
  if (me.roles.includes("teacher")) return "Faculty";
  if (me.roles.includes("student")) return "Student";
  return "Member";
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).slice(0, 2);
  return parts.map((p) => p[0]?.toUpperCase() ?? "").join("") || "U";
}
