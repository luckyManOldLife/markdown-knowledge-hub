"use client";

import { ReactNode, useMemo, useState } from "react";
import Link from "next/link";
import ReactMarkdown, { Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { encodeNotePath } from "../../lib/note-path";

type MarkdownRendererProps = {
  content: string;
  notePaths: string[];
  baseFolder?: string;
};

type Heading = { depth: number; id: string; text: string };

function plainText(value: ReactNode): string {
  if (typeof value === "string" || typeof value === "number") return String(value);
  if (Array.isArray(value)) return value.map(plainText).join("");
  if (value && typeof value === "object" && "props" in value) {
    return plainText((value as { props?: { children?: ReactNode } }).props?.children);
  }
  return "";
}

function slugify(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s-]/gu, "")
    .replace(/[\s-]+/g, "-") || "section";
}

function extractHeadings(content: string): Heading[] {
  const counts = new Map<string, number>();
  return content.split("\n").flatMap((line) => {
    const match = /^(#{1,3})\s+(.+?)\s*#*\s*$/.exec(line);
    if (!match) return [];
    const text = match[2].trim();
    const base = slugify(text);
    const count = counts.get(base) ?? 0;
    counts.set(base, count + 1);
    return [{ depth: match[1].length, id: count ? `${base}-${count + 1}` : base, text }];
  });
}

function resolveWikiTarget(target: string, notePaths: string[]): string | null {
  const normalized = target.trim().replace(/^\.\//, "").replace(/\.md$/i, "");
  const exact = notePaths.find((path) => path.replace(/\.md$/i, "") === normalized);
  if (exact) return exact;
  const basename = notePaths.find((path) => path.split("/").at(-1)?.replace(/\.md$/i, "") === normalized);
  return basename ?? null;
}

function rewriteWikiLinks(content: string, notePaths: string[]): string {
  return content.replace(/\[\[([^\]|#]+)(?:#([^\]|]+))?(?:\|([^\]]+))?\]\]/g, (_match, rawTarget, heading, rawLabel) => {
    const target = String(rawTarget).trim();
    const label = String(rawLabel ?? rawTarget).trim();
    const resolved = resolveWikiTarget(target, notePaths);
    if (!resolved) return `[${label}](wiki:missing/${encodeURIComponent(target)})`;
    const hash = heading ? `#${slugify(String(heading))}` : "";
    return `[${label}](/notes/${encodeNotePath(resolved)}${hash})`;
  });
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const [copied, setCopied] = useState(false);
  const text = plainText(children).replace(/\n$/, "");

  async function copyCode() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1600);
  }

  return (
    <div className="code-block">
      <button className="code-copy" onClick={copyCode} type="button">
        {copied ? "已复制" : "复制代码"}
      </button>
      <pre>{children}</pre>
    </div>
  );
}

export default function MarkdownRenderer({ content, notePaths, baseFolder = "" }: MarkdownRendererProps) {
  const headings = useMemo(() => extractHeadings(content), [content]);
  const rewritten = useMemo(() => rewriteWikiLinks(content, notePaths), [content, notePaths]);
  const headingIds = useMemo(() => new Map(headings.map((heading) => [heading.text, heading.id])), [headings]);

  const components: Components = {
    a({ href, children, ...props }) {
      if (href?.startsWith("wiki:missing/")) {
        return <span className="wiki-link-broken" title="目标笔记不存在">{children}</span>;
      }
      if (href?.startsWith("/notes/")) {
        return <Link href={href} {...props}>{children}</Link>;
      }
      return <a href={href} {...props}>{children}</a>;
    },
    h1({ children, ...props }) {
      const text = plainText(children);
      return <h1 id={headingIds.get(text) ?? slugify(text)} {...props}>{children}</h1>;
    },
    h2({ children, ...props }) {
      const text = plainText(children);
      return <h2 id={headingIds.get(text) ?? slugify(text)} {...props}>{children}</h2>;
    },
    h3({ children, ...props }) {
      const text = plainText(children);
      return <h3 id={headingIds.get(text) ?? slugify(text)} {...props}>{children}</h3>;
    },
    pre: CodeBlock,
    img({ src, alt, ...props }) {
      const value = typeof src === "string" ? src : "";
      const isRemote = /^(https?:|data:|\/)/i.test(value);
      const assetPath = isRemote ? value : `/api/assets?path=${encodeURIComponent(baseFolder ? `${baseFolder}/${value}` : value)}`;
      return <img alt={alt ?? ""} src={assetPath} {...props} />;
    },
    blockquote({ children, ...props }) {
      const text = plainText(children);
      const match = /^\[(NOTE|TIP|WARNING|IMPORTANT|CAUTION)\]/i.exec(text.trim());
      const kind = match?.[1].toLowerCase() ?? "";
      return (
        <blockquote className={kind ? `callout callout-${kind}` : undefined} {...props}>
          {kind && <strong className="callout-label">{kind}</strong>}
          {children}
        </blockquote>
      );
    },
  };

  return (
    <>
      {headings.length > 0 && (
        <nav aria-label="文章目录" className="table-of-contents">
          <strong>目录</strong>
          <ol>
            {headings.map((heading) => (
              <li key={heading.id} style={{ paddingLeft: `${(heading.depth - 1) * 14}px` }}>
                <a href={`#${heading.id}`}>{heading.text}</a>
              </li>
            ))}
          </ol>
        </nav>
      )}
      <ReactMarkdown components={components} remarkPlugins={[remarkGfm]}>
        {rewritten}
      </ReactMarkdown>
    </>
  );
}
