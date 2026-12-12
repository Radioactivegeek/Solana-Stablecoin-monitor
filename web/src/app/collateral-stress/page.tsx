import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { CollateralStressScanner } from "@/components/WalletExposureScanner";

export const metadata: Metadata = { title: "Collateral Stress" };

export default function CollateralStressPage() {
  return (
    <main className="workspace">
      <Link className="back-link" href="/">
        <ArrowLeft size={15} aria-hidden="true" /> Overview
      </Link>
      <header className="page-heading">
        <div>
          <p className="page-kicker">Protocol reserve &amp; collateral analysis</p>
          <h1>Collateral Stress</h1>
          <p className="page-description">
            Paste a public Solana reserve or vault address to model -1% / -3% / -5% / -10% stablecoin depeg haircuts.
          </p>
        </div>
      </header>
      <CollateralStressScanner />
      <p className="attribution-line">
        Data by CoinGecko API <span>·</span> Read-only reserve balances from the Solana public RPC
      </p>
    </main>
  );
}
