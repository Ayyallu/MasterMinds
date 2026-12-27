/**
 * Same-origin proxy to the FastAPI backend (US-06).
 *
 * The browser only ever talks to this origin, so the httpOnly refresh cookie
 * the API sets is first-party (SameSite=Strict) even though the API is hosted
 * on another site. API_PROXY_TARGET is read at runtime (server only).
 */
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const TARGET = (process.env.API_PROXY_TARGET ?? "http://localhost:8000").replace(/\/+$/, "");
const PROXY_SECRET = process.env.API_PROXY_SECRET ?? "";
const REFRESH_COOKIE = "mm_refresh";

// Request headers worth forwarding; everything else (cookies from other
// apps, hop-by-hop headers, client-supplied forwarding claims) is dropped.
const FORWARD_REQUEST = ["accept", "authorization", "content-type", "x-refresh-cookie", "if-none-match", "user-agent"];
// Response headers the backend controls that the browser should see.
const DROP_RESPONSE = new Set(["content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive"]);

function clientIp(req: NextRequest): string {
  return (
    req.headers.get("cf-connecting-ip") ??
    req.headers.get("x-real-ip") ??
    req.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ??
    ""
  );
}

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }): Promise<Response> {
  const { path } = await ctx.params;
  // Re-encode each segment so the request can never escape the target origin.
  const upstream = new URL(`${TARGET}/${path.map(encodeURIComponent).join("/")}`);
  upstream.search = req.nextUrl.search;

  const headers = new Headers();
  for (const name of FORWARD_REQUEST) {
    const value = req.headers.get(name);
    if (value) headers.set(name, value);
  }
  const refresh = req.cookies.get(REFRESH_COOKIE)?.value;
  if (refresh) headers.set("cookie", `${REFRESH_COOKIE}=${refresh}`);
  const ip = clientIp(req);
  if (ip && PROXY_SECRET) {
    headers.set("x-client-ip", ip);
    headers.set("x-proxy-secret", PROXY_SECRET);
  }

  const hasBody = req.method !== "GET" && req.method !== "HEAD";
  let resp: Response;
  try {
    resp = await fetch(upstream, {
      method: req.method,
      headers,
      body: hasBody ? await req.arrayBuffer() : undefined,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return Response.json({ detail: "The API is not reachable right now." }, { status: 502 });
  }

  const out = new Headers();
  resp.headers.forEach((value, name) => {
    if (!DROP_RESPONSE.has(name) && name !== "set-cookie") out.set(name, value);
  });
  for (const cookie of resp.headers.getSetCookie()) out.append("set-cookie", cookie);
  return new Response(resp.body, { status: resp.status, statusText: resp.statusText, headers: out });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
