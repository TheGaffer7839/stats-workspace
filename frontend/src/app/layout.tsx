import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "./globals.css";

export const metadata: Metadata = {
  title: "Breakpoint — Every answer has a breaking point",
  description:
    "Investigate real claims, review live evidence, and discover exactly when changing your assumptions changes the answer.",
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
      data-theme="dark"
      suppressHydrationWarning
    >
      <head>
        {/* Apply the saved theme before first paint so the wrong one never flashes. */}
        <script dangerouslySetInnerHTML={{__html: `try{var t=localStorage.getItem("bp-theme");if(t==="light"){var d=document.documentElement;d.dataset.theme="light";d.classList.remove("dark")}}catch(e){}`}}/>
      </head>
      <body className="h-full overflow-hidden bg-bg-0 text-text-hi selection:bg-accent/25 selection:text-text-hi">
        {children}
      </body>
    </html>
  );
}
