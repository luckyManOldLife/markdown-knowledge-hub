import Link from "next/link";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { getNote } from "../../../lib/api";

export const dynamic = "force-dynamic";

type NotePageProps = {
  params: Promise<{ path: string[] }>;
};

function encodedPath(path: string): string {
  return path
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

function markdownBody(content: string): string {
  if (!content.startsWith("---\n")) {
    return content;
  }
  const frontmatterEnd = content.indexOf("\n---\n", 4);
  return frontmatterEnd === -1 ? content : content.slice(frontmatterEnd + 5);
}

export default async function NotePage({ params }: NotePageProps) {
  const resolved = await params;
  const path = resolved.path.join("/");
  const note = await getNote(path);

  return (
    <article>
      <div className="page-heading">
        <div>
          <p className="eyebrow">{note.path}</p>
          <h1>{note.title}</h1>
        </div>
        <Link className="button" href={"/edit/" + encodedPath(path)}>
          Edit
        </Link>
      </div>
      <div className="prose">
        <ReactMarkdown remarkPlugins={[remarkGfm]}>
          {markdownBody(note.content)}
        </ReactMarkdown>
      </div>
    </article>
  );
}
