import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import { Waves } from "lucide-react";
import { BottomUtilityNav } from "@/components/BottomUtilityNav";
import { LastUpdated } from "@/components/LastUpdated";
import { SiteNavigation } from "@/components/SiteNavigation";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "Solana Peg-Health Monitor",
    template: "%s · Solana Peg-Health Monitor",
  },
  description: "Attributable Solana stablecoin peg and liquidity health observations.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">
        <div className="app-shell">
          <header className="topbar">
            <Link className="brand-lockup" href="/" aria-label="Solana Peg-Health Monitor home">
              <span className="brand-mark"><Waves size={18} strokeWidth={2.2} aria-hidden="true" /></span>
              <span className="brand-name">Solana Peg-Health Monitor</span>
            </Link>
            <SiteNavigation />
            <LastUpdated />
          </header>
          <div className="app-content">{children}</div>
          <BottomUtilityNav />
          <footer className="site-footer">
            <div className="footer-credit">
              <strong>Data by <a href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">CoinGecko API</a></strong>
              <span>Gauntlet / Chaos Labs–aligned six-pillar model · Solana public RPC</span>
            </div>
            <span className="footer-note">Read-only monitoring · Estimates are not executable quotes</span>
          </footer>
        </div>
      </body>
    </html>
  );
}
