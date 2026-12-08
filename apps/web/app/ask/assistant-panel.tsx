"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  AlertTriangle,
  BookOpen,
  Database,
  RefreshCw,
  Send,
  Square,
} from "lucide-react";
import type {
  AskResponse,
  IndexStatus,
  NoteSummary,
  RetrievalScopeKind,
} from "../../lib/api";
import {
  degradedLabels,
  errorDetail,
  formatIndexTime,
} from "../../lib/assistant-state";
import { encodeNotePath } from "../../lib/note-path";

type Turn = {
  id: number;
  question: string;
  response: AskResponse;
  scopeLabel: string;
};

const suggestedQuestions = [
  "手机上的笔记如何同步到服务器？",
  "我的模板和每日笔记应该怎么设置？",
  "数据库升级前需要做哪些备份？",
];

type AssistantPanelProps = {
  initialQuestion?: string;
  initialScopeKind?: RetrievalScopeKind;
  initialScopePath?: string;
  notes: NoteSummary[];
};

export default function AssistantPanel({
  initialQuestion = "",
  initialScopeKind = "all",
  initialScopePath = "",
  notes,
}: AssistantPanelProps) {
  const [question, setQuestion] = useState(initialQuestion);
  const [scopeKind, setScopeKind] = useState<RetrievalScopeKind>(initialScopeKind);
  const [scopePath, setScopePath] = useState(initialScopePath);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [indexStatus, setIndexStatus] = useState<IndexStatus | null>(null);
  const [statusError, setStatusError] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [lastQuestion, setLastQuestion] = useState("");
  const abortController = useRef<AbortController | null>(null);
  const abortReason = useRef<"cancel" | "timeout" | null>(null);
  const nextTurnId = useRef(1);

  async function refreshStatus() {
    setStatusError(false);
    try {
      const response = await fetch("/api/index/status", { cache: "no-store" });
      if (!response.ok) throw new Error("status unavailable");
      setIndexStatus((await response.json()) as IndexStatus);
    } catch {
      setIndexStatus(null);
      setStatusError(true);
    }
  }

  useEffect(() => {
    const timer = window.setTimeout(() => void refreshStatus(), 0);
    return () => window.clearTimeout(timer);
  }, []);

  const folders = Array.from(
    new Set(
      notes.flatMap((note) => {
        const parts = note.path.split("/");
        return parts.slice(0, -1).map((_, index) => parts.slice(0, index + 1).join("/"));
      }),
    ),
  ).sort((left, right) => left.localeCompare(right));

  function scopeLabel(kind: RetrievalScopeKind, path: string) {
    if (kind === "all") return "全部笔记";
    return kind === "folder" ? `文件夹：${path}` : `笔记：${path}`;
  }

  async function ask(questionToAsk: string) {
    const normalized = questionToAsk.trim();
    if (!normalized || loading) return;

    const controller = new AbortController();
    abortController.current = controller;
    abortReason.current = null;
    setLoading(true);
    setError("");
    setLastQuestion(normalized);
    const timeout = window.setTimeout(() => {
      abortReason.current = "timeout";
      controller.abort();
    }, 75_000);

    try {
      const response = await fetch("/api/ai/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: normalized,
          scope_kind: scopeKind,
          scope_path: scopeKind === "all" ? null : scopePath,
        }),
        signal: controller.signal,
      });
      if (!response.ok) {
        throw new Error(await errorDetail(response));
      }
      const answer = (await response.json()) as AskResponse;
      setTurns((current) => [
        ...current,
        {
          id: nextTurnId.current++,
          question: normalized,
          response: answer,
          scopeLabel: scopeLabel(scopeKind, scopePath),
        },
      ]);
      setQuestion("");
      void refreshStatus();
    } catch (requestError) {
      if (requestError instanceof DOMException && requestError.name === "AbortError") {
        setError(
          abortReason.current === "timeout"
            ? "问答超过 75 秒，已停止本次请求。"
            : "已取消本次问答。",
        );
      } else {
        setError(
          requestError instanceof Error
            ? requestError.message
            : "问答请求失败，请稍后重试。",
        );
      }
    } finally {
      window.clearTimeout(timeout);
      abortController.current = null;
      abortReason.current = null;
      setLoading(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void ask(question);
  }

  function cancel() {
    abortReason.current = "cancel";
    abortController.current?.abort();
  }

  const ready = indexStatus?.ready === true;

  return (
    <div className="assistant-workspace">
      <aside className="assistant-sidebar" aria-label="Knowledge index status">
        <div className="assistant-status-heading">
          <div>
            <Database aria-hidden="true" size={17} />
            <span>Index</span>
          </div>
          <button
            aria-label="Refresh index status"
            className="icon-button"
            onClick={() => void refreshStatus()}
            title="Refresh index status"
            type="button"
          >
            <RefreshCw aria-hidden="true" size={15} />
          </button>
        </div>

        {statusError ? (
          <div className="index-unavailable">
            <AlertTriangle aria-hidden="true" size={16} />
            <span>索引状态不可用</span>
          </div>
        ) : indexStatus ? (
          <>
            <div className={"index-state " + (ready ? "is-ready" : "is-pending")}>
              <span className="status-dot" />
              {ready ? "Ready" : "Not ready"}
            </div>
            <dl className="index-metrics">
              <div>
                <dt>Documents</dt>
                <dd>{indexStatus.documents}</dd>
              </div>
              <div>
                <dt>Chunks</dt>
                <dd>{indexStatus.chunks}</dd>
              </div>
              <div>
                <dt>Updated</dt>
                <dd>{formatIndexTime(indexStatus.last_success_at)}</dd>
              </div>
              <div>
                <dt>Model</dt>
                <dd>{indexStatus.embedding_model ?? "未设置"}</dd>
              </div>
            </dl>
          </>
        ) : (
          <div className="status-loading">正在读取索引状态</div>
        )}
        <p className="grounding-note">
          <BookOpen aria-hidden="true" size={15} />
          仅检索所选范围；候选片段会发送到已配置的 AI 服务
        </p>
      </aside>

      <div className="assistant-main">
        {turns.length === 0 ? (
          <div className="assistant-empty">
            <h2>从你的笔记中获得答案</h2>
            <div className="suggested-questions">
              {suggestedQuestions.map((suggestion) => (
                <button
                  key={suggestion}
                  onClick={() => setQuestion(suggestion)}
                  type="button"
                >
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="answer-history" aria-live="polite">
            {turns.map((turn) => (
              <article className="answer-turn" key={turn.id}>
                <p className="answer-question">{turn.question}</p>
                <p className="answer-scope">{turn.scopeLabel}</p>
                {turn.response.degraded && (
                  <div className="degraded-notice">
                    <AlertTriangle aria-hidden="true" size={16} />
                    <span>
                      {turn.response.degraded_reasons
                        .map((reason) => degradedLabels[reason])
                        .join("；")}
                    </span>
                  </div>
                )}
                <div className="assistant-answer prose">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>
                    {turn.response.answer}
                  </ReactMarkdown>
                </div>
                {!turn.response.citation_valid && (
                  <p className="citation-warning">
                    此回答没有通过引用验证，请不要作为确定结论。
                  </p>
                )}
                {turn.response.citations.length > 0 && (
                  <div className="citations">
                    <h3>Sources</h3>
                    <div className="citation-list">
                      {turn.response.citations.map((citation) => (
                        <Link
                          className="citation-card"
                          href={"/notes/" + encodeNotePath(citation.path) + "?lines=" + citation.start_line + "-" + citation.end_line + (citation.heading_path.at(-1) ? "#" + encodeURIComponent(citation.heading_path.at(-1) as string) : "")}
                          key={citation.id}
                        >
                          <span className="citation-number">
                            {citation.id}
                          </span>
                          <span className="citation-content">
                            <strong>{citation.title}</strong>
                            <span>
                              {citation.heading_path.join(" / ") ||
                                citation.path}
                            </span>
                            <small>
                              Lines {citation.start_line}-{citation.end_line}
                            </small>
                            <q>{citation.excerpt}</q>
                          </span>
                        </Link>
                      ))}
                    </div>
                  </div>
                )}
                <p className="model-line">
                  {[
                    turn.response.models.embedding,
                    turn.response.models.rerank,
                    turn.response.models.chat,
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              </article>
            ))}
          </div>
        )}

        <form className="ask-composer" onSubmit={submit}>
          <div className="ask-scope-controls">
            <label htmlFor="knowledge-scope-kind">问答范围</label>
            <select
              id="knowledge-scope-kind"
              onChange={(event) => {
                const next = event.target.value as RetrievalScopeKind;
                setScopeKind(next);
                if (next === "all") setScopePath("");
                else if (next === "folder" && !folders.includes(scopePath)) {
                  setScopePath(folders[0] ?? "");
                } else if (next === "note" && !notes.some((note) => note.path === scopePath)) {
                  setScopePath(notes[0]?.path ?? "");
                }
              }}
              value={scopeKind}
            >
              <option value="all">全部笔记</option>
              <option disabled={folders.length === 0} value="folder">
                指定文件夹
              </option>
              <option disabled={notes.length === 0} value="note">
                指定笔记
              </option>
            </select>
            {scopeKind !== "all" && (
              <select
                aria-label={scopeKind === "folder" ? "选择文件夹" : "选择笔记"}
                disabled={scopeKind === "folder" ? folders.length === 0 : notes.length === 0}
                onChange={(event) => setScopePath(event.target.value)}
                value={scopePath}
              >
                {(scopeKind === "folder" ? folders : notes.map((note) => note.path)).map(
                  (path) => (
                    <option key={path} value={path}>
                      {path}
                    </option>
                  ),
                )}
              </select>
            )}
          </div>
          <label htmlFor="knowledge-question">Question</label>
          <textarea
            id="knowledge-question"
            maxLength={1000}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Ask a question about your notes"
            rows={3}
            value={question}
          />
          <div className="composer-actions">
            <span>{question.length}/1000</span>
            {loading ? (
              <button className="cancel-button" onClick={cancel} type="button">
                <Square aria-hidden="true" size={15} />
                停止
              </button>
            ) : (
              <button
                className="send-button"
                disabled={!question.trim() || !ready}
                type="submit"
              >
                <Send aria-hidden="true" size={16} />
                Ask
              </button>
            )}
          </div>
        </form>
        {error && (
          <div className="assistant-error" role="alert">
            <span>{error}</span>
            {lastQuestion && !loading && (
              <button onClick={() => void ask(lastQuestion)} type="button">
                Retry
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
