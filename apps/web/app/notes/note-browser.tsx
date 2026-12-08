"use client";

import type { CSSProperties } from "react";
import { useMemo, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ChevronDown,
  ChevronRight,
  FileText,
  Folder,
  FolderOpen,
  Library,
  Pin,
} from "lucide-react";
import type { NoteSummary } from "../../lib/api";
import { encodeNotePath } from "../../lib/note-path";
import GlobalSearch from "./global-search";

type FolderNode = {
  name: string;
  path: string;
  folders: Map<string, FolderNode>;
  notes: NoteSummary[];
};

type NoteBrowserProps = {
  initialFolder: string;
  notes: NoteSummary[];
};

function createRoot(): FolderNode {
  return { name: "All notes", path: "", folders: new Map(), notes: [] };
}

function buildTree(notes: NoteSummary[]): FolderNode {
  const root = createRoot();

  for (const note of notes) {
    const segments = note.path.split("/");
    const fileName = segments.pop();
    if (!fileName) continue;

    let node = root;
    let currentPath = "";
    for (const segment of segments) {
      currentPath = currentPath ? currentPath + "/" + segment : segment;
      let child = node.folders.get(segment);
      if (!child) {
        child = { name: segment, path: currentPath, folders: new Map(), notes: [] };
        node.folders.set(segment, child);
      }
      node = child;
    }
    node.notes.push(note);
  }

  return root;
}

function sortedFolders(node: FolderNode): FolderNode[] {
  return [...node.folders.values()].sort((left, right) =>
    left.name.localeCompare(right.name, "zh-CN"),
  );
}

function sortedNotes(notes: NoteSummary[]): NoteSummary[] {
  return [...notes].sort((left, right) =>
    left.title.localeCompare(right.title, "zh-CN"),
  );
}

function noteCount(node: FolderNode): number {
  return (
    node.notes.length +
    [...node.folders.values()].reduce((total, child) => total + noteCount(child), 0)
  );
}

function folderPaths(node: FolderNode, paths = new Set<string>()): Set<string> {
  for (const child of node.folders.values()) {
    paths.add(child.path);
    folderPaths(child, paths);
  }
  return paths;
}

function noteHref(path: string): string {
  return "/notes/" + encodeNotePath(path);
}

function TreeFile({ note, depth }: { note: NoteSummary; depth: number }) {
  return (
    <Link
      className="tree-file"
      href={noteHref(note.path)}
      style={{ "--tree-depth": depth } as CSSProperties}
      title={note.path}
    >
      <FileText aria-hidden="true" size={15} strokeWidth={1.8} />
      <span>{note.title}</span>
    </Link>
  );
}

type TreeFolderProps = {
  depth: number;
  expanded: Set<string>;
  node: FolderNode;
  onSelect: (path: string) => void;
  onToggle: (path: string) => void;
  selectedFolder: string;
};

function TreeFolder({
  depth,
  expanded,
  node,
  onSelect,
  onToggle,
  selectedFolder,
}: TreeFolderProps) {
  const isExpanded = expanded.has(node.path);
  const isSelected = selectedFolder === node.path;

  return (
    <div>
      <div
        className="tree-folder-row"
        style={{ "--tree-depth": depth } as CSSProperties}
      >
        <button
          aria-label={(isExpanded ? "Collapse " : "Expand ") + node.name}
          className="tree-toggle"
          onClick={() => onToggle(node.path)}
          type="button"
        >
          {isExpanded ? (
            <ChevronDown aria-hidden="true" size={15} />
          ) : (
            <ChevronRight aria-hidden="true" size={15} />
          )}
        </button>
        <button
          aria-current={isSelected ? "page" : undefined}
          className={"tree-folder-label" + (isSelected ? " is-selected" : "")}
          onClick={() => onSelect(node.path)}
          type="button"
        >
          {isExpanded ? (
            <FolderOpen aria-hidden="true" size={16} strokeWidth={1.8} />
          ) : (
            <Folder aria-hidden="true" size={16} strokeWidth={1.8} />
          )}
          <span>{node.name}</span>
          <span className="tree-count">{noteCount(node)}</span>
        </button>
      </div>
      {isExpanded && (
        <div>
          {sortedFolders(node).map((child) => (
            <TreeFolder
              depth={depth + 1}
              expanded={expanded}
              key={child.path}
              node={child}
              onSelect={onSelect}
              onToggle={onToggle}
              selectedFolder={selectedFolder}
            />
          ))}
          {sortedNotes(node.notes).map((note) => (
            <TreeFile depth={depth + 1} key={note.path} note={note} />
          ))}
        </div>
      )}
    </div>
  );
}

