import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "AI Research Assistant",
  description: "A private, local-first research workspace.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
