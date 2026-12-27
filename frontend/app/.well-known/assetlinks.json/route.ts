import { assetLinks, linkFile } from "@/lib/appLinks";

// Read at runtime, like the proxy settings.
export const dynamic = "force-dynamic";

export function GET(): Response {
  return linkFile(assetLinks(process.env));
}
