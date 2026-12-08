import assert from "node:assert/strict";
import test from "node:test";

import {
  decodeRoutePath,
  encodeNotePath,
  encodeRoutePath,
} from "../lib/note-path.ts";

test("note paths preserve folders and encode each route segment", () => {
  assert.equal(
    encodeNotePath("同步/手机 配置.md"),
    "%E5%90%8C%E6%AD%A5/%E6%89%8B%E6%9C%BA%20%E9%85%8D%E7%BD%AE.md",
  );
  assert.equal(decodeRoutePath(["%E5%90%8C%E6%AD%A5", "mobile.md"]), "同步/mobile.md");
  assert.equal(encodeRoutePath(["%E5%90%8C%E6%AD%A5", "a b.md"]), "%E5%90%8C%E6%AD%A5/a%20b.md");
});

test("malformed route escapes remain stable", () => {
  assert.equal(decodeRoutePath(["bad%escape.md"]), "bad%escape.md");
});
