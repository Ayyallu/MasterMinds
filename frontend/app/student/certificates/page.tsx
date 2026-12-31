"use client";

import { api } from "@/lib/api";
import type { Certificate } from "@/lib/certificate";
import { useT } from "@/lib/i18n";
import { CertificateDetails } from "@/components/CertificateDetails";
import { Icon } from "@/components/icons";
import { StudentPage } from "@/components/StudentPage";
import { AsyncView, Card, EmptyState, useAsync } from "@/components/ui";

/** US-130: every certificate of the student in the open college, newest first. */
export default function CertificatesPage() {
  const { t } = useT();
  return (
    <StudentPage title={t("certificate.title")} subtitle={t("certificate.subtitle")}>
      {(institutionId) => <Certificates institutionId={institutionId} />}
    </StudentPage>
  );
}

function Certificates({ institutionId }: { institutionId: number }) {
  const { t } = useT();
  const state = useAsync<{ certificates: Certificate[] }>(() => api(`/student/certificates?institution_id=${institutionId}`), [institutionId]);
  return (
    <AsyncView state={state}>
      {({ certificates }) =>
        certificates.length === 0 ? (
          <Card>
            <EmptyState icon={<Icon.GraduationCap size={24} />} title={t("certificate.none")}>{t("certificate.noneBody")}</EmptyState>
          </Card>
        ) : (
          <div className="stack gap-4">
            {certificates.map((c) => (
              <Card key={c.id} className="stack gap-3">
                <div className="stack" style={{ minWidth: 0 }}>
                  <h2 className="card-title break-any" style={{ margin: 0 }}>{c.skill}</h2>
                  {c.exam_title !== c.skill && <span className="muted text-sm break-any">{c.exam_title}</span>}
                </div>
                <CertificateDetails certificate={c} />
              </Card>
            ))}
          </div>
        )
      }
    </AsyncView>
  );
}
