import assert from "node:assert/strict";
import test from "node:test";

import { proxyKnowledgeApi } from "../lib/api-proxy.ts";

test("API proxy preserves upstream status and content type", async (context) => {
  const originalFetch = globalThis.fetch;
  context.after(() => {
    globalThis.fetch = originalFetch;
  });
  globalThis.fetch = async () =>
    new Response('{"ready":true}', {
      status: 202,
      headers: { "Content-Type": "application/json" },
    });

  const response = await proxyKnowledgeApi("/api/index/status");

  assert.equal(response.status, 202);
  assert.equal(response.headers.get("content-type"), "application/json");
  assert.equal(await response.text(), '{"ready":true}');
});

test("API proxy maps network failures to a stable response", async (context) => {
  const originalFetch = globalThis.fetch;
  context.after(() => {
    globalThis.fetch = originalFetch;
  });
  globalThis.fetch = async () => {
    throw new TypeError("private upstream URL");
  };

  const response = await proxyKnowledgeApi("/api/search");

  assert.equal(response.status, 502);
  assert.deepEqual(await response.json(), { detail: "Knowledge API is unavailable" });
});

test("API proxy forwards trusted identity header and upstream etag", async (context) => {
  const originalFetch = globalThis.fetch;
  context.after(() => {
    globalThis.fetch = originalFetch;
  });
  let forwardedActor: string | null = null;
  globalThis.fetch = async (_input, init) => {
    forwardedActor = new Headers(init?.headers).get("X-Forwarded-User");
    return new Response('{"path":"note.md"}', {
      status: 200,
      headers: {
        "Content-Type": "application/json",
        ETag: '"abc"',
      },
    });
  };

  const response = await proxyKnowledgeApi(
    "/api/notes/note.md",
    { method: "PUT" },
    new Request("http://localhost/api/notes/note.md", {
      headers: { "X-Forwarded-User": "alice@example.com" },
    }),
  );

  assert.equal(forwardedActor, "alice@example.com");
  assert.equal(response.headers.get("etag"), '"abc"');
});
