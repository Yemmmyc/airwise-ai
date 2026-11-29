import { expect, test } from "@playwright/test";
import {
  buildMockAirQualityResponse,
  installMockApi,
} from "./fixtures/mockApi";

test.describe("Stale-Cache Provenance & Rate-Limit UI Transparency", () => {
  test("1. Fresh provider response displays LIVE MODEL and never STALE CACHED", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    await page.goto("/");

    await expect(
      page.getByRole("heading", { name: /Lagos, Nigeria Air Quality Dashboard/i })
    ).toBeVisible();
    await expect(page.getByText("LIVE MODEL", { exact: true }).first()).toBeVisible();
    await expect(page.getByTestId("map-freshness-badge")).toHaveText("LIVE MODEL");
    await expect(page.getByText("STALE CACHED", { exact: true })).toHaveCount(0);

    // Predictive intelligence section no longer hardcodes "300s Live Cache Hit"
    const intelligenceSection = page.locator("#section-intelligence");
    await expect(intelligenceSection.getByText(/300s Live Cache Hit/i)).toHaveCount(0);

    expect(pageErrors).toEqual([]);
  });

  test("2. Backend stale_fallback=true displays STALE CACHED with original timestamp and never LIVE MODEL", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    // Override live /api/v1/air-quality with HTTP 200 stale_fallback=true
    await page.route("**/api/v1/air-quality?*", async (route) => {
      const url = new URL(route.request().url());
      const locId = url.searchParams.get("location_id") ?? "lagos-ng";
      const base = buildMockAirQualityResponse(locId);
      const stalePayload = {
        ...base,
        observation_time: "2026-11-28T07:00",
        retrieval_time: "2026-11-28T07:05:00Z",
        provenance: {
          ...base.provenance,
          cache_hit: true,
          stale_fallback: true,
          fallback_reason:
            "Open-Meteo Air Quality API rate limit exceeded (HTTP 429). Serving previously retrieved cached data.",
        },
      };
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(stalePayload),
      });
    });

    await page.goto("/");

    await expect(
      page.getByRole("heading", { name: /Lagos, Nigeria Air Quality Dashboard/i })
    ).toBeVisible();

    // Must display STALE CACHED in sidebar, banner, alert, and map
    await expect(page.getByText("STALE CACHED", { exact: true }).first()).toBeVisible();
    await expect(page.getByTestId("map-freshness-badge")).toHaveText("STALE CACHED");
    await expect(page.getByText(/2026-11-28T07:00/).first()).toBeVisible();
    await expect(page.getByText(/HTTP 429/i).first()).toBeVisible();

    // Must NEVER label stale fallback as LIVE MODEL or contradictory LIVE PROVIDER DATA
    await expect(page.getByText("LIVE MODEL", { exact: true })).toHaveCount(0);
    await expect(page.getByText(/CACHED \/ STALE — LIVE PROVIDER DATA/i)).toHaveCount(0);
    await expect(page.getByText("Cached Model", { exact: true })).toHaveCount(0);

    // Pollutant cards must show Stale Cached badge
    const pm25Card = page
      .locator("#section-pollutants")
      .getByRole("article", { name: /PM2\.5 measurement card/i });
    await expect(pm25Card.getByText("Stale Cached")).toBeVisible();

    expect(pageErrors).toEqual([]);
  });

  test("3. HTTP 429 with no valid fallback displays DATA UNAVAILABLE", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    await page.route("**/api/v1/air-quality?*", async (route) => {
      const url = new URL(route.request().url());
      const locId = url.searchParams.get("location_id") ?? "lagos-ng";
      await route.fulfill({
        status: 429,
        contentType: "application/json",
        body: JSON.stringify({
          detail: {
            error_code: "provider_rate_limited",
            message:
              "Open-Meteo Air Quality API rate limit exceeded (HTTP 429). No demo values were substituted.",
            location_id: locId,
            data_mode: "unavailable",
            is_demo_data: false,
          },
        }),
      });
    });

    await page.goto("/");

    await expect(page.getByText("DATA UNAVAILABLE", { exact: true }).first()).toBeVisible();
    await expect(page.getByTestId("map-freshness-badge")).toHaveText("DATA UNAVAILABLE");
    await expect(page.getByText("LIVE MODEL", { exact: true })).toHaveCount(0);

    expect(pageErrors).toEqual([]);
  });

  test("4. Mixed city freshness displays MIXED FRESHNESS globally and accurate per-city badges", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    await page.route("**/api/v1/air-quality?*", async (route) => {
      const url = new URL(route.request().url());
      const locId = url.searchParams.get("location_id") ?? "lagos-ng";

      if (locId === "nairobi-ke") {
        await route.fulfill({
          status: 429,
          contentType: "application/json",
          body: JSON.stringify({
            detail: {
              error_code: "provider_rate_limited",
              message: "Rate limited (HTTP 429)",
              location_id: locId,
              data_mode: "unavailable",
              is_demo_data: false,
            },
          }),
        });
        return;
      }

      const base = buildMockAirQualityResponse(locId);
      if (locId === "abuja-ng") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            ...base,
            provenance: {
              ...base.provenance,
              cache_hit: true,
              stale_fallback: true,
              fallback_reason: "Abuja served from stale cache (HTTP 429)",
            },
          }),
        });
        return;
      }

      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...base,
          provenance: {
            ...base.provenance,
            stale_fallback: false,
            fallback_reason: null,
          },
        }),
      });
    });

    await page.goto("/");

    // Global map badge must reflect mixed freshness (never misleading global LIVE MODEL)
    await expect(page.getByTestId("map-freshness-badge")).toHaveText("MIXED FRESHNESS");

    const mapSection = page.locator("#section-map");
    // Abuja button displays STALE CACHED
    await expect(
      mapSection.getByRole("button", { name: /Abuja, Nigeria/i }).getByText("STALE CACHED")
    ).toBeVisible();
    // Nairobi button displays DATA UNAVAILABLE
    await expect(
      mapSection.getByRole("button", { name: /Nairobi, Kenya/i }).getByText("DATA UNAVAILABLE")
    ).toBeVisible();

    expect(pageErrors).toEqual([]);
  });

  test("5. Numeric zero remains a valid displayed measurement (never DATA UNAVAILABLE)", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    await page.route("**/api/v1/air-quality?*", async (route) => {
      const url = new URL(route.request().url());
      const locId = url.searchParams.get("location_id") ?? "lagos-ng";
      const base = buildMockAirQualityResponse(locId);
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...base,
          aqi: { ...base.aqi, value: 0, band: "Good", status: "available" },
          pm2_5: { ...base.pm2_5, value: 0, status: "available" },
          so2: { ...base.so2, value: 0, status: "available" },
        }),
      });
    });

    await page.goto("/");

    const pm25Card = page
      .locator("#section-pollutants")
      .getByRole("article", { name: /PM2\.5 measurement card/i });
    await expect(pm25Card.getByText(/^0(\.0)?$/)).toBeVisible();
    await expect(pm25Card.getByText(/DATA UNAVAILABLE/i)).toHaveCount(0);

    expect(pageErrors).toEqual([]);
  });

  test("6. Demo Mode does not inherit live stale-cache provenance", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    await page.route("**/api/v1/air-quality?*", async (route) => {
      const url = new URL(route.request().url());
      const locId = url.searchParams.get("location_id") ?? "lagos-ng";
      const base = buildMockAirQualityResponse(locId);
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...base,
          provenance: {
            ...base.provenance,
            cache_hit: true,
            stale_fallback: true,
            fallback_reason: "HTTP 429 rate limited",
          },
        }),
      });
    });

    await page.goto("/");
    await expect(page.getByText("STALE CACHED", { exact: true }).first()).toBeVisible();

    await page.getByRole("button", { name: /Use Demo Data Mode/i }).click();

    await expect(page.getByText("DEMO / SAMPLE", { exact: true })).toBeVisible();
    await expect(page.getByText("STALE CACHED", { exact: true })).toHaveCount(0);

    expect(pageErrors).toEqual([]);
  });

  test("7. Switching from a stale city to a fresh city updates cleanly without stale leakage", async ({
    page,
  }) => {
    const pageErrors: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));

    await installMockApi(page);
    await page.route("**/api/v1/air-quality?*", async (route) => {
      const url = new URL(route.request().url());
      const locId = url.searchParams.get("location_id") ?? "lagos-ng";
      const base = buildMockAirQualityResponse(locId);
      const isLagos = locId === "lagos-ng";
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...base,
          provenance: {
            ...base.provenance,
            cache_hit: isLagos,
            stale_fallback: isLagos,
            fallback_reason: isLagos ? "Lagos rate limited (HTTP 429)" : null,
          },
        }),
      });
    });

    await page.goto("/");
    await expect(page.getByText("STALE CACHED", { exact: true }).first()).toBeVisible();

    // Switch to Abuja (which is fresh LIVE MODEL)
    await page.getByLabel(/Monitored Urban Location/i).selectOption("abuja-ng");
    await expect(
      page.getByRole("heading", { name: /Abuja, Nigeria Air Quality Dashboard/i })
    ).toBeVisible();
    await expect(page.getByText("LIVE MODEL", { exact: true }).first()).toBeVisible();
    await expect(page.getByText(/Lagos rate limited/i)).toHaveCount(0);

    expect(pageErrors).toEqual([]);
  });
});
