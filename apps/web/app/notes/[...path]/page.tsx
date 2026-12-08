import Link from "next/link";
import { ChevronRight } from "lucide-react";
import MarkdownRenderer from "../markdown-renderer";
import { getNote, listBacklinks, listNotes } from "../../../lib/api";
import { decodeRoutePath, encodeNotePath } from "../../../lib/note-path";

export const dynamic = "force-dynamic";

type NotePageProps = {
  params: Promise<{ path: string[] }>;
  searchParams: Promise<{ lines?: string | string[] }>;
};

function markdownBody(content: string): string {
  if (!content.startsWith("---\n")) {
    return content;
  }
  const frontmatterEnd = content.indexOf("\n---\n", 4);
  return frontmatterEnd === -1 ? content : content.slice(frontmatterEnd + 5);
}

export default async function NotePage({ params, searchParams }: NotePageProps) {
  const [resolved, query] = await Promise.all([params, searchParams]);
  const path = decodeRoutePath(resolved.path);
  const [note, notes, backlinks] = await Promise.all([getNote(path), listNotes(), listBacklinks(path)]);
  const notePaths = notes.map((item) => item.path);
  const pathParts = note.path.split("/");
  const folders = pathParts.slice(0, -1);
  const lineMatch = typeof query.lines === "string" ? /^(\d+)-(\d+)$/.exec(query.lines) : null;
  const startLine = lineMatch ? Number(lineMatch[1]) : 0;
  const endLine = lineMatch ? Number(lineMatch[2]) : 0;
  const citedLines = startLine > 0 && endLine >= startLine
    ? note.content.split("\n").slice(startLine - 1, endLine).map((text, index) => ({ number: startLine + index, text }))
    : [];
  const wikiTargets = [...note.content.matchAll(/\[\[([^\]|#]+)(?:#[^\]|]+)?(?:\|[^\]]+)?\]\]/g)].map((match) => match[1].trim());
  const resolvePath = (target: string) => notes.find((item) => item.path.replace(/\.md$/i, "") === target.replace(/\.md$/i, "") || item.path.split("/").at(-1)?.replace(/\.md$/i, "") === target.replace(/\.md$/i, ""))?.path;
  const outlinks = [...new Set(wikiTargets.map(resolvePath).filter((item): item is string => Boolean(item)))];
  const related = notes.filter((item) => item.path !== note.path && item.tags.some((tag) => note.tags.includes(tag))).slice(0, 6);
  const aiActions = [
    ["总结", `/ask?question=${encodeURIComponent(`请总结笔记《${note.title}》（路径：${note.path}），列出核心观点并附引用。`)}`],
    ["提取 TODO", `/ask?question=${encodeURIComponent(`请从笔记《${note.title}》（路径：${note.path}）提取待办事项，按优先级整理并附引用。`)}`],
    ["相关笔记", `/ask?question=${encodeURIComponent(`请查找与笔记《${note.title}》（路径：${note.path}）最相关的笔记，解释关联并附引用。`)}`],
    ["生成 Patch", `/edit/${encodeNotePath(path)}?patch=${encodeURIComponent("请根据我的要求谨慎修改这篇笔记，并保留未涉及的内容。")}`],
  ];

  return (
    <article>
      <nav aria-label="Note location" className="breadcrumbs note-breadcrumbs">
        <Link href="/notes">Notes</Link>
        {folders.map((folder, index) => {
          const folderPath = folders.slice(0, index + 1).join("/");
          return (
            <span key={folderPath}>
              <ChevronRight aria-hidden="true" size={14} />
              <Link href={"/notes?folder=" + encodeURIComponent(folderPath)}>
                {folder}
              </Link>
            </span>
          );
        })}
        <span>
          <ChevronRight aria-hidden="true" size={14} />
          <span aria-current="page">{note.title}</span>
        </span>
      </nav>
      <div className="page-heading">
        <div>
          <p className="eyebrow">{note.path}</p>
          <h1>{note.title}</h1>
        </div>
        <div className="heading-actions">
          <Link className="button secondary-button" href={"/history/" + encodeNotePath(path)}>
            History
          </Link>
          <Link className="button" href={"/edit/" + encodeNotePath(path)}>
            Edit
          </Link>
        </div>
      </div>
      <div className="note-links-panel" aria-label="笔记关系">
        <div><strong>出链</strong>{outlinks.length === 0 ? <span className="count">暂无</span> : outlinks.map((item) => <Link href={`/notes/${encodeNotePath(item)}`} key={item}>{item}</Link>)}</div>
        <div><strong>反向链接</strong>{backlinks.length === 0 ? <span className="count">暂无</span> : backlinks.map((item) => <Link href={`/notes/${encodeNotePath(item.path)}`} key={item.path}>{item.title}</Link>)}</div>
        <div><strong>相关笔记</strong>{related.length === 0 ? <span className="count">暂无</span> : related.map((item) => <Link href={`/notes/${encodeNotePath(item.path)}`} key={item.path}>{item.title}</Link>)}</div>
        <small>反向链接来自 Markdown Wiki 链接；相关笔记按共同标签推荐。</small>
      </div>
      <div className="note-ai-actions" aria-label="AI 笔记操作">
        <span>AI 操作</span>
        {aiActions.map(([label, href]) => <Link href={href} key={label}>{label}</Link>)}
        <small>进入问答页后由你确认提交；AI 只生成建议，不覆盖笔记。</small>
      </div>
      {citedLines.length > 0 && <aside className="citation-target" aria-label="引用原文"><strong>引用位置：第 {startLine}–{endLine} 行</strong><pre>{citedLines.map((line) => <span key={line.number}><b>{line.number}</b>{line.text || " "}{"\n"}</span>)}</pre></aside>}
      <div className="prose">
        <MarkdownRenderer content={markdownBody(note.content)} notePaths={notePaths} baseFolder={folders.join("/")} />
      </div>
    </article>
  );
}
