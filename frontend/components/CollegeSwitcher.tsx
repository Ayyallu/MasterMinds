"use client";

import { useState } from "react";
import { Select, useToast } from "./ui";
import { type Me, switchCollege } from "@/lib/session";
import { tr, useT } from "@/lib/i18n";

/** US-49: for people in more than one college. Lists their colleges and
 * reopens the app in the chosen one (remembered for the next sign-in). */
export function CollegeSwitcher({ me }: { me: Me }) {
  const { t } = useT();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const colleges = me.colleges ?? [];
  if (colleges.length < 2 || me.active_institution_id === undefined) return null;

  async function change(id: number) {
    if (id === me.active_institution_id) return;
    setBusy(true);
    try {
      await switchCollege(me, id);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("college.switchFailed"), "error");
      setBusy(false);
    }
  }

  return (
    <div className="college-switcher">
      <Select
        aria-label={t("college.switch")}
        value={me.active_institution_id}
        disabled={busy}
        onChange={(e) => void change(Number(e.target.value))}
      >
        {colleges.map((c) => (
          <option key={c.id} value={c.id}>
            {c.name} ({c.code})
          </option>
        ))}
      </Select>
    </div>
  );
}
