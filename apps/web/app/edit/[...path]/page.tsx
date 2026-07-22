import { getNote } from "../../../lib/api";
import Editor from "./editor";

export const dynamic = "force-dynamic";

type EditPageProps = {
  params: Promise<{ path: string[] }>;
};

export default async function EditPage({ params }: EditPageProps) {
  const resolved = await params;
  const path = resolved.path.join("/");
  const note = await getNote(path);

  return (
    <section>
      <div className="page-heading">
        <div>
          <p className="eyebrow">{note.path}</p>
          <h1>Edit Markdown</h1>
        </div>
      </div>
      <Editor content={note.content} etag={note.etag} path={note.path} />
    </section>
  );
}
