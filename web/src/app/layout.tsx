import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "M-Stint | Multi-Series Live Motorsport Timing",
  description:
    "Unified real-time live timing platform for F1, F2, F3, MotoGP, WEC, WRC, and NASCAR.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
