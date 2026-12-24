"use client";

import { AiKeys, CollegeOwnKeys } from "@/components/AiKeys";
import { useMe } from "@/components/SessionProvider";
import { Alert, PageHeader } from "@/components/ui";
import { tr } from "@/lib/i18n";

/** US-59: platform AI keys (Super Admin) or the college's own key (College Admin). */
export default function AiKeysPage() {
  const me = useMe();
  if (me.is_super_admin) {
    return (
      <>
        <PageHeader title={tr("aiKeys.title")} subtitle={tr("aiKeys.subtitlePlatform")} />
        <AiKeys base="/admin/ai/keys" college={false}>
          {(state, reload) => <CollegeOwnKeys state={state} reload={reload} />}
        </AiKeys>
      </>
    );
  }
  if (!me.roles.includes("institution_admin")) {
    return <Alert tone="error">{tr("aiKeys.adminsOnly")}</Alert>;
  }
  return (
    <>
      <PageHeader title={tr("aiKeys.title")} subtitle={tr("aiKeys.subtitleCollege")} />
      <AiKeys base={`/institutions/${me.active_institution_id}/ai/keys`} college />
    </>
  );
}
