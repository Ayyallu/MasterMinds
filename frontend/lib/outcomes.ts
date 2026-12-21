"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

/** US-42: revised Bloom's taxonomy, lowest to highest. */
export const BLOOM_LEVELS = [
  { value: "remember", label: "Remember" },
  { value: "understand", label: "Understand" },
  { value: "apply", label: "Apply" },
  { value: "analyze", label: "Analyze" },
  { value: "evaluate", label: "Evaluate" },
  { value: "create", label: "Create" },
] as const;

export function bloomLabel(value: string | null | undefined): string {
  return BLOOM_LEVELS.find((b) => b.value === value)?.label ?? "";
}

export type Outcome = { id: number; course_id: number; code: string; description: string; question_count: number };
export type OutcomeList = {
  course_id: number;
  course_code: string;
  course_name: string;
  can_manage: boolean;
  outcomes: Outcome[];
};
export type CourseOption = { id: number; label: string };

/** Courses from the user's offerings (faculty: those they teach; admins: all). */
export function useCourseOptions(institutionId: number | undefined): CourseOption[] {
  const [options, setOptions] = useState<CourseOption[]>([]);
  useEffect(() => {
    if (!institutionId) return;
    let live = true;
    api<{ course_id: number; course_code: string | null; course_name: string | null }[]>(
      `/institutions/${institutionId}/offerings`,
    )
      .then((rows) => {
        const seen = new Map<number, string>();
        for (const o of rows) {
          if (!seen.has(o.course_id)) seen.set(o.course_id, [o.course_code, o.course_name].filter(Boolean).join(" - "));
        }
        if (live) setOptions([...seen].map(([id, label]) => ({ id, label })).sort((a, b) => a.label.localeCompare(b.label)));
      })
      .catch(() => live && setOptions([]));
    return () => {
      live = false;
    };
  }, [institutionId]);
  return options;
}

/** Outcomes of one course; reload() after a change. */
export function useOutcomes(institutionId: number | undefined, courseId: number | null | undefined) {
  const [data, setData] = useState<OutcomeList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    setData(null);
    setError(null);
    if (!institutionId || !courseId) return;
    let live = true;
    api<OutcomeList>(`/institutions/${institutionId}/courses/${courseId}/outcomes`)
      .then((d) => live && setData(d))
      .catch((err) => live && setError(err instanceof Error ? err.message : "Could not load course outcomes."));
    return () => {
      live = false;
    };
  }, [institutionId, courseId, tick]);
  return { data, error, reload: () => setTick((t) => t + 1) };
}
