import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "AI Research Assistant",
  description: "A private, browser-only academic research workspace. PDFs stay on your device.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <head>
        <meta httpEquiv="refresh" content="0;url=/app.html" />
        <meta name="referrer" content="no-referrer" />
      </head>
      <body>{children}</body>
    </html>
  );
}
