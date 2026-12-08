import { NextRequest, NextResponse } from "next/server";
import { forwardedIdentityHeaders } from "../../../lib/api-proxy";

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";

export async function GET(): Promise<NextResponse> {
  try {
    const response = await fetch(apiBaseUrl + "/api/trash", { cache: "no-store" });
    const body = await response.text();
    return new NextResponse(body, {
      status: response.status,
      headers: {
        "Content-Type": response.headers.get("content-type") ?? "application/json",
      },
    });
  } catch {
    return NextResponse.json(
      { detail: "Knowledge API is unavailable" },
      { status: 502 },
    );
  }
}

export async function POST(request: NextRequest): Promise<NextResponse> {
  const trashId = request.nextUrl.searchParams.get("trash_id");
  if (!trashId) {
    return NextResponse.json({ detail: "trash_id is required" }, { status: 400 });
  }
  try {
    const response = await fetch(
      apiBaseUrl + "/api/trash/" + encodeURIComponent(trashId) + "/restore",
      {
        method: "POST",
        headers: forwardedIdentityHeaders(request),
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
    return NextResponse.json(
      { detail: "Knowledge API is unavailable" },
      { status: 502 },
    );
  }
}
