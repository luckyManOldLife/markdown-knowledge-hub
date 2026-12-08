import { NextRequest, NextResponse } from "next/server";
import { forwardedIdentityHeaders } from "../../../../lib/api-proxy";
import { encodeRoutePath } from "../../../../lib/note-path";

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";

type RouteContext = {
  params: Promise<{ path: string[] }>;
};

export async function GET(
  _request: NextRequest,
  context: RouteContext,
): Promise<NextResponse> {
  const params = await context.params;
  const response = await fetch(
    apiBaseUrl + "/api/notes/" + encodeRoutePath(params.path),
    { cache: "no-store" },
  );
  const body = await response.json();
  return NextResponse.json(body, { status: response.status });
}

export async function PUT(
  request: NextRequest,
  context: RouteContext,
): Promise<NextResponse> {
  const params = await context.params;
  const headers = forwardedIdentityHeaders(request);
  headers.set("Content-Type", "application/json");
  headers.set("If-Match", request.headers.get("if-match") ?? "");
  const response = await fetch(
    apiBaseUrl + "/api/notes/" + encodeRoutePath(params.path),
    {
      method: "PUT",
      headers,
      body: await request.text(),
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
}

export async function DELETE(
  request: NextRequest,
  context: RouteContext,
): Promise<NextResponse> {
  const params = await context.params;
  const headers = forwardedIdentityHeaders(request);
  headers.set("If-Match", request.headers.get("if-match") ?? "");
  const response = await fetch(
    apiBaseUrl + "/api/notes/" + encodeRoutePath(params.path),
    {
      method: "DELETE",
      headers,
      cache: "no-store",
    },
  );
  const body = await response.text();
  return new NextResponse(body, {
    status: response.status,
    headers: {
      "Content-Type": response.headers.get("content-type") ?? "application/json",
    },
  });
}
