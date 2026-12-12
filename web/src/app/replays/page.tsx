import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import replayData from "@/data/replays.json";
import { ReplaysExplorer, type ReplayDocument } from "@/components/ReplaysExplorer";

export const metadata: Metadata = { title: "Event Replays" };

export default function ReplaysPage() {
  const initialDocument = {
    ...replayData,
    attribution: "Data by CoinGecko API",
  } as unknown as ReplayDocument;

  return (
    <main className="workspace">
      <Link className="back-link" href="/">
        <ArrowLeft size={15} aria-hidden="true" /> Overview
      </Link>
      <header className="page-heading">
        <div>
          <p className="page-kicker">Historical validation</p>
          <h1>Event Replays</h1>
          <p className="page-description">
            Timestamped Solana depeg episodes replayed through production scoring rules with threshold bands and alert triggers.
          </p>
        </div>
      </header>
      <ReplaysExplorer initialDocument={initialDocument} />
    </main>
  );
}
