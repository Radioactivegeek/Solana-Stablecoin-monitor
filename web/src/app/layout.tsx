import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import Link from "next/link";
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
    default: "Stablescene",
    template: "%s · Stablescene",
  },
  description: "Solana Stablecoin Risk & Liquidity Monitor",
  icons: {
    icon: "/logo.svg",
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable} dark h-full antialiased`}>
      <body className="min-h-full flex flex-col bg-background text-foreground font-sans">
        <TooltipProvider>
          <div className="app-shell">
            <header className="topbar">
              <Link
                className="brand-lockup"
                href="/"
                aria-label="Stablescene"
                title="Stablescene"
                style={{ width: "auto", padding: 0, border: "none", background: "transparent" }}
              >
                <img
                  src="/logo.svg"
                  alt="Stablescene"
                  className="block transition-opacity hover:opacity-90"
                  style={{ height: "32px", width: "auto", maxWidth: "none" }}
                />
              </Link>
              <SiteNavigation />
              <LastUpdated />
            </header>
            <div className="hatch-divider" aria-hidden="true" />
            <MarketTicker />
            <div className="app-content">{children}</div>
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
