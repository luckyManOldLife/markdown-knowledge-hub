"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Search, X } from "lucide-react";
import type { SearchResponse, SearchResult } from "../../lib/api";
import { encodeNotePath } from "../../lib/note-path";

function noteHref(path: string, startLine?: number, endLine?: number, heading?: string): string {
  const lines = startLine && endLine ? `?lines=${startLine}-${endLine}` : "";
  const anchor = heading ? `#${encodeURIComponent(heading)}` : "";
  return "/notes/" + encodeNotePath(path) + lines + anchor;
}

function resultHeading(result: SearchResult): string {
  return result.heading_path.length > 0 ? result.heading_path.join(" / ") : "文档正文";
}

export default function GlobalSearch() {
  const [query, setQuery] = useState("");
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function onShortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        inputRef.current?.focus();
      }
    }
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, []);

  async function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const normalizedQuery = query.trim();
    if (!normalizedQuery) {
      setResponse(null);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const result = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: normalizedQuery, limit: 12 }),
      });
      const payload = (await result.json().catch(() => null)) as SearchResponse | { detail?: string } | null;
      if (!result.ok) {
        throw new Error(payload && "detail" in payload && payload.detail ? payload.detail : `搜索请求失败（${result.status}）`);
      }
      setResponse(payload as SearchResponse);
    } catch (searchError) {
      setResponse(null);
      setError(searchError instanceof Error ? searchError.message : "搜索请求失败");
    } finally {
      setLoading(false);
    }
  }

  function clearSearch() {
    setQuery("");
    setResponse(null);
    setError(null);
    inputRef.current?.focus();
  }

  return (
    <div className="global-search">
      <form className="search-form" onSubmit={submitSearch} role="search">
        <Search aria-hidden="true" className="search-icon" size={18} />
        <input aria-label="搜索笔记" autoComplete="off" placeholder="搜索笔记…" ref={inputRef} value={query} onChange={(event) => setQuery(event.target.value)} />
        {query && <button aria-label="清除搜索" className="search-clear" onClick={clearSearch} type="button"><X aria-hidden="true" size={16} /></button>}
        <kbd>Ctrl/Cmd K</kbd>
        <button className="search-submit" disabled={loading} type="submit">{loading ? "搜索中…" : "搜索"}</button>
      </form>
      <p className="search-privacy">提交搜索后，查询和候选片段会发送到当前配置的 Embedding/Rerank 服务。</p>
      {error && <div className="search-status search-error" role="alert">{error}。请稍后重试。</div>}
      {response && response.degraded && <div className="search-status search-degraded" role="status">当前使用降级检索：{response.degraded_reasons.join("、") || "部分模型不可用"}。</div>}
      {response && <div className="search-results" aria-live="polite">
        <div className="search-results-heading"><span>“{response.query}”的搜索结果</span><span>{response.results.length} 条</span></div>
        {response.results.length === 0 ? (
          <div className="search-empty">
            <p>没有找到匹配的笔记。</p>
            <small>可以尝试更短的关键词、笔记标题或文件夹名称。</small>
          </div>
        ) : <div className="search-result-list">
          {response.results.map((result) => <Link className="search-result" href={noteHref(result.path, result.start_line, result.end_line, result.heading_path.at(-1))} key={result.chunk_id}>
            <div className="search-result-title"><strong>{result.title}</strong><span>{result.path}</span></div>
            <div className="search-result-location"><span>{resultHeading(result)}</span><span>第 {result.start_line}–{result.end_line} 行</span></div>
            <p>{result.excerpt}</p>
          </Link>)}
        </div>}
      </div>}
    </div>
  );
}
