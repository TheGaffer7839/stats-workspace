import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "./globals.css";

export const metadata: Metadata = {
  title: "Instrument Lab — AI Statistical Research Workspace",
  description:
    "Dark instrument-grade statistical research workspace with provenance and multiplicity integrity.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${GeistSans.variable} ${GeistMono.variable} dark h-full antialiased`}
    >
      <body className="h-full overflow-hidden bg-bg-0 text-text-hi selection:bg-accent/25 selection:text-text-hi">
        {children}
      </body>
    </html>
  );
}
