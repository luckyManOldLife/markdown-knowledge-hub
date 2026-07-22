"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";

type EditorProps = {
  path: string;
  content: string;
  etag: string;
};

function encodedPath(path: string): string {
  return path
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

export default function Editor({
  path,
  content: initialContent,
  etag: initialEtag,
}: EditorProps) {
  const router = useRouter();
  const [content, setContent] = useState(initialContent);
  const [etag, setEtag] = useState(initialEtag);
  const [status, setStatus] = useState<"idle" | "saving" | "saved" | "conflict">(
    "idle",
  );

  async function save() {
    setStatus("saving");
    const response = await fetch("/api/notes/" + encodedPath(path), {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "If-Match": etag,
      },
      body: JSON.stringify({ content }),
    });

    if (response.status === 409 || response.status === 428) {
      setStatus("conflict");
      return;
    }
    if (!response.ok) {
      setStatus("idle");
      throw new Error("Unable to save note");
    }

    const updated = await response.json();
    setEtag(updated.etag);
    setStatus("saved");
    router.refresh();
  }

  return (
    <div className="editor">
      <textarea
        aria-label="Markdown content"
        onChange={(event) => {
          setContent(event.target.value);
          setStatus("idle");
        }}
        spellCheck
        value={content}
      />
      <div className="editor-actions">
        <p role="status">
          {status === "conflict" &&
            "This note changed elsewhere. Reload before saving again."}
          {status === "saved" && "Saved"}
        </p>
        <button disabled={status === "saving"} onClick={save} type="button">
          {status === "saving" ? "Saving..." : "Save"}
        </button>
      </div>
    </div>
  );
}
