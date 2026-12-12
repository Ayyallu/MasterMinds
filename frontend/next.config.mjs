/**
 * Browser security headers for every page (US-06).
 *
 * The browser talks only to this origin: API calls go through the same-origin
 * /api proxy, so connect-src stays 'self'. Next.js App Router streams its data
 * in inline <script> tags, so scripts need 'unsafe-inline' unless every page is
 * rendered per request with a nonce; framing, plugins, base-tag hijacking and
 * cross-site form posts are still blocked. KaTeX needs inline styles.
 */
const isDev = process.env.NODE_ENV !== "production";

// Only needed if the app is pointed straight at an API on another origin.
const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL || "/api";
const apiOrigin = /^https?:\/\//.test(apiBase) ? new URL(apiBase).origin : "";

const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${apiOrigin ? ` ${apiOrigin}` : ""}${isDev ? " ws:" : ""}`,
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  ...(isDev ? [] : ["upgrade-insecure-requests"]),
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: csp },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  ...(isDev ? [] : [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }]),
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Produce a minimal standalone server bundle for container images.
  output: "standalone",
  poweredByHeader: false,
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
