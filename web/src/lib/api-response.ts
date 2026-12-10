export const CACHE_CONTROL = "public, s-maxage=30, stale-while-revalidate=60";
export const COINGECKO_ATTRIBUTION = "Data by CoinGecko API";

export function apiJson(data: object, status = 200): Response {
  return Response.json(data, {
    status,
    headers: {
      "Cache-Control": CACHE_CONTROL,
    },
  });
}

export function apiError(status: number, message: string): Response {
  return apiJson(
    { error: message, attribution: COINGECKO_ATTRIBUTION },
    status,
  );
}

export function logApiFailure(route: string, error: unknown): void {
  const name = error instanceof Error ? error.name : "UnknownError";
  const candidateCode =
    typeof error === "object" && error !== null && "code" in error
      ? String(error.code)
      : "";
  const code = /^[A-Z0-9]{5}$/.test(candidateCode) ? ` code=${candidateCode}` : "";
  console.error(`[${route}] request failed (${name}${code})`);
}
