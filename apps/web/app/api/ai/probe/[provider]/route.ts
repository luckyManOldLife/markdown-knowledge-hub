import { NextRequest, NextResponse } from "next/server";
import { proxyKnowledgeApi } from "../../../../../lib/api-proxy";

type RouteContext = {
  params: Promise<{ provider: string }>;
};

export async function POST(
  request: NextRequest,
  context: RouteContext,
): Promise<NextResponse> {
  const { provider } = await context.params;
  return proxyKnowledgeApi(
    "/api/ai/probe/" + encodeURIComponent(provider),
    { method: "POST" },
    request,
  );
}
