export type NoteSummary = {
  path: string;
  title: string;
  tags: string[];
  updated_at: string;
  etag: string;
};

export type NoteDocument = NoteSummary & {
  content: string;
};

const apiBaseUrl =
  process.env.KNOWLEDGE_API_URL ?? "http://127.0.0.1:8000";

function encodeNotePath(path: string): string {
  return path
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
}

async function checkedFetch(
  input: string,
  init?: RequestInit,
): Promise<Response> {
  const response = await fetch(input, {
    ...init,
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error("Knowledge API request failed with " + response.status);
  }
  return response;
}

export async function listNotes(): Promise<NoteSummary[]> {
  const response = await checkedFetch(apiBaseUrl + "/api/notes");
  return response.json();
}

export async function getNote(path: string): Promise<NoteDocument> {
  const response = await checkedFetch(
    apiBaseUrl + "/api/notes/" + encodeNotePath(path),
  );
  return response.json();
}
