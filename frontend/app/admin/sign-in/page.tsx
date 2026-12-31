"use client";

/* US-53: the College Admin turns on signing in with Google or Microsoft. */
import { useState } from "react";
import { api } from "@/lib/api";
import { SSO_NAMES, type SsoProvider } from "@/lib/sso";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, CardHeader, Field, Input, LoadingState, PageHeader, useAsync, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

type Setting = { available: boolean; domains: string[]; tenant_id: string | null };
type Settings = Record<SsoProvider, Setting>;

export default function SignInSettingsPage() {
  const me = useMe();
  const url = `/institutions/${me.active_institution_id}/sso`;
  const isAdmin = me.roles.includes("institution_admin");
  const settings = useAsync<Settings | null>(async () => (isAdmin ? api<Settings>(url) : null), [url, isAdmin]);

  if (!isAdmin) return <Alert tone="error">{tr("aiMarking.adminsOnly")}</Alert>;
  if (settings.error) return <Alert tone="error">{settings.error}</Alert>;
  if (!settings.data) return <LoadingState />;
  return (
    <>
      <PageHeader title={tr("ssoAdmin.title")} subtitle={tr("ssoAdmin.subtitle")} />
      <div className="stack gap-6" style={{ maxWidth: 720 }}>
        <Card>
          <ul className="stack gap-2" style={{ margin: 0, paddingInlineStart: "var(--s-5)", lineHeight: 1.6 }}>
            <li>{tr("ssoAdmin.pointExisting")}</li>
            <li>{tr("ssoAdmin.pointEmail")}</li>
            <li>{tr("ssoAdmin.pointPassword")}</li>
          </ul>
        </Card>
        {(Object.keys(SSO_NAMES) as SsoProvider[]).map((p) => (
          <ProviderCard key={p} provider={p} url={`${url}/${p}`} setting={settings.data![p]} onSaved={settings.reload} />
        ))}
      </div>
    </>
  );
}

function ProviderCard({ provider, url, setting, onSaved }: {
  provider: SsoProvider; url: string; setting: Setting; onSaved: () => Promise<void>;
}) {
  const toast = useToast();
  const name = SSO_NAMES[provider];
  const on = setting.domains.length > 0;
  const [domains, setDomains] = useState(setting.domains.join(", "));
  const [tenant, setTenant] = useState(setting.tenant_id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(list: string[]) {
    setBusy(true);
    setError(null);
    try {
      await api(url, { method: "PUT", body: { domains: list, ...(provider === "microsoft" ? { tenant_id: tenant.trim() || null } : {}) } });
      toast.push(tr(list.length ? "ssoAdmin.saved" : "ssoAdmin.turnedOff", { name }), "success");
      if (!list.length) {
        setDomains("");
        setTenant("");
      }
      await onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("aiMarking.failed"));
    } finally {
      setBusy(false);
    }
  }

  const typed = domains.split(/[\s,;]+/).filter(Boolean);
  return (
    <Card pad={false} data-testid={`sso-${provider}`}>
      <CardHeader title={name} action={<Badge tone={on ? "success" : "neutral"} dot>{tr(on ? "aiMarking.on" : "aiMarking.off")}</Badge>} />
      <form
        className="card-pad stack gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void save(typed);
        }}
      >
        {!setting.available && <Alert tone="info">{tr("ssoAdmin.notAvailable", { name })}</Alert>}
        <Field label={tr("ssoAdmin.domains", { name })} hint={tr("ssoAdmin.domainsHint")}>
          <Input value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="abc.edu.in" autoCapitalize="none"
            spellCheck={false} aria-label={tr("ssoAdmin.domains", { name })} disabled={!setting.available} />
        </Field>
        {provider === "microsoft" && (
          <Field label={tr("ssoAdmin.tenant")} hint={tr("ssoAdmin.tenantHint")}>
            <Input value={tenant} onChange={(e) => setTenant(e.target.value)} className="mono" autoCapitalize="none"
              spellCheck={false} aria-label={tr("ssoAdmin.tenant")} disabled={!setting.available} />
          </Field>
        )}
        {error && <Alert tone="error">{error}</Alert>}
        <div className="row gap-2">
          <Button type="submit" loading={busy} disabled={!setting.available || !typed.length}>
            {tr(on ? "ssoAdmin.save" : "aiMarking.turnOn")}
          </Button>
          {on && (
            <Button type="button" variant="secondary" disabled={busy} onClick={() => void save([])}>
              {tr("aiMarking.turnOff")}
            </Button>
          )}
        </div>
      </form>
    </Card>
  );
}
