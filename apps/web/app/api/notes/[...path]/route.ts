import { NextRequest, NextResponse } from "next/server";

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";

type RouteContext = {
  params: Promise<{ path: string[] }>;
};

function upstreamPath(path: string[]): string {
  return path.map((segment) => encodeURIComponent(segment)).join("/");
}

export async function GET(
  _request: NextRequest,
  context: RouteContext,
): Promise<NextResponse> {
  const params = await context.params;
  const response = await fetch(
    apiBaseUrl + "/api/notes/" + upstreamPath(params.path),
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
  const response = await fetch(
    apiBaseUrl + "/api/notes/" + upstreamPath(params.path),
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "If-Match": request.headers.get("if-match") ?? "",
      },
      body: await request.text(),
      cache: "no-store",
    },
  );
  const body = await response.json();
  return NextResponse.json(body, {
    status: response.status,
    headers: response.headers.get("etag")
      ? { ETag: response.headers.get("etag") as string }
      : undefined,
  });
}
