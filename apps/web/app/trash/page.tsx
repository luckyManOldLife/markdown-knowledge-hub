import Link from "next/link";
import { listTrash } from "../../lib/api";
import RestoreTrashButton from "./restore-trash-button";

export const dynamic = "force-dynamic";

export default async function TrashPage() {
  const entries = await listTrash();

  return (
    <section>
      <div className="page-heading">
        <div>
          <p className="eyebrow">Soft delete</p>
          <h1>回收站</h1>
        </div>
        <Link className="button secondary-button" href="/notes">
          返回 Notes
        </Link>
      </div>

      {entries.length === 0 ? (
        <div className="empty-state">
          <h2>回收站为空</h2>
          <p>删除笔记时会先移动到这里，不直接删除 Vault 原始数据。</p>
        </div>
      ) : (
        <div className="trash-list">
          {entries.map((entry) => (
            <article className="trash-row" key={entry.trash_id}>
              <div>
                <h2>{entry.path}</h2>
                <p>
                  删除时间：{new Date(entry.deleted_at).toLocaleString("zh-CN")} ·{" "}
                  {entry.size} bytes
                </p>
                <small>{entry.trash_id}</small>
              </div>
              <RestoreTrashButton trashId={entry.trash_id} />
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