function folderContainsNote(folder: string, notePath: string): boolean {
  return !folder || notePath.startsWith(folder + "/");
}

function folderLabel(folder: string): string {
  return folder ? folder.split("/").at(-1) ?? folder : "All notes";
}

type NoteSort = "title" | "updated";

const PINNED_NOTES_KEY = "mkh:pinned-notes";

function pinnedNotesSnapshot(): string {
  if (typeof window === "undefined") return "";
  return window.localStorage.getItem(PINNED_NOTES_KEY) ?? "";
}

function subscribePinnedNotes(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => undefined;
  window.addEventListener("storage", onChange);
  return () => window.removeEventListener("storage", onChange);
}

export default function NoteBrowser({ initialFolder, notes }: NoteBrowserProps) {
  const router = useRouter();
  const tree = useMemo(() => buildTree(notes), [notes]);
  const availableFolders = useMemo(() => folderPaths(tree), [tree]);
  const safeInitialFolder = availableFolders.has(initialFolder) ? initialFolder : "";
  const [selectedFolder, setSelectedFolder] = useState(safeInitialFolder);
  const [expanded, setExpanded] = useState<Set<string>>(
    () => new Set(availableFolders),
  );
  const [selectedTag, setSelectedTag] = useState("");
  const [sortMode, setSortMode] = useState<NoteSort>("title");
  const pinnedSnapshot = useSyncExternalStore(
    subscribePinnedNotes,
    pinnedNotesSnapshot,
    () => "",
  );
  const pinnedNotes = useMemo(
    () => new Set(pinnedSnapshot ? pinnedSnapshot.split("\n").filter(Boolean) : []),
    [pinnedSnapshot],
  );
  const availableTags = useMemo(() => {
    const counts = new Map<string, number>();
    for (const note of notes) {
      for (const tag of note.tags) counts.set(tag, (counts.get(tag) ?? 0) + 1);
    }
    return [...counts.entries()].sort(([left], [right]) =>
      left.localeCompare(right, "zh-CN"),
    );
  }, [notes]);
  const visibleNotes = useMemo(() => {
    const filtered = notes.filter((note) => {
      if (!folderContainsNote(selectedFolder, note.path)) return false;
      if (selectedTag === "__uncategorized__") return note.tags.length === 0;
      return !selectedTag || note.tags.includes(selectedTag);
    });
    return filtered.sort((left, right) => {
      const pinnedDifference = Number(pinnedNotes.has(right.path)) - Number(pinnedNotes.has(left.path));
      if (pinnedDifference !== 0) return pinnedDifference;
      return sortMode === "updated"
        ? new Date(right.updated_at).getTime() - new Date(left.updated_at).getTime()
        : left.title.localeCompare(right.title, "zh-CN");
    });
  }, [notes, pinnedNotes, selectedFolder, selectedTag, sortMode]);
  const breadcrumbs = selectedFolder ? selectedFolder.split("/") : [];

  function selectFolder(path: string) {
    setSelectedFolder(path);
    if (path) {
      router.replace("/notes?folder=" + encodeURIComponent(path), { scroll: false });
    } else {
      router.replace("/notes", { scroll: false });
    }
  }

  function toggleFolder(path: string) {
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  function togglePinned(path: string) {
    const next = new Set(pinnedNotes);
    if (next.has(path)) next.delete(path);
    else next.add(path);
    window.localStorage.setItem(PINNED_NOTES_KEY, [...next].join("\n"));
    window.dispatchEvent(new Event("storage"));
  }

  return (
    <section className="notes-browser">
      <aside className="folder-panel">
        <div className="folder-panel-heading">
          <span>Library</span>
          <span>{notes.length}</span>
        </div>
        <nav aria-label="Knowledge base folders" className="folder-tree">
          <button
            aria-current={!selectedFolder ? "page" : undefined}
            className={"tree-root" + (!selectedFolder ? " is-selected" : "")}
            onClick={() => selectFolder("")}
            type="button"
          >
            <Library aria-hidden="true" size={16} strokeWidth={1.8} />
            <span>All notes</span>
            <span className="tree-count">{notes.length}</span>
          </button>
          {sortedFolders(tree).map((folder) => (
            <TreeFolder
              depth={0}
              expanded={expanded}
              key={folder.path}
              node={folder}
              onSelect={selectFolder}
              onToggle={toggleFolder}
              selectedFolder={selectedFolder}
            />
          ))}
          {sortedNotes(tree.notes).map((note) => (
            <TreeFile depth={0} key={note.path} note={note} />
          ))}
        </nav>
      </aside>

      <div className="notes-panel">
        <GlobalSearch />
        <nav aria-label="Current folder" className="breadcrumbs">
          <button onClick={() => selectFolder("")} type="button">
            Notes
          </button>
          {breadcrumbs.map((part, index) => {
            const path = breadcrumbs.slice(0, index + 1).join("/");
            return (
              <span key={path}>
                <ChevronRight aria-hidden="true" size={14} />
                <button onClick={() => selectFolder(path)} type="button">
                  {part}
                </button>
              </span>
            );
          })}
        </nav>
        <div className="page-heading notes-heading">
          <div>
            <p className="eyebrow">Private wiki</p>
            <h1>{folderLabel(selectedFolder)}</h1>
          </div>
          <span className="count">{visibleNotes.length} notes</span>
        </div>
        <div className="notes-filters" aria-label="Note filters">
          <label>
            <span>标签</span>
            <select
              aria-label="按标签筛选"
              value={selectedTag}
              onChange={(event) => setSelectedTag(event.target.value)}
            >
              <option value="">全部标签</option>
              {availableTags.map(([tag, count]) => (
                <option key={tag} value={tag}>{tag} ({count})</option>
              ))}
              <option value="__uncategorized__">未分类 ({notes.filter((note) => note.tags.length === 0).length})</option>
            </select>
          </label>
          <label>
            <span>排序</span>
            <select
              aria-label="笔记排序"
              value={sortMode}
              onChange={(event) => setSortMode(event.target.value as NoteSort)}
            >
              <option value="title">标题</option>
              <option value="updated">最近修改</option>
            </select>
          </label>
          {(selectedTag || sortMode !== "title") && (
            <button
              className="filter-reset"
              onClick={() => { setSelectedTag(""); setSortMode("title"); }}
              type="button"
            >
              清除筛选
            </button>
          )}
        </div>

        {visibleNotes.length === 0 ? (
          <div className="empty-state">
            <h2>No Markdown notes found</h2>
            <p>Add a file to this folder in Obsidian and refresh the page.</p>
          </div>
        ) : (
          <div className="note-list">
            {visibleNotes.map((note) => (
              <Link className="note-row" href={noteHref(note.path)} key={note.path}>
                <div>
                  <h2>{note.title}</h2>
                  <p>{note.path}</p>
                </div>
                <div className="note-meta">
                  {note.tags.length > 0 && (
                    <span>{note.tags.slice(0, 3).join(" · ")}</span>
                  )}
                  <div className="note-meta-bottom">
                    <time dateTime={note.updated_at}>
                      {new Intl.DateTimeFormat("en", {
                        dateStyle: "medium",
                      }).format(new Date(note.updated_at))}
                    </time>
                    <button
                      aria-label={pinnedNotes.has(note.path) ? "取消置顶" : "置顶笔记"}
                      aria-pressed={pinnedNotes.has(note.path)}
                      className={"pin-note" + (pinnedNotes.has(note.path) ? " is-pinned" : "")}
                      onClick={(event) => { event.preventDefault(); event.stopPropagation(); togglePinned(note.path); }}
                      title={pinnedNotes.has(note.path) ? "取消置顶" : "置顶笔记"}
                      type="button"
                    >
                      <Pin aria-hidden="true" size={15} />
                    </button>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
