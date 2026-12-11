// OpenNext config for Cloudflare. The app renders on the client and uses no
// ISR/revalidation, so no incremental cache (R2/KV) is configured.
import { defineCloudflareConfig } from "@opennextjs/cloudflare";

export default defineCloudflareConfig({});
