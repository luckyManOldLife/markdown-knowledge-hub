import { getNote, listNotes } from "../../../lib/api";
import { decodeRoutePath } from "../../../lib/note-path";
import Editor from "./editor";

export const dynamic = "force-dynamic";

type EditPageProps = {
  params: Promise<{ path: string[] }>;
  searchParams: Promise<{ patch?: string | string[] }>;
};

export default async function EditPage({ params, searchParams }: EditPageProps) {
  const [resolved, query] = await Promise.all([params, searchParams]);
  const path = decodeRoutePath(resolved.path);
  const [note, notes] = await Promise.all([getNote(path), listNotes()]);
  const initialPatchInstruction =
    typeof query.patch === "string" ? query.patch.slice(0, 1000) : "";

  return (
    <section>
      <div className="page-heading">
        <div>
          <p className="eyebrow">{note.path}</p>
          <h1>Edit Markdown</h1>
        </div>
      </div>
      <Editor
        content={note.content}
        etag={note.etag}
        initialPatchInstruction={initialPatchInstruction}
        notePaths={notes.map((item) => item.path)}
        path={note.path}
      />
    </section>
  );
}
