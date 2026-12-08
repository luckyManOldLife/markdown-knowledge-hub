import { NextResponse } from "next/server";
import { proxyKnowledgeApi } from "../../../../../lib/api-proxy";

export async function GET(): Promise<NextResponse> {
  return proxyKnowledgeApi("/api/ai/models/status");
}
