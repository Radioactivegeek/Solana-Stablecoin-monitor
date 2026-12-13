import "server-only";

import { resolve } from "node:path";
import postgres, { type Sql } from "postgres";
import { config } from "dotenv";

let client: Sql | undefined;

function decodeCredential(value: string): string {
  const safeEscapes = value.replace(/%(?![0-9a-f]{2})/gi, "%25");
  return safeEscapes.replace(/(?:%[0-9a-f]{2})+/gi, (escaped) =>
    Buffer.from(escaped.replaceAll("%", ""), "hex").toString("utf8"),
  );
}

function getDatabaseUrl(): string {
  if (!process.env.DATABASE_URL) {
    config({ path: resolve(process.cwd(), "..", ".env"), override: false, quiet: true });
  }

  const rawUrl = process.env.DATABASE_URL;
  if (!rawUrl) {
    throw new Error("DATABASE_URL is not configured.");
  }

  let url: URL;
  try {
    url = new URL(rawUrl);
  } catch {
    throw new Error("DATABASE_URL is not a valid PostgreSQL URL.");
  }

  if (
    !["postgres:", "postgresql:"].includes(url.protocol) ||
    !url.hostname ||
    url.port !== "6543"
  ) {
    throw new Error("DATABASE_URL must use the Supabase transaction pooler on port 6543.");
  }

  // Match the collector's tolerant unquote/quote normalization for literal percent signs.
  url.username = decodeCredential(url.username);
  url.password = decodeCredential(url.password);

  return url.toString();
}

export function getDb(): Sql {
  if (!client) {
    client = postgres(getDatabaseUrl(), {
      ssl: "require",
      prepare: false,
      max: 2,
      connect_timeout: 10,
      idle_timeout: 20,
    });
  }
  return client;
}
