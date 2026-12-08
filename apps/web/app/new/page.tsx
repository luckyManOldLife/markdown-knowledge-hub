import { listNotes } from "../../lib/api";
import NewNoteForm from "./new-note-form";

export const dynamic = "force-dynamic";

export default async function NewNotePage() {
  const notes = await listNotes();
  const folders = [...new Set(notes.flatMap((note) => {
    const parts = note.path.split("/");
    parts.pop();
    return parts.map((_, index) => parts.slice(0, index + 1).join("/"));
  }))].sort((left, right) => left.localeCompare(right, "zh-CN"));
  return <section><div className="page-heading"><div><p className="eyebrow">Private wiki</p><h1>New note</h1></div></div><NewNoteForm folders={folders} /></section>;
}
