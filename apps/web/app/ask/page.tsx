import AssistantPanel from "./assistant-panel";
import { listNotes, NoteSummary } from "../../lib/api";

export const dynamic = "force-dynamic";

type AskPageProps = {
  searchParams: Promise<{
    question?: string | string[];
    scope_kind?: string | string[];
    scope_path?: string | string[];
  }>;
};

export default async function AskPage({ searchParams }: AskPageProps) {
  const params = await searchParams;
  const initialQuestion = typeof params.question === "string" ? params.question.slice(0, 1000) : "";
  const initialScopeKind =
    params.scope_kind === "folder" || params.scope_kind === "note"
      ? params.scope_kind
      : "all";
  const initialScopePath =
    typeof params.scope_path === "string" ? params.scope_path.slice(0, 1024) : "";
  let notes: NoteSummary[] = [];
  try {
    notes = await listNotes();
  } catch {
    // The panel can still render and report API availability errors itself.
  }
  return (
    <section className="ask-page">
      <div className="page-heading ask-heading">
        <div>
          <p className="eyebrow">Grounded knowledge assistant</p>
          <h1>Ask your notes</h1>
        </div>
      </div>
      <AssistantPanel
        initialQuestion={initialQuestion}
        initialScopeKind={initialScopeKind}
        initialScopePath={initialScopePath}
        notes={notes}
      />
    </section>
  );
}
