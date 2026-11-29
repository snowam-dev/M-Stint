import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "M-Stint | Live Motorsport Timing",
  description:
    "Real-time motorsport telemetry dashboard and WebSocket timing tower for F1, F2, F3, MotoGP, WEC, WRC, and NASCAR.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-black text-[#ededed] antialiased selection:bg-white selection:text-black">
        {children}
      </body>
    </html>
  );
}
