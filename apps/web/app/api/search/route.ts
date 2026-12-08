import { NextRequest, NextResponse } from "next/server";
import { proxyKnowledgeApi } from "../../../lib/api-proxy";

export async function POST(request: NextRequest): Promise<NextResponse> {
  return proxyKnowledgeApi("/api/search", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: await request.text(),
  }, request);
}
