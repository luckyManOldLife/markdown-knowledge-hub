import { encodeNotePath } from "./note-path";

export type NoteSummary = {
  path: string;
  title: string;
  tags: string[];
  updated_at: string;
  etag: string;
};

export type NoteDocument = NoteSummary & {
  content: string;
};

export type RevisionSummary = {
  revision_id: string;
  created_at: string;
  etag: string;
  size: number;
};

export type RevisionDocument = RevisionSummary & {
  path: string;
  content: string;
};

export type TrashSummary = {
  trash_id: string;
  path: string;
  deleted_at: string;
  etag: string;
  size: number;
};

export type DegradedReason =
  | "embedding_unavailable"
  | "rerank_unavailable"
  | "index_not_ready";

export type Citation = {
  id: number;
  chunk_id: number;
  path: string;
  title: string;
  heading_path: string[];
  start_line: number;
  end_line: number;
  excerpt: string;
};

export type SearchResult = {
  chunk_id: number;
  path: string;
  title: string;
  heading_path: string[];
  start_line: number;
  end_line: number;
  excerpt: string;
  lexical_rank: number | null;
  dense_rank: number | null;
  rrf_score: number;
  rerank_score: number | null;
};

export type SearchResponse = {
  query: string;
  results: SearchResult[];
  degraded: boolean;
  degraded_reasons: DegradedReason[];
  embedding_model: string | null;
  rerank_model: string | null;
};

export type AskResponse = {
  answer: string;
  citations: Citation[];
  models: {
    embedding: string | null;
    rerank: string | null;
    chat: string | null;
  };
  degraded: boolean;
  degraded_reasons: DegradedReason[];
  citation_valid: boolean;
};

export type RetrievalScopeKind = "all" | "folder" | "note";

export type RetrievalScope = {
  scope_kind: RetrievalScopeKind;
  scope_path: string | null;
};

export type PatchResponse = {
  path: string;
  instruction: string;
  base_etag: string;
  proposed_content: string;
  model: string;
};

export type AIProviderName = "embedding" | "rerank" | "chat";

export type AIModelProviderStatus = {
  provider: AIProviderName;
  configured: boolean;
  model: string | null;
  dimensions: number | null;
  reasoning_effort: string | null;
};

export type AIModelsStatus = {
  configured: boolean;
  providers: AIModelProviderStatus[];
};

export type AIModelProbeResult = {
  provider: AIProviderName;
  configured: boolean;
  healthy: boolean;
  status: "ok" | "unconfigured" | "failed";
  model: string | null;
  dimensions: number | null;
  reasoning_effort: string | null;
  total_tokens: number | null;
  latency_ms: number | null;
  error_type: string | null;
};

export type IndexStatus = {
  ready: boolean;
  documents: number;
  chunks: number;
  failed_documents: number;
  last_run_status: string | null;
  last_run_started_at: string | null;
  last_run_finished_at: string | null;
  last_success_at: string | null;
  embedding_model: string | null;
  embedding_dimensions: number | null;
  chunker_version: string | null;
};

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";

async function checkedFetch(
  input: string,
  init?: RequestInit,
): Promise<Response> {
  const response = await fetch(input, {
    ...init,
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("Knowledge API request failed with " + response.status);
  }
  return response;
}

export async function listNotes(): Promise<NoteSummary[]> {
  const response = await checkedFetch(apiBaseUrl + "/api/notes");
  return response.json();
}

export async function getNote(path: string): Promise<NoteDocument> {
  const response = await checkedFetch(
    apiBaseUrl + "/api/notes/" + encodeNotePath(path),
  );
  return response.json();
}

export async function listHistory(path: string): Promise<RevisionSummary[]> {
  const response = await checkedFetch(
    apiBaseUrl + "/api/notes/" + encodeNotePath(path) + "/history",
  );
  return response.json();
}

export async function getRevision(
  path: string,
  revisionId: string,
): Promise<RevisionDocument> {
  const response = await checkedFetch(
    apiBaseUrl +
      "/api/notes/" +
      encodeNotePath(path) +
      "/history/" +
      encodeURIComponent(revisionId),
  );
  return response.json();
}

export async function listTrash(): Promise<TrashSummary[]> {
  const response = await checkedFetch(apiBaseUrl + "/api/trash");
  return response.json();
}

export async function listBacklinks(path: string): Promise<NoteSummary[]> {
  const response = await checkedFetch(
    apiBaseUrl + "/api/backlinks/" + encodeNotePath(path),
  );
  return response.json();
}
