import { listNotes } from "../../lib/api";
import NoteBrowser from "./note-browser";

export const dynamic = "force-dynamic";

type NotesPageProps = {
  searchParams: Promise<{ folder?: string | string[] }>;
};

export default async function NotesPage({ searchParams }: NotesPageProps) {
  const notes = await listNotes();
  const query = await searchParams;
  const initialFolder = typeof query.folder === "string" ? query.folder : "";

  return <NoteBrowser initialFolder={initialFolder} notes={notes} />;
}
