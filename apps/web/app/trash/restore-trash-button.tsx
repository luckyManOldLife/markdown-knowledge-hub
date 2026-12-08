"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { encodeNotePath } from "../../lib/note-path";

type RestoreTrashButtonProps = {
  trashId: string;
};

export default function RestoreTrashButton({ trashId }: RestoreTrashButtonProps) {
  const router = useRouter();
  const [status, setStatus] = useState<"idle" | "restoring" | "error">("idle");

  async function restore() {
    setStatus("restoring");
    try {
      const response = await fetch(
        "/api/trash?trash_id=" + encodeURIComponent(trashId),
        { method: "POST" },
      );
      if (!response.ok) {
        throw new Error("Unable to restore trash entry");
      }
      const document = await response.json();
      router.push("/notes/" + encodeNotePath(document.path));
      router.refresh();
    } catch {
      setStatus("error");
    }
  }

  return (
    <div className="trash-actions">
      <button disabled={status === "restoring"} onClick={() => void restore()} type="button">
        {status === "restoring" ? "恢复中…" : "恢复"}
      </button>
      {status === "error" && <span role="status">恢复失败，可能目标路径已存在。</span>}
    </div>
  );
}
