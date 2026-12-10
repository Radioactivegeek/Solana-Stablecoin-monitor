import { getOverviewData } from "@/lib/data";
import { apiError, apiJson, logApiFailure } from "@/lib/api-response";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    return apiJson(await getOverviewData());
  } catch (error) {
    logApiFailure("/api/overview", error);
    return apiError(503, "Overview data is temporarily unavailable.");
  }
}
