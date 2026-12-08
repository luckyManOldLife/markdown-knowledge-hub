import type { DegradedReason } from "./api";

export const degradedLabels: Record<DegradedReason, string> = {
  embedding_unavailable: "向量检索暂时不可用",
  rerank_unavailable: "智能重排暂时不可用",
  index_not_ready: "笔记索引尚未就绪",
};

export function formatIndexTime(value: string | null): string {
  if (!value) return "尚未完成索引";
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export async function errorDetail(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown };
    if (typeof payload.detail === "string") return payload.detail;
  } catch {
    // Use the stable status mapping below.
  }
  if (response.status === 429) return "当前已有问答在运行，请稍后重试。";
  if (response.status === 503) return "笔记索引尚未就绪。";
  if (response.status === 502) return "AI 服务暂时不可用。";
  return "问答请求失败，请稍后重试。";
}
