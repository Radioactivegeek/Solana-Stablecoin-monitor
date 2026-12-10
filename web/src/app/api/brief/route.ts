import { getWeeklyBrief } from "@/lib/brief";
import { logApiFailure } from "@/lib/api-response";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const NO_STORE = "no-store, private, max-age=0";

export async function GET(): Promise<Response> {
  try {
    return Response.json(await getWeeklyBrief(), {
      headers: { "Cache-Control": NO_STORE, Pragma: "no-cache" },
    });
  } catch (error) {
    logApiFailure("/api/brief", error);
    return Response.json(
      {
        error: "The live treasury brief is temporarily unavailable.",
        attribution: "Data by CoinGecko API",
      },
      {
        status: 503,
        headers: { "Cache-Control": NO_STORE, Pragma: "no-cache" },
      },
    );
  }
}
