"use client";

import { FormEvent, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { encodeNotePath } from "../../lib/note-path";

type NewNoteFormProps = { folders: string[] };
type Template = "blank" | "inbox" | "daily";

function today(): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date());
}

function defaultContent(template: Template, title: string): string {
  if (template === "daily") return `# ${title}

## 今日计划

- [ ] 

## 记录

`;
  if (template === "inbox") return `# ${title}

`;
  return `# ${title}

`;
}

export default function NewNoteForm({ folders }: NewNoteFormProps) {
  const router = useRouter();
  const [title, setTitle] = useState("");
  const [folder, setFolder] = useState("");
  const [template, setTemplate] = useState<Template>("blank");
  const [content, setContent] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const date = useMemo(() => today(), []);
  const effectiveTitle = template === "daily" ? date : title.trim();

  function chooseTemplate(next: Template) {
    setTemplate(next);
    if (next === "daily") {
      setFolder("daily");
      setTitle(date);
      setContent(defaultContent(next, date));
    } else if (next === "inbox") {
      setFolder("inbox");
      setContent(defaultContent(next, title.trim() || "临时想法"));
    } else {
      setFolder("");
      setContent(defaultContent(next, title.trim()));
    }
  }

  async function createNote(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const cleanTitle = effectiveTitle.replace(/[\\/:*?"<>|]/g, "").trim();
    if (!cleanTitle) { setStatus("请输入笔记标题"); return; }
    const path = `${folder ? folder.replace(/^\/+|\/+$/g, "") + "/" : ""}${cleanTitle.endsWith(".md") ? cleanTitle : cleanTitle + ".md"}`;
    setSaving(true); setStatus(null);
    try {
      const response = await fetch("/api/notes/" + encodeNotePath(path), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ content: content || defaultContent(template, cleanTitle.replace(/\.md$/i, "")) }),
      });
      if (response.status === 428) throw new Error("目标笔记已存在，请换一个标题");
      if (!response.ok) throw new Error(`创建失败（${response.status}）`);
      router.push("/edit/" + encodeNotePath(path));
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "创建失败");
    } finally { setSaving(false); }
  }

  return (
    <form className="new-note-form" onSubmit={createNote}>
      <div className="template-tabs" role="tablist" aria-label="笔记模板">
        {([["blank", "空白笔记"], ["inbox", "快速写入 Inbox"], ["daily", "今日笔记"]] as const).map(([value, label]) => (
          <button aria-selected={template === value} className={template === value ? "is-selected" : ""} key={value} onClick={() => chooseTemplate(value)} role="tab" type="button">{label}</button>
        ))}
      </div>
      <label>标题<input autoFocus disabled={template === "daily"} onChange={(event) => { setTitle(event.target.value); if (template !== "daily") setContent(defaultContent(template, event.target.value)); }} placeholder="例如：学习计划" value={title} /></label>
      <label>文件夹<select value={folder} onChange={(event) => setFolder(event.target.value)}><option value="">根目录</option>{folders.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
      <label>初始内容<textarea aria-label="初始 Markdown 内容" onChange={(event) => setContent(event.target.value)} value={content} /></label>
      {status && <p className="form-error" role="alert">{status}</p>}
      <div className="editor-actions"><span className="count">创建后进入编辑器，可继续修改。</span><button disabled={saving} type="submit">{saving ? "创建中…" : "创建笔记"}</button></div>
    </form>
  );
}
