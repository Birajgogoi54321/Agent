import { NextRequest, NextResponse } from "next/server";

const backendUrl = process.env.AGENT_OS_API_URL ?? "http://127.0.0.1:8000";
const backendOrigin = process.env.AGENT_OS_BACKEND_WEB_ORIGIN ?? "http://localhost:3000";

function allowedFrontendOrigins(request: NextRequest): Set<string> {
  const configured = process.env.AGENT_OS_ALLOWED_FRONTEND_ORIGINS
    ?.split(",")
    .map((origin) => origin.trim())
    .filter(Boolean) ?? [];
  const allowed = new Set([...configured, requestOrigin(request)]);
  const codespace = process.env.CODESPACE_NAME;
  const forwardingDomain = process.env.GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN;
  if (codespace && forwardingDomain) {
    allowed.add(`https://${codespace}-3000.${forwardingDomain}`);
  }
  return allowed;
}

function requestOrigin(request: NextRequest): string {
  const forwardedHost = request.headers.get("x-forwarded-host")?.split(",")[0].trim();
  const host = forwardedHost || request.headers.get("host") || request.nextUrl.host;
  const forwardedProtocol = request.headers.get("x-forwarded-proto")?.split(",")[0].trim();
  const protocol = forwardedProtocol || request.nextUrl.protocol.replace(":", "");
  return `${protocol}://${host}`;
}

async function proxy(request: NextRequest): Promise<Response> {
  const origin = request.headers.get("origin");
  if (origin) {
    let parsedOrigin: string;
    try {
      parsedOrigin = new URL(origin).origin;
    } catch {
      return NextResponse.json({ detail: "Request origin is not allowed." }, { status: 403 });
    }
    if (!allowedFrontendOrigins(request).has(parsedOrigin)) {
      return NextResponse.json({ detail: "Request origin is not allowed." }, { status: 403 });
    }
  }

  const destination = new URL(
    `${request.nextUrl.pathname}${request.nextUrl.search}`,
    backendUrl,
  );
  const headers = new Headers(request.headers);
  headers.delete("host");
  if (origin) headers.set("origin", backendOrigin);

  const body = ["GET", "HEAD"].includes(request.method)
    ? undefined
    : await request.arrayBuffer();

  try {
    const upstream = await fetch(destination, {
      method: request.method,
      headers,
      body: body?.byteLength ? body : undefined,
      cache: "no-store",
      redirect: "manual",
    });
    const responseHeaders = new Headers(upstream.headers);
    responseHeaders.delete("content-encoding");
    responseHeaders.delete("content-length");
    responseHeaders.delete("transfer-encoding");
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json(
      { detail: "Backend service is unavailable. Check the FastAPI server." },
      { status: 502 },
    );
  }
}

export const dynamic = "force-dynamic";
export const runtime = "nodejs";
export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const OPTIONS = proxy;
