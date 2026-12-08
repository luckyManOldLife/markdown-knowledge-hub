import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "Markdown Knowledge Hub",
  description: "A private, file-native Markdown knowledge base",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN">
      <body>
        <header className="topbar">
          <Link className="brand" href="/notes">
            Markdown Knowledge Hub
          </Link>
          <nav aria-label="Primary navigation">
            <Link href="/notes">Notes</Link>
            <Link className="nav-new-note" href="/new">+ New note</Link>
            <Link href="/trash">Trash</Link>
            <Link href="/ask">AI Ask</Link>
            <Link href="/settings/models">Models</Link>
          </nav>
        </header>
        <main className="shell">{children}</main>
      </body>
    </html>
  );
}
