import { appleAppSiteAssociation, linkFile } from "@/lib/appLinks";

export const dynamic = "force-dynamic";

export function GET(): Response {
  return linkFile(appleAppSiteAssociation(process.env));
}
