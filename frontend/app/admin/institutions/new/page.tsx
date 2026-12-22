"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, apiUpload } from "@/lib/api";
import { useMe } from "@/components/SessionProvider";
import { Icon } from "@/components/icons";
import {
  InstitutionForm,
  emptyInstitutionForm,
  institutionBody,
  validateLogo,
  type InstitutionProfile,
} from "@/components/Institution";
import { Alert, Button, Card, PageHeader, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

type CreateResult = {
  institution: InstitutionProfile;
  admin_email: string;
  admin_temp_password?: string;
  admin_setup_email_sent?: boolean;
};

export default function NewInstitutionPage() {
  const me = useMe();
  const toast = useToast();
  const [values, setValues] = useState(emptyInstitutionForm);
  const [logo, setLogo] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CreateResult | null>(null);
  const [logoWarning, setLogoWarning] = useState<string | null>(null);

  useEffect(() => {
    if (!logo) {
      setPreview(null);
      return;
    }
    const url = URL.createObjectURL(logo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [logo]);

  if (!me.is_super_admin) {
    return (
      <>
        <PageHeader title={tr("adminInstitutionsNew.newInstitution")} />
        <Alert tone="error">{tr("adminInstitutionsNew.onlyASuperAdminCan")}</Alert>
      </>
    );
  }

  function pickLogo(f: File) {
    const problem = validateLogo(f);
    if (problem) {
      toast.push(problem, "error");
      return;
    }
    setLogo(f);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setLogoWarning(null);
    try {
      const res = await api<CreateResult>("/admin/institutions", { method: "POST", body: institutionBody(values, "create") });
      if (logo) {
        try {
          const form = new FormData();
          form.append("file", logo);
          await apiUpload(`/institutions/${res.institution.id}/logo`, form);
        } catch (err) {
          setLogoWarning(err instanceof Error ? err.message : tr("adminInstitutionsNew.logoUploadFailed"));
        }
      }
      setCreated(res);
      toast.push(tr("adminInstitutionsNew.created", { name: res.institution.name }), "success");
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminInstitutionsNew.couldNotCreateInstitution"));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      setBusy(false);
    }
  }

  if (created) {
    const inst = created.institution;
    return (
      <>
        <PageHeader title={tr("adminInstitutionsNew.institutionCreated")} subtitle={tr("adminInstitutionsNew.isActiveAndReadyTo", { name: inst.name })} />
        <Card className="stack gap-4" style={{ maxWidth: 640 }}>
          <Alert tone="success">
            <strong>{inst.name}</strong>{" "}{tr("adminInstitutionsNew.hasBeenCreatedAndIts", { code: inst.code })}
          </Alert>
          {logoWarning && <Alert tone="warning">{tr("adminInstitutionsNew.theInstitutionWasCreatedBut", { logoWarning })}</Alert>}
          <div className="stack gap-2 text-sm">
            <div>
              <span className="muted">{tr("adminInstitutionsNew.studentSignInCode")}</span> <span className="mono strong">{inst.code}</span>
            </div>
            <div>
              <span className="muted">{tr("adminInstitutionsNew.adminSignInEmail")}</span> <span className="mono">{created.admin_email}</span>
            </div>
            {created.admin_temp_password && (
              <div>
                <span className="muted">{tr("adminInstitutionsNew.temporaryPasswordShownOnce")}</span>{" "}
                <span className="mono strong">{created.admin_temp_password}</span>
              </div>
            )}
          </div>
          {created.admin_setup_email_sent ? (
            <Alert tone="info">
              {tr("adminInstitutionsNew.weEmailedALinkTo", { admin_email: created.admin_email })}
            </Alert>
          ) : (
            created.admin_temp_password && (
              <p className="muted text-sm">{tr("adminInstitutionsNew.shareTheAdminCredentialsSecurely")}</p>
            )
          )}
          <div className="row gap-3 wrap">
            <Link href={`/admin/institutions/${inst.id}`} className="btn btn-primary">
              {tr("adminInstitutionsNew.viewInstitution")}
            </Link>
            <Button
              variant="secondary"
              onClick={() => {
                setCreated(null);
                setValues(emptyInstitutionForm());
                setLogo(null);
              }}
            >
              {tr("adminInstitutionsNew.createAnother")}
            </Button>
            <Link href="/admin/institutions" className="btn btn-ghost">
              {tr("adminInstitutionsNew.backToList")}
            </Link>
          </div>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={tr("adminInstitutionsNew.newInstitution")}
        subtitle={tr("adminInstitutionsNew.enterTheCollegeOrUniversitys")}
        actions={
          <Link href="/admin/institutions" className="btn btn-secondary">
            <Icon.ChevronLeft size={16} />{" "}{tr("adminInstitutionsNew.allInstitutions")}
          </Link>
        }
      />
      <form onSubmit={submit}>
        <Card className="stack gap-6">
          {error && <Alert tone="error">{error}</Alert>}
          <InstitutionForm
            mode="create"
            values={values}
            onChange={setValues}
            logoPreview={preview}
            onLogoPick={pickLogo}
            onLogoClear={() => setLogo(null)}
          />
          <div className="row gap-3" style={{ justifyContent: "flex-end" }}>
            <Link href="/admin/institutions" className="btn btn-ghost">
              {tr("adminInstitutionsNew.cancel")}
            </Link>
            <Button type="submit" loading={busy} icon={<Icon.Check size={16} />}>
              {tr("adminInstitutionsNew.createInstitution")}
            </Button>
          </div>
        </Card>
      </form>
    </>
  );
}
