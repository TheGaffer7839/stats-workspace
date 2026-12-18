import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "./globals.css";

export const metadata: Metadata = {
  title: "Breakpoint — Under what conditions does a claim stop being true?",
  description:
    "An adversarial statistical workbench: retrieve evidence, calculate independently and compose an interactive OpenUI workspace where assumptions are sliders.",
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
