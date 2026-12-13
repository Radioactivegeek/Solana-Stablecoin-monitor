"use client";

import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";

export function CopyMarkdownButton({ markdown }: { markdown: string }) {
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState(false);

  async function copyMarkdown() {
    setCopied(false);
    setError(false);
    try {
      await navigator.clipboard.writeText(markdown);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setError(true);
    }
  }

  return (
    <div className="brief-copy-control">
      <Button type="button" onClick={copyMarkdown}>
        {copied ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}
        {copied ? "Copied Markdown" : "Copy Markdown"}
      </Button>
      <span className="brief-copy-feedback" aria-live="polite">
        {error ? "Clipboard unavailable; use the Markdown source below." : ""}
        {copied ? "Brief copied to clipboard." : ""}
      </span>
    </div>
  );
}
