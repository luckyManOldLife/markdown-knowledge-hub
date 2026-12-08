import Link from "next/link";
import {
  getNote,
  getRevision,
  listHistory,
  type RevisionDocument,
} from "../../../lib/api";
import { decodeRoutePath, encodeNotePath } from "../../../lib/note-path";
import RestoreRevisionButton from "./restore-revision-button";

export const dynamic = "force-dynamic";

type HistoryPageProps = {
  params: Promise<{ path: string[] }>;
  searchParams: Promise<{ revision?: string | string[] }>;
};

type DiffLine = {
  key: string;
  kind: "same" | "added" | "removed";
  text: string;
};

function shortRevisionId(revisionId: string): string {
  return revisionId.slice(0, 23);
}

function lineDiff(before: string, after: string): DiffLine[] {
  const beforeLines = before.split("\n");
  const afterLines = after.split("\n");
  const maxLines = Math.max(beforeLines.length, afterLines.length);
  const limit = Math.min(maxLines, 600);
  const lines: DiffLine[] = [];
  for (let index = 0; index < limit; index += 1) {
    const oldLine = beforeLines[index];
    const newLine = afterLines[index];
    if (oldLine === newLine) {
      lines.push({ key: `${index}-same`, kind: "same", text: "  " + (oldLine ?? "") });
      continue;
    }
    if (oldLine !== undefined) {
      lines.push({ key: `${index}-removed`, kind: "removed", text: "- " + oldLine });
    }
    if (newLine !== undefined) {
      lines.push({ key: `${index}-added`, kind: "added", text: "+ " + newLine });
    }
  }
  if (maxLines > limit) {
    lines.push({
      key: "truncated",
      kind: "same",
      text: `  … diff truncated at ${limit} lines`,
    });
  }
  return lines;
}

export default async function HistoryPage({
  params,
  searchParams,
}: HistoryPageProps) {
  const [resolved, query] = await Promise.all([params, searchParams]);
  const path = decodeRoutePath(resolved.path);
  const [note, revisions] = await Promise.all([getNote(path), listHistory(path)]);
  const selectedId =
    typeof query.revision === "string"
      ? query.revision
      : revisions[0]?.revision_id;
  let selected: RevisionDocument | null = null;
  if (selectedId) {
    selected = await getRevision(path, selectedId);
  }
  const diff = selected ? lineDiff(selected.content, note.content) : [];

  return (
    <section>
      <div className="page-heading">
        <div>
          <p className="eyebrow">{note.path}</p>
          <h1>历史版本</h1>
        </div>
        <Link className="button secondary-button" href={"/notes/" + encodeNotePath(note.path)}>
          返回笔记
        </Link>
      </div>

      {revisions.length === 0 ? (
        <div className="empty-state">
          <h2>暂无历史版本</h2>
          <p>保存、恢复或删除前，系统会把旧版本写入独立历史存储。</p>
        </div>
      ) : (
        <div className="history-layout">
          <aside className="history-list" aria-label="历史版本列表">
            {revisions.map((revision) => (
              <Link
                className={
                  revision.revision_id === selectedId
                    ? "history-item is-selected"
                    : "history-item"
                }
                href={
                  "/history/" +
                  encodeNotePath(note.path) +
                  "?revision=" +
                  encodeURIComponent(revision.revision_id)
                }
                key={revision.revision_id}
              >
                <strong>{shortRevisionId(revision.revision_id)}</strong>
                <span>{new Date(revision.created_at).toLocaleString("zh-CN")}</span>
                <small>{revision.size} bytes</small>
              </Link>
            ))}
          </aside>

          <div className="history-detail">
            {selected && (
              <>
                <div className="history-detail-heading">
                  <div>
                    <p className="eyebrow">{selected.revision_id}</p>
                    <h2>与当前版本比较</h2>
                  </div>
                  <RestoreRevisionButton
                    etag={note.etag}
                    path={note.path}
                    revisionId={selected.revision_id}
                  />
                </div>
                <pre className="history-diff" aria-label="版本 Diff">
                  {diff.map((line) => (
                    <span className={"diff-" + line.kind} key={line.key}>
                      {line.text || "  "}
                      {"\n"}
                    </span>
                  ))}
                </pre>
                <details className="history-raw">
                  <summary>查看该历史版本原文</summary>
                  <pre>{selected.content}</pre>
                </details>
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
