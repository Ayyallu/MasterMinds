"use client";

/* US-130: one certificate of the signed-in student, with its PDF. */
import { useState } from "react";
import { type Certificate, downloadCertificate } from "@/lib/certificate";
import { certificateDate } from "@/lib/certificateDate";
import { useT } from "@/lib/i18n";
import { Icon } from "./icons";
import { Badge, Button, useToast } from "./ui";

export function CertificateDetails({ certificate }: { certificate: Certificate }) {
  const { t, lang } = useT();
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  if (certificate.status !== "valid") {
    return (
      <div className="stack gap-2">
        <div><Badge tone="danger">{t("certificate.notValid")}</Badge></div>
        <span className="muted text-sm break-any">
          {certificate.status === "withdrawn" ? t("certificate.withdrawn", { reason: certificate.reason ?? "" }) : t("certificate.score")}
        </span>
      </div>
    );
  }

  async function download() {
    if (certificate.status !== "valid") return;
    setBusy(true);
    try {
      await downloadCertificate(certificate, lang);
    } catch {
      toast.push(t("certificate.failed"), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack gap-3">
      <span className="muted text-sm">
        {t("certificate.issued", { date: certificateDate(certificate.issued_on, lang) })}
        <br />
        {t("certificate.number")}: <bdi className="mono">{certificate.number}</bdi>
      </span>
      <div className="row gap-2 wrap">
        <Button size="sm" icon={<Icon.Upload size={16} style={{ transform: "rotate(180deg)" }} />} loading={busy} onClick={() => void download()} aria-label={t("certificate.downloadAria", { skill: certificate.skill })}>
          {t("certificate.download")}
        </Button>
        <a className="btn btn-secondary btn-sm" href={`/certificate?number=${certificate.number}`} target="_blank" rel="noreferrer">
          {t("certificate.checkPage")}
        </a>
      </div>
    </div>
  );
}
