"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

/** US-43: one page (PDF) or heading section (text file) of a syllabus. */
export type SyllabusSection = {
  id: number;
  position: number;
  label: string;
  page_from: number | null;
  page_to: number | null;
  char_count: number;
  preview: string;
};

export type Syllabus = {
  id: number;
  course_id: number;
  title: string;
  /** US-134: a chapter of the textbook; null for other files. */
  chapter_no?: number | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  page_count: number | null;
  /** US-135: "reading" while the AI provider reads the scanned pages. */
  text_status: "ready" | "reading" | "no_text" | "none";
  /** US-135: scanned pages whose text is not read (yet), and why. */
  unread_pages?: number[];
  scan_error?: string | null;
  created_at: string;
  questions: number;
  total_chars: number;
  /** US-61: the chatbot may answer students from this document. */
  shared_with_students?: boolean;
  /** US-126: students of the course may open the file. */
  readable_by_students?: boolean;
  sections: SyllabusSection[];
};

export type SyllabusList = {
  course_id: number;
  course_code: string;
  course_name: string;
  can_manage: boolean;
  /** Characters of syllabus text one generation request may send. */
  max_chars: number;
  max_bytes: number;
  documents: Syllabus[];
};

/** [1, 2, 3, 7] as "1-3, 7". */
export function pageRanges(pages: number[]): string {
  const out: [number, number][] = [];
  for (const p of pages) {
    const last = out[out.length - 1];
    if (last && last[1] === p - 1) last[1] = p;
    else out.push([p, p]);
  }
  return out.map(([a, b]) => (a === b ? `${a}` : `${a}-${b}`)).join(", ");
}

/** Syllabi of one course; reload() after a change. */
export function useSyllabi(institutionId: number | undefined, courseId: number | null | undefined) {
  const [data, setData] = useState<SyllabusList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!institutionId || !courseId) {
      setData(null);
      return;
    }
    let live = true;
    api<SyllabusList>(`/institutions/${institutionId}/courses/${courseId}/syllabus`)
      .then((d) => {
        if (!live) return;
        setData(Array.isArray(d?.documents) ? d : null);
        setError(null);
      })
      .catch((err) => live && setError(err instanceof Error ? err.message : "Could not load the syllabus."));
    return () => {
      live = false;
    };
  }, [institutionId, courseId, tick]);
  // US-135: scanned pages are read in the background.
  const reading = data?.documents.some((d) => d.text_status === "reading") ?? false;
  useEffect(() => {
    if (!reading) return;
    const timer = setInterval(() => setTick((t) => t + 1), 5000);
    return () => clearInterval(timer);
  }, [reading]);
  return { data, error, reload: () => setTick((t) => t + 1) };
}
