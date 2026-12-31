"use client";

/** US-24: lists that the server gives out in pages, at most 200 rows at a time. */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { tr } from "./i18n";

export type Page<T> = { items: T[]; total: number; page: number; page_size: number; next_page?: number | null };

/** An API from before US-24 answers with the whole list. */
function asPage<T>(answer: Page<T> | T[]): Page<T> {
  return Array.isArray(answer)
    ? { items: answer, total: answer.length, page: 1, page_size: Math.max(1, answer.length), next_page: null }
    : answer;
}

function withQuery(path: string, query: Record<string, string>): string {
  const filled = Object.entries(query).filter(([, v]) => v !== "");
  if (!filled.length) return path;
  return `${path}${path.includes("?") ? "&" : "?"}${new URLSearchParams(filled)}`;
}

export async function getPage<T>(path: string, page = 1, pageSize = 50): Promise<Page<T>> {
  return asPage(await api<Page<T> | T[]>(withQuery(path, { page: String(page), page_size: String(pageSize) })));
}

/** Every row, for a list to choose from. */
export async function getAll<T>(path: string): Promise<T[]> {
  const rows: T[] = [];
  for (let page: number | null | undefined = 1; page; ) {
    const got: Page<T> = await getPage<T>(path, page, 200);
    rows.push(...got.items);
    page = got.next_page;
  }
  return rows;
}

export type Paged<T> = {
  data: Page<T> | null;
  loading: boolean;
  error: string | null;
  reload: () => Promise<void>;
  setPage: (page: number) => void;
};

/** One page of a list with filters. Typing waits a moment before it searches,
 *  and an answer that comes after a newer one is dropped. */
export function usePaged<T>(path: string | null, filters: Record<string, string>): Paged<T> {
  const wanted = path === null ? null : withQuery(path, filters);
  const [shown, setShown] = useState({ url: wanted, page: 1 });
  const [data, setData] = useState<Page<T> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const asked = useRef(0);

  useEffect(() => {
    if (wanted === shown.url) return;
    const timer = setTimeout(() => setShown({ url: wanted, page: 1 }), 250);
    return () => clearTimeout(timer);
  }, [wanted, shown.url]);

  const reload = useCallback(async () => {
    const mine = ++asked.current;
    if (shown.url === null) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      let got = await getPage<T>(shown.url, shown.page);
      // The last row of the last page is gone.
      if (!got.items.length && shown.page > 1) got = await getPage<T>(shown.url, Math.max(1, Math.ceil(got.total / got.page_size)));
      if (mine !== asked.current) return;
      setData(got);
      setError(null);
    } catch (err) {
      if (mine === asked.current) setError(err instanceof Error ? err.message : tr("ui.couldNotLoadData"));
    } finally {
      if (mine === asked.current) setLoading(false);
    }
  }, [shown]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const setPage = useCallback((page: number) => setShown((s) => ({ ...s, page })), []);
  return { data, loading, error, reload, setPage };
}
