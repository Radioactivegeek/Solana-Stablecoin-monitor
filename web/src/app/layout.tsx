import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import Link from "next/link";
import { Waves } from "lucide-react";
import { BottomUtilityNav } from "@/components/BottomUtilityNav";
import { LastUpdated } from "@/components/LastUpdated";
import { MarketTicker } from "@/components/MarketTicker";
import { SiteNavigation } from "@/components/SiteNavigation";
import { TooltipProvider } from "@/components/ui/tooltip";
import "./globals.css";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    default: "Solana Peg-Health Monitor",
    template: "%s · Solana Peg-Health Monitor",
  },
  description: "Institutional Solana stablecoin peg, exit-depth, and protocol guardrail terminal.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable} dark h-full antialiased`}>
      <body className="min-h-full flex flex-col bg-background text-foreground font-sans">
        <TooltipProvider>
          <div className="app-shell">
            <header className="topbar">
              <Link className="brand-lockup" href="/" aria-label="Solana Peg-Health Monitor home">
                <span className="brand-mark">
                  <Waves size={18} strokeWidth={2.2} aria-hidden="true" />
                </span>
                <span className="brand-name">Solana Peg-Health Monitor</span>
              </Link>
              <SiteNavigation />
              <LastUpdated />
            </header>
            <MarketTicker />
            <div className="app-content">{children}</div>
            <BottomUtilityNav />
            <footer className="site-footer">
              <div className="footer-credit">
                <strong>
                  Data by{" "}
                  <a href="https://www.coingecko.com/en/api" target="_blank" rel="noreferrer">
                    CoinGecko API
                  </a>
                </strong>
                <span>Gauntlet / Chaos Labs–aligned six-pillar terminal</span>
              </div>
              <span className="footer-note">Read-only monitoring · Estimates are not executable quotes</span>
            </footer>
          </div>
        </TooltipProvider>
      </body>
    </html>
  );
}
