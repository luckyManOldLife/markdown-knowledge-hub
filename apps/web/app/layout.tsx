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
    <html lang="en">
      <body>
        <header className="topbar">
          <Link className="brand" href="/notes">
            Markdown Knowledge Hub
          </Link>
          <nav aria-label="Primary navigation">
            <Link href="/notes">Notes</Link>
          </nav>
        </header>
        <main className="shell">{children}</main>
      </body>
    </html>
  );
}
