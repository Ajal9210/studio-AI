import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const revalidate = 0;

export async function GET() {
  const apiBaseUrl = (
    process.env.STUDIO_API_BASE_URL ||
    "https://studio-ai-api-beta-l695.onrender.com"
  ).replace(/\\/$/, "");

  return NextResponse.json(
    {
      service: "studio-ai",
      config_version: 1,
      api_base_url: apiBaseUrl,
    },
    {
      headers: {
        "Cache-Control": "no-store, max-age=0",
        "X-Content-Type-Options": "nosniff",
      },
    },
  );
}
