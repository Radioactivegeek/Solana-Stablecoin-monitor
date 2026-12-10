import { getMethodologyData } from "@/lib/data";
import { apiError, apiJson, logApiFailure } from "@/lib/api-response";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return apiJson(await getMethodologyData());
  } catch (error) {
    logApiFailure("/api/methodology", error);
    return apiError(503, "Methodology data is temporarily unavailable.");
  }
}
