import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "AGENT OS | AI Workforce Command Center",
  description: "A secure operating system for coordinating AI agents and business workflows.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>{children}</body>
    </html>
  );
}

