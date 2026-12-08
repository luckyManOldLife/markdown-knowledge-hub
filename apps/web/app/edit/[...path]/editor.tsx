"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import type { PatchResponse } from "../../../lib/api";
import { encodeNotePath } from "../../../lib/note-path";
import MarkdownRenderer from "../../notes/markdown-renderer";

type EditorProps = {
  path: string;
  content: string;
  etag: string;
  notePaths: string[];
  initialPatchInstruction?: string;
};
type EditorMode = "source" | "split" | "preview";
type SaveStatus = "idle" | "saving" | "saved" | "conflict" | "error";

export default function Editor({
  path,
  content: initialContent,
  etag: initialEtag,
  notePaths,
  initialPatchInstruction = "",
}: EditorProps) {
  const router = useRouter();
  const draftKey = useMemo(() => `mkh:draft:${path}`, [path]);
  const [content, setContent] = useState(initialContent);
  const [etag, setEtag] = useState(initialEtag);
  const [savedContent, setSavedContent] = useState(initialContent);
  const [remoteContent, setRemoteContent] = useState<string | null>(null);
  const [patchInstruction, setPatchInstruction] = useState(initialPatchInstruction);
  const [patch, setPatch] = useState<PatchResponse | null>(null);
  const [patchError, setPatchError] = useState("");
  const [patchLoading, setPatchLoading] = useState(false);
  const [mode, setMode] = useState<EditorMode>("split");
  const [status, setStatus] = useState<SaveStatus>("idle");
  const dirty = content !== savedContent;

  useEffect(() => {
    const draft = window.localStorage.getItem(draftKey);
    if (!draft || draft === initialContent) return;
    const timer = window.setTimeout(() => {
      if (window.confirm("发现该笔记的本地草稿，是否恢复？")) setContent(draft);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [draftKey, initialContent]);

  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault(); void save();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  function updateContent(value: string) {
    setContent(value); setStatus("idle"); window.localStorage.setItem(draftKey, value);
  }

  async function save() {
    if (!dirty || status === "saving") return;
    setStatus("saving");
    try {
      const response = await fetch("/api/notes/" + encodeNotePath(path), { method: "PUT", headers: { "Content-Type": "application/json", "If-Match": etag }, body: JSON.stringify({ content }) });
      if (response.status === 409 || response.status === 428) {
        const current = await fetch("/api/notes/" + encodeNotePath(path), { cache: "no-store" });
        if (current.ok) { const document = await current.json(); setRemoteContent(document.content); }
        setStatus("conflict"); return;
      }
      if (!response.ok) throw new Error("Unable to save note");
      const updated = await response.json();
      setEtag(updated.etag); setSavedContent(content); setStatus("saved"); window.localStorage.removeItem(draftKey); router.refresh();
    } catch { setStatus("error"); }
  }

  async function deleteNote() {
    if (dirty) {
      window.alert("请先保存或放弃未保存修改后再删除。");
      return;
    }
    if (!window.confirm("确认将该笔记移入回收站？可以稍后从回收站恢复。")) {
      return;
    }
    setStatus("saving");
    try {
      const response = await fetch("/api/notes/" + encodeNotePath(path), {
        method: "DELETE",
        headers: { "If-Match": etag },
      });
      if (!response.ok) {
        throw new Error("Unable to delete note");
      }
      window.localStorage.removeItem(draftKey);
      router.push("/trash");
      router.refresh();
    } catch {
      setStatus("error");
    }
  }

  async function generatePatch() {
    if (!patchInstruction.trim() || patchLoading || dirty) return;
    setPatchLoading(true);
    setPatchError("");
    setPatch(null);
    try {
      const response = await fetch("/api/ai/patch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path, instruction: patchInstruction }),
      });
      if (!response.ok) {
        throw new Error("AI Patch 生成失败（HTTP " + response.status + "）");
      }
      const result = (await response.json()) as PatchResponse;
      if (result.base_etag !== etag) {
        throw new Error("生成期间笔记已变化，请刷新编辑器后重试。");
      }
      setPatch(result);
    } catch (requestError) {
      setPatchError(
        requestError instanceof Error ? requestError.message : "AI Patch 生成失败。",
      );
    } finally {
      setPatchLoading(false);
    }
  }

  async function applyPatch() {
    if (!patch || patch.base_etag !== etag || dirty || status === "saving") return;
    if (!window.confirm("确认应用此 Patch？应用前的内容会自动写入历史版本。")) {
      return;
    }
    setStatus("saving");
    setPatchError("");
    try {
      const response = await fetch("/api/notes/" + encodeNotePath(path), {
        method: "PUT",
        headers: { "Content-Type": "application/json", "If-Match": patch.base_etag },
        body: JSON.stringify({ content: patch.proposed_content }),
      });
      if (response.status === 409 || response.status === 428) {
        const current = await fetch("/api/notes/" + encodeNotePath(path), { cache: "no-store" });
        if (current.ok) {
          const document = await current.json();
          setRemoteContent(document.content);
        }
        setStatus("conflict");
        setPatchError("笔记在 Patch 审阅期间已变化，未应用候选内容。");
        return;
      }
      if (!response.ok) throw new Error("应用 Patch 失败（HTTP " + response.status + "）");
      const updated = await response.json();
      setContent(updated.content);
      setEtag(updated.etag);
      setSavedContent(updated.content);
      setPatch(null);
      setPatchInstruction("");
      setStatus("saved");
      window.localStorage.removeItem(draftKey);
      router.refresh();
    } catch (requestError) {
      setStatus("error");
      setPatchError(
        requestError instanceof Error ? requestError.message : "应用 Patch 失败。",
      );
    }
  }

  function discardPatch() {
    setPatch(null);
    setPatchError("");
  }

  const patchDiff = patch
    ? (() => {
        const originalLines = savedContent.split("\n");
        const proposedLines = patch.proposed_content.split("\n");
        const maxLines = Math.max(originalLines.length, proposedLines.length);
        const limit = Math.min(maxLines, 400);
        const lines: Array<{ key: string; kind: string; text: string }> = [];
        for (let index = 0; index < limit; index += 1) {
          const before = originalLines[index];
          const after = proposedLines[index];
          if (before === after) {
            lines.push({ key: `${index}-same`, kind: "same", text: "  " + (before ?? "") });
          } else {
            if (before !== undefined) lines.push({ key: `${index}-removed`, kind: "removed", text: "- " + before });
            if (after !== undefined) lines.push({ key: `${index}-added`, kind: "added", text: "+ " + after });
          }
        }
        if (maxLines > limit) {
          lines.push({ key: "truncated", kind: "same", text: `  … 对比截断于 ${limit} 行` });
        }
        return lines;
      })()
    : [];

  return (
    <div className="editor">
      <section className="patch-composer" aria-label="AI Markdown Patch">
        <div>
          <strong>AI Patch 建议</strong>
          <p>AI 只生成候选文档；审阅 Diff 并确认后才会写入，应用前版本会进入历史。</p>
        </div>
        <textarea
          aria-label="Patch 修改要求"
          maxLength={1000}
          onChange={(event) => setPatchInstruction(event.target.value)}
          placeholder="例如：把文末 TODO 整理为按优先级分组的清单"
          rows={2}
          value={patchInstruction}
        />
        <div className="patch-composer-actions">
          <span>{dirty ? "请先保存或放弃当前未保存修改" : `${patchInstruction.length}/1000`}</span>
          <button
            disabled={!patchInstruction.trim() || patchLoading || dirty || status === "saving"}
            onClick={() => void generatePatch()}
            type="button"
          >
            {patchLoading ? "生成中…" : "生成建议"}
          </button>
        </div>
        {patchError && <p className="patch-error" role="alert">{patchError}</p>}
        {patch && (
          <div className="patch-review">
            <div className="patch-review-heading">
              <div>
                <strong>待审阅候选</strong>
                <span>模型：{patch.model} · 基于当前 ETag</span>
              </div>
              <div className="patch-review-actions">
                <button className="secondary-button" onClick={discardPatch} type="button">放弃</button>
                <button
                  disabled={patch.base_etag !== etag || dirty || status === "saving"}
                  onClick={() => void applyPatch()}
                  type="button"
                >
                  确认并应用
                </button>
              </div>
            </div>
            {patch.base_etag !== etag && (
              <p className="patch-error" role="alert">当前笔记版本已变化，此候选已失效，请重新生成。</p>
            )}
            <pre className="patch-diff" aria-label="Patch 差异">
              {patchDiff.map((line) => (
                <span className={"diff-" + line.kind} key={line.key}>
                  {line.text || "  "}
                  {"\n"}
                </span>
              ))}
            </pre>
            <details className="history-raw">
              <summary>查看候选完整内容</summary>
              <pre>{patch.proposed_content}</pre>
            </details>
          </div>
        )}
      </section>
      <div className="editor-toolbar" role="toolbar" aria-label="编辑器视图">
        <div className="editor-modes">
          {([["source", "源码"], ["split", "双栏"], ["preview", "预览"]] as const).map(([value, label]) => <button className={mode === value ? "is-selected" : ""} key={value} onClick={() => setMode(value)} type="button">{label}</button>)}
        </div>
        <span className="editor-hint">Ctrl/Cmd + S 保存{dirty ? " · 有未保存修改" : ""}</span>
      </div>
      <div className={`editor-workspace editor-mode-${mode}`}>
        {mode !== "preview" && <textarea aria-label="Markdown content" onChange={(event) => updateContent(event.target.value)} spellCheck value={content} />}
        {mode !== "source" && <div className="editor-preview prose"><MarkdownRenderer content={content} notePaths={notePaths} /></div>}
      </div>
      {status === "conflict" && <div className="editor-conflict" role="alert"><strong>检测到并发修改</strong><p>服务器上的内容已变化。请比较下面的当前版本，确认后再手动合并。</p><pre>{remoteContent ?? "无法读取当前版本"}</pre></div>}
      <div className="editor-actions">
        <p role="status">{status === "saved" && "已保存"}{status === "error" && "操作失败，请刷新后重试"}{status === "conflict" && "保存被阻止：需要先处理冲突"}</p>
        <div className="editor-action-buttons">
          <button className="danger-button" disabled={status === "saving"} onClick={() => void deleteNote()} type="button">移入回收站</button>
          <button disabled={status === "saving" || !dirty} onClick={() => void save()} type="button">{status === "saving" ? "处理中…" : "保存"}</button>
        </div>
      </div>
    </div>
  );
}
