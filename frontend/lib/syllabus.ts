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
  text_status: "ready" | "no_text" | "none";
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
  return { data, error, reload: () => setTick((t) => t + 1) };
}
