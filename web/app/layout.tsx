import "./globals.css";

import type { Metadata, Viewport } from "next";
import { IBM_Plex_Mono, Inter, Noto_Sans_Arabic } from "next/font/google";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
// Bundled so Arabic letters join on every machine, not only where the system has an Arabic font.
const arabic = Noto_Sans_Arabic({ subsets: ["arabic"], variable: "--font-arabic", display: "swap" });
const plexMono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Teller | Rho-Bank support",
  description: "Rho-Bank customer support",
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#071a3a" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${arabic.variable} ${plexMono.variable}`}>
      <body>{children}</body>
    </html>
  );
}
