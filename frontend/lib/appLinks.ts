/**
 * The two files that let phones open links from emails in the app (US-69).
 * Both name the app and its signature, which are public. Without the settings
 * the files do not exist and links open the website, as before.
 *
 * ANDROID_APP_FINGERPRINTS: SHA-256 fingerprints of the signing keys, with
 * commas (Play's own key and, for test builds, the upload key).
 * IOS_APP_ID: the Apple team id and the app id, `ABCDE12345.com.masterminds.app`.
 *
 * Keep the paths the same as in mobile/lib/features/auth/links.dart.
 */
const ANDROID_PACKAGE = "com.masterminds.app";
export const APP_PATHS = ["/login", "/reset-password", "/invite", "/student", "/admin/questions", "/admin/exams/*"];

type Settings = Record<string, string | undefined>;

export function assetLinks(env: Settings): object | null {
  const prints = (env.ANDROID_APP_FINGERPRINTS ?? "")
    .split(",")
    .map((p) => p.trim().toUpperCase())
    .filter((p) => /^([0-9A-F]{2}:){31}[0-9A-F]{2}$/.test(p));
  if (!prints.length) return null;
  return [
    {
      relation: ["delegate_permission/common.handle_all_urls"],
      target: { namespace: "android_app", package_name: ANDROID_PACKAGE, sha256_cert_fingerprints: prints },
    },
  ];
}

export function appleAppSiteAssociation(env: Settings): object | null {
  const id = (env.IOS_APP_ID ?? "").trim();
  if (!/^[A-Z0-9]{10}\.[A-Za-z0-9.-]+$/.test(id)) return null;
  return {
    applinks: {
      details: [
        {
          appIDs: [id],
          // Two parts after /admin/exams/ (edit, new pages) stay on the website.
          components: [{ "/": "/admin/exams/*/*", exclude: true }, ...APP_PATHS.map((path) => ({ "/": path }))],
        },
      ],
    },
  };
}

export function linkFile(body: object | null): Response {
  if (!body) return new Response("Not found", { status: 404 });
  return Response.json(body, { headers: { "Cache-Control": "public, max-age=3600" } });
}
