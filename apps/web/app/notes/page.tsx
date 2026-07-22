import Link from "next/link";
import { listNotes } from "../../lib/api";

export const dynamic = "force-dynamic";

function noteHref(path: string): string {
  return (
    "/notes/" +
    path
      .split("/")
      .map((segment) => encodeURIComponent(segment))
      .join("/")
  );
}

export default async function NotesPage() {
  const notes = await listNotes();

  return (
    <section>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Private wiki</p>
          <h1>Notes</h1>
        </div>
        <span className="count">{notes.length} notes</span>
      </div>

      {notes.length === 0 ? (
        <div className="empty-state">
          <h2>No Markdown notes found</h2>
          <p>Add a file to the configured vault and refresh this page.</p>
        </div>
      ) : (
        <div className="note-list">
          {notes.map((note) => (
            <Link className="note-row" href={noteHref(note.path)} key={note.path}>
              <div>
                <h2>{note.title}</h2>
                <p>{note.path}</p>
              </div>
              <div className="note-meta">
                {note.tags.length > 0 && (
                  <span>{note.tags.slice(0, 3).join(" · ")}</span>
                )}
                <time dateTime={note.updated_at}>
                  {new Intl.DateTimeFormat("en", {
                    dateStyle: "medium",
                  }).format(new Date(note.updated_at))}
                </time>
              </div>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
