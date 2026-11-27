import type { Metadata } from "next";
import localFont from "next/font/local";
import { AsciiBackground } from "@/components/ascii/background";
import { AsciiCursor } from "@/components/ascii/cursor";
import "./globals.css";

const jetbrainsMono = localFont({
  src: "./fonts/JetBrainsMono.woff2",
  weight: "100 800",
  variable: "--font-jetbrains",
});

export const metadata: Metadata = {
  title: "ascii-agent",
  description: "A personal multi-agent system with a website built entirely from ASCII.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={jetbrainsMono.variable}>
      <body className="min-h-dvh bg-bg font-mono text-fg">
        <AsciiBackground />
        <AsciiCursor />
        {children}
      </body>
    </html>
  );
}
