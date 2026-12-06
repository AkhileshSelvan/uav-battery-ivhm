import type { Metadata } from "next";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import "./globals.css";

export const metadata: Metadata = {
  title: "UAV Battery IVHM",
  description: "Integrated Health Monitoring System for a 12S UAV battery pack: live SoC, SoH, SoP, RUL with TreeSHAP explanations.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body className="min-h-screen bg-canvas text-ink-2 antialiased">{children}</body>
    </html>
  );
}
