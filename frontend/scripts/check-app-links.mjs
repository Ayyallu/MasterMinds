// US-69: the files that let phones open email links in the app, and that the
// website, the Android app and the app's own list agree on the paths.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const js = ts.transpileModule(read("../lib/appLinks.ts"), { compilerOptions: { module: "ESNext", target: "ES2022" } });
const links = await import(`data:text/javascript,${encodeURIComponent(js.outputText)}`);

const print = Array(32).fill("ab").join(":");
assert.equal(links.assetLinks({}), null);
assert.equal(links.assetLinks({ ANDROID_APP_FINGERPRINTS: "not a fingerprint" }), null);
const [android] = links.assetLinks({ ANDROID_APP_FINGERPRINTS: ` ${print},` });
assert.deepEqual(android.target.sha256_cert_fingerprints, [print.toUpperCase()]);
assert.equal(android.target.package_name, "com.masterminds.app");

assert.equal(links.appleAppSiteAssociation({ IOS_APP_ID: "com.masterminds.app" }), null);
const apple = links.appleAppSiteAssociation({ IOS_APP_ID: "ABCDE12345.com.masterminds.app" });
assert.deepEqual(apple.applinks.details[0].appIDs, ["ABCDE12345.com.masterminds.app"]);

assert.equal(links.linkFile(null).status, 404);
assert.match(links.linkFile([]).headers.get("content-type"), /^application\/json/);

const manifest = read("../../mobile/android/app/src/main/AndroidManifest.xml");
const paths = [...manifest.matchAll(/android:path(?:Pattern)?="([^"]+)"/g)].map((m) => m[1].replace(".*", "*"));
assert.deepEqual(paths.sort(), [...links.APP_PATHS].sort());
console.log("App links are consistent.");
