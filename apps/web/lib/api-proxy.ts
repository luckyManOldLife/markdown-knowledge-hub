import { NextResponse } from "next/server.js";

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";
const trustedIdentityHeader =
  process.env.KNOWLEDGE_TRUSTED_IDENTITY_HEADER ?? "X-Forwarded-User";

export function forwardedIdentityHeaders(request: Request): Headers {
  const headers = new Headers();
  const actor = request.headers.get(trustedIdentityHeader);
  if (actor) {
    headers.set(trustedIdentityHeader, actor);
  }
  return headers;
}

export async function proxyKnowledgeApi(
  path: string,
  init?: RequestInit,
  request?: Request,
): Promise<NextResponse> {
  try {
    const headers = new Headers(init?.headers);
    if (request) {
      for (const [name, value] of forwardedIdentityHeaders(request)) {
        headers.set(name, value);
      }
    }
    const response = await fetch(apiBaseUrl + path, {
      ...init,
      headers,
      cache: "no-store",
    });
    const body = await response.text();
    const responseHeaders = new Headers({
      "Content-Type":
        response.headers.get("content-type") ?? "application/json",
    });
    const etag = response.headers.get("etag");
    if (etag) {
      responseHeaders.set("ETag", etag);
    }
    return new NextResponse(body, {
      status: response.status,
      headers: responseHeaders,
    });
  } catch {
    return NextResponse.json(
      { detail: "Knowledge API is unavailable" },
      { status: 502 },
    );
  }
}
