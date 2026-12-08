import assert from "node:assert/strict";
import test from "node:test";

import {
  degradedLabels,
  errorDetail,
  formatIndexTime,
} from "../lib/assistant-state.ts";

test("assistant state exposes stable degraded labels", () => {
  assert.equal(degradedLabels.embedding_unavailable, "向量检索暂时不可用");
  assert.equal(degradedLabels.rerank_unavailable, "智能重排暂时不可用");
  assert.equal(formatIndexTime(null), "尚未完成索引");
});

test("assistant errors prefer sanitized API details and stable fallbacks", async () => {
  assert.equal(
    await errorDetail(new Response('{"detail":"Knowledge index is not ready"}', { status: 503 })),
    "Knowledge index is not ready",
  );
  assert.equal(
    await errorDetail(new Response("not-json", { status: 429 })),
    "当前已有问答在运行，请稍后重试。",
  );
  assert.equal(
    await errorDetail(new Response("not-json", { status: 502 })),
    "AI 服务暂时不可用。",
  );
});
