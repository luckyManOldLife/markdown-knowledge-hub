"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { encodeNotePath } from "../../../lib/note-path";

type RestoreRevisionButtonProps = {
  etag: string;
  path: string;
  revisionId: string;
};

export default function RestoreRevisionButton({
  etag,
  path,
  revisionId,
}: RestoreRevisionButtonProps) {
  const router = useRouter();
  const [status, setStatus] = useState<"idle" | "restoring" | "error">("idle");

  async function restore() {
    if (
      !window.confirm(
        "确认将当前笔记恢复到这个历史版本？当前版本会先进入历史记录。",
      )
    ) {
      return;
    }
    setStatus("restoring");
    try {
      const response = await fetch(
        "/api/history?path=" +
          encodeURIComponent(path) +
          "&revision=" +
          encodeURIComponent(revisionId),
        {
          method: "POST",
          headers: { "If-Match": etag },
        },
      );
      if (!response.ok) {
        throw new Error("Unable to restore revision");
      }
      router.push("/notes/" + encodeNotePath(path));
      router.refresh();
    } catch {
      setStatus("error");
    }
  }

  return (
    <div className="history-restore">
      <button disabled={status === "restoring"} onClick={() => void restore()} type="button">
        {status === "restoring" ? "恢复中…" : "恢复此版本"}
      </button>
      {status === "error" && <span role="status">恢复失败，请刷新后重试。</span>}
    </div>
  );
}
