import type { Metadata, Viewport } from "next";
import "./globals.css";
import { Navbar } from "@/components/Navbar";

export const metadata: Metadata = {
  title: "Tile Showroom & Calculator",
  description: "Browse tiles, calculate straight-lay quantities, and download provisional quotations.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen flex flex-col pb-16 md:pb-0">
        <Navbar />
        <main className="flex-1 w-full max-w-6xl mx-auto px-4 py-4 md:py-6">{children}</main>
      </body>
    </html>
  );
}
