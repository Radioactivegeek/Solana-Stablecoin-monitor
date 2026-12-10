import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { CollateralStressScanner } from "@/components/WalletExposureScanner";

export const metadata: Metadata = { title: "Collateral Stress" };

export default function CollateralStressPage() {
  return (
    <main className="workspace">
      <Link className="back-link" href="/"><ArrowLeft size={15} aria-hidden="true" /> Overview</Link>
      <header className="page-heading">
        <div>
          <p className="page-kicker">Protocol reserve &amp; collateral analysis</p>
          <h1>Collateral Stress</h1>
          <p className="page-description">
            For protocol treasuries, lending reserves, and collateral vaults. Paste a public Solana reserve address
            to model -1% / -3% / -5% / -10% stablecoin depeg haircuts across SPL Token and Token-2022 holdings.
          </p>
        </div>
      </header>
      <CollateralStressScanner />
      <p className="attribution-line">Data by CoinGecko API <span>·</span> Supporting reserve balances: Helius Solana RPC.</p>
    </main>
  );
}
