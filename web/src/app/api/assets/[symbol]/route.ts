import { getAssetData } from "@/lib/data";
import { apiError, apiJson, logApiFailure } from "@/lib/api-response";

export const dynamic = "force-dynamic";

export async function GET(
  _request: Request,
  { params }: { params: Promise<{ symbol: string }> },
) {
  try {
    const { symbol } = await params;
    const result = await getAssetData(symbol);
    return result
      ? apiJson(result)
      : apiError(404, "Stablecoin symbol was not found.");
  } catch (error) {
    logApiFailure("/api/assets/[symbol]", error);
    return apiError(503, "Asset data is temporarily unavailable.");
  }
}
