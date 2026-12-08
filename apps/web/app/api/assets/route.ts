import { NextRequest, NextResponse } from "next/server";
import { proxyKnowledgeApi } from "../../../lib/api-proxy";

export async function GET(request: NextRequest): Promise<NextResponse> {
  const path = request.nextUrl.searchParams.get("path");
  if (!path) {
    return NextResponse.json({ detail: "Asset path is required" }, { status: 400 });
  }
  return proxyKnowledgeApi("/api/assets?path=" + encodeURIComponent(path));
}
