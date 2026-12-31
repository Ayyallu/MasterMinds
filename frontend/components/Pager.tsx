"use client";

import { Button } from "./ui";
import type { Page } from "@/lib/paging";
import { tr } from "@/lib/i18n";

/** Which rows of how many are shown, with Previous and Next (US-24). */
export function Pager({ page, busy, onPage }: { page: Page<unknown>; busy: boolean; onPage: (page: number) => void }) {
  const from = (page.page - 1) * page.page_size + 1;
  const to = from + page.items.length - 1;
  return (
    <div className="card-pad row gap-3 wrap" style={{ justifyContent: "space-between" }}>
      <span className="muted text-sm" role="status">{tr("paging.rows", { from, to, total: page.total })}</span>
      {page.total > page.page_size && (
        <div className="row gap-2">
          <Button size="sm" variant="secondary" disabled={busy || page.page <= 1} onClick={() => onPage(page.page - 1)}>
            {tr("cohorts.previous")}
          </Button>
          <Button size="sm" variant="secondary" disabled={busy || to >= page.total} onClick={() => onPage(page.page + 1)}>
            {tr("cohorts.next")}
          </Button>
        </div>
      )}
    </div>
  );
}
