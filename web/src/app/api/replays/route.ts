import replayData from "@/data/replays.json";
import { apiJson, logApiFailure } from "@/lib/api-response";

export const dynamic = "force-dynamic";

export async function GET(): Promise<Response> {
  try {
    return apiJson({
      ...replayData,
      attribution: "Data by CoinGecko API",
    });
  } catch (error) {
    logApiFailure("/api/replays", error);
    return apiJson(
      {
        error: "Replay data is temporarily unavailable.",
        attribution: "Data by CoinGecko API",
      },
      500,
    );
  }
}
