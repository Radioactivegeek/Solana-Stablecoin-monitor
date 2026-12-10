import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { ReplaysExplorer } from "@/components/ReplaysExplorer";

export const metadata: Metadata = { title: "Event Replays" };

export default function ReplaysPage() {
  return (
    <main className="workspace">
      <Link className="back-link" href="/"><ArrowLeft size={15} aria-hidden="true" /> Overview</Link>
      <header className="page-heading">
        <div>
          <p className="page-kicker">Historical validation</p>
          <h1>Event Replays</h1>
          <p className="page-description">For depeg risk analysts: timestamped Solana observations replayed through production scoring rules, with evidence gaps and economic mechanism lessons made explicit.</p>
        </div>
      </header>
      <ReplaysExplorer />
      <p className="attribution-line">Data by CoinGecko API <span>·</span> Supporting verification: Pyth Hermes and Helius Solana RPC.</p>
    </main>
  );
}
