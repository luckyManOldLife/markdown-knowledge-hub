import { NextRequest, NextResponse } from "next/server";
import { forwardedIdentityHeaders } from "../../../lib/api-proxy";
import { encodeNotePath } from "../../../lib/note-path";

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";

function requireQueryParam(request: NextRequest, name: string): string {
  const value = request.nextUrl.searchParams.get(name);
  if (!value) {
    throw new Error(name + " is required");
  }
  return value;
}

export async function GET(request: NextRequest): Promise<NextResponse> {
  try {
    const path = requireQueryParam(request, "path");
    const revisionId = request.nextUrl.searchParams.get("revision");
    const apiPath =
      "/api/notes/" +
      encodeNotePath(path) +
      "/history" +
      (revisionId ? "/" + encodeURIComponent(revisionId) : "");
    const response = await fetch(apiBaseUrl + apiPath, { cache: "no-store" });
    const body = await response.text();
    return new NextResponse(body, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
      },
    });
  } catch {
    return NextResponse.json({ detail: "Invalid history request" }, { status: 400 });
  }
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  try {
    const path = requireQueryParam(request, "path");
    const revisionId = requireQueryParam(request, "revision");
    const headers = forwardedIdentityHeaders(request);
    headers.set("If-Match", request.headers.get("if-match") ?? "");
    const response = await fetch(
      apiBaseUrl +
        "/api/notes/" +
        encodeNotePath(path) +
        "/history/" +
        encodeURIComponent(revisionId) +
        "/restore",
      {
        method: "POST",
        headers,
        cache: "no-store",
      },
    );
    const body = await response.text();
    return new NextResponse(body, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
        ...(response.headers.get("etag")
          ? { ETag: response.headers.get("etag") as string }
          : {}),
      },
    });
  } catch {
    return NextResponse.json({ detail: "Invalid history request" }, { status: 400 });
  }
}
