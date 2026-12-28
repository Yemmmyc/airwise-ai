# TRFM-001 — AIRWISE AI Healthy Baseline

**Project:** AIRWISE AI
**Ticket:** TRFM-001 — Capture the healthy baseline
**Environment:** Production (observation only; no changes made)
**Frontend:** https://frontend-lovat-rho-21.vercel.app/
**Backend:** https://airwise-ai-pwxq.onrender.com
**Test dates:** 27–28 December 2026
**Timezone:** Africa/Lagos (WAT, UTC+1)
**Git branch:** `feat/TRFM-001-capture-the-healthy-baseline-for-airwise-ai`

---

## 1. Purpose and scope

This document records the observed behavior of AIRWISE AI before any controlled fault exercises. This ticket is for read-only baseline capture. No production configuration, application code, or infrastructure changes are part of this activity.

The goal is to record what the application displays, what its requests return, the provenance and age of the data, response timings, and relevant application/platform logs. These observations will provide a reference for later troubleshooting exercises.

## 2. Healthy Baseline Principle

A healthy application must demonstrate that each major module works, returns meaningful results, displays the correct information and provenance, and updates according to its intended behavior.

## 3. Initial production network observations

Chrome DevTools Network showed the following completed requests:

| Request | HTTP status | Duration |
|---|---:|---:|
| Lagos air quality | 200 | 731 ms |
| Abuja air quality | 200 | 670 ms |
| Nairobi air quality | 200 | 695 ms |
| Accra air quality | 200 | 634 ms |
| Intelligence | 200 | 661 ms |
| History | 200 | 642 ms |
| Status | 200 | 615 ms |
| Health | 200 | 621 ms |
| Lagos air quality (second request) | 200 | 970 ms |
| Dashboard | 200 | 570 ms |

**Observed:** All ten requests shown in this capture completed with HTTP 200.

**Interpretation and limitation:** This is one observed set of request timings. It is not yet a controlled warm-request timing sample or a latency distribution. HTTP 200 confirms an HTTP-level successful response; by itself, it does not prove that every dependency is healthy or that provider data is fresh.

## 4. Lagos provider response — 27 December 2026

**Location:** Lagos, Nigeria
**Provider:** Open-Meteo Air Quality API (CAMS Global)

| Field | Observed value |
|---|---|
| HTTP status | 200 |
| Data mode | `live_model` |
| Data label | `LIVE PROVIDER DATA — MODEL-BASED ESTIMATE` |
| AQI | 124 |
| Observation time | `2026-12-27T21:00` (Africa/Lagos) |
| Retrieval time | `2026-12-27T20:13:02Z` |
| Timezone | `Africa/Lagos` |
| Classification | `current_model` |
| Model resolution | Approximately 0.4° / 45 km |
| Native model output | Three-hourly, interpolated to hourly API timestamps |

**Observation-age calculation:** 21:00 in Africa/Lagos is 20:00 UTC. The retrieval timestamp is 20:13:02 UTC. The model observation was therefore approximately **13 minutes old at retrieval**.

**Important limitation:** These are atmospheric model estimates, not direct measurements from physical roadside monitoring stations. The provider's native model output is three-hourly and is interpolated to hourly API timestamps.

## 5. Lagos provider response — 28 December 2026, 04:00 observation

**Location:** Lagos, Nigeria
**Provider:** Open-Meteo Air Quality API (CAMS Global)

| Field | Observed value |
|---|---|
| HTTP status | 200 |
| Data mode | `live_model` |
| Data label | `LIVE PROVIDER DATA — MODEL-BASED ESTIMATE` |
| Observation time | `2026-12-28T04:00` (Africa/Lagos) |
| Retrieval time | `2026-12-28T03:48:29Z` |
| Timezone | `Africa/Lagos` |
| Classification | `current_model` |
| AQI | 119 |
| PM2.5 | 21.9 µg/m³ |
| PM10 | 31.7 µg/m³ |
| NO2 | 3.7 µg/m³ |
| O3 | 67 µg/m³ |
| SO2 | 1.1 µg/m³ |

**Observation-age calculation:** 04:00 in Africa/Lagos is 03:00 UTC. The retrieval timestamp is 03:48:29 UTC. The model observation was therefore approximately **48 minutes 29 seconds old at retrieval**.

**Interpretation:** The API returned a successful response containing model-based air-quality data and identifying its provider, data mode, observation timestamp, retrieval timestamp, and pollutant values. The observation age is recorded as evidence; it is not automatically classified as a provider failure.

## 6. Dashboard loading and recovery observation

**Test date:** 28 December 2026
**Environment:** Production AIRWISE AI
**Location:** Lagos, Nigeria

### 6.1 Initial observation

The dashboard initially displayed:
- “Loading live model.”
- AQI as “Loading” / “Data Unavailable.”
- A message indicating that live model estimates were temporarily unavailable.

### 6.2 Subsequent observation

The dashboard subsequently recovered and displayed:
- Data status: `LIVE PROVIDER DATA — MODEL-BASED ESTIMATE`.
- US EPA AQI: 116.
- Model observation time: 28 December 2026, 05:00 (Africa/Lagos).
- UTC retrieval timestamp: 28 December 2026, 04:19:44 UTC.
- Provider: Open-Meteo Air Quality API (CAMS Global).

### 6.3 Network observations

Chrome DevTools Network showed successful HTTP 200 responses for observed requests, including:
- `air-quality?location_id=lagos-ng`
- `intelligence?location_id=lagos-ng`
- `history?location_id=lagos-ng`
- `status`
- `health`
- `dashboard?location=lagos-ng`

### 6.4 Interpretation and limitations

The browser received backend responses, and the dashboard recovered from its initial unavailable/loading state to display live provider model estimates.

The cause of the initial unavailable state has not been established. This observation does not establish continuous availability or prove that every dependency was healthy throughout the test.

### 6.5 Additional Observation — Automatic Recovery on Initial Page Load

**Test condition:** Production dashboard opened normally in Chrome. No manual refresh, button click, navigation, or other user interaction was performed between the initial loading state and successful data display.

**Initial state:**
- Dashboard displayed `LOADING LIVE MODEL`.
- AQI showed `Loading...` and `DATA UNAVAILABLE`.
- Live provider status reported that live model estimates were currently unavailable.
- Model observation time and UTC retrieval timestamp were unavailable.

**Recovered state:**
- Dashboard subsequently displayed Lagos AQI: **113**.
- Classification: **Unhealthy for Sensitive Groups**.
- Source: Open-Meteo Air Quality API (CAMS Global).
- Data type: Live provider data — model-based estimate.
- Model observation time: `2026-12-28T06:00` (Africa/Lagos).
- UTC retrieval timestamp: `2026-12-28T05:32:50Z`.

**Finding:** The dashboard recovered and displayed live model data without manual refresh or user interaction.

**Limitation:** Exact recovery duration and the cause of the initial unavailable state were not established. This observation does not, by itself, prove consistent availability.

## 7. Refresh behavior observations

### 7.1 Automatic/background refresh observation — approximately 60 seconds

**Test date:** 28 December 2026
**Browser tool:** Chrome DevTools → Network → Fetch/XHR

Observed:
- An initial Lagos air-quality request was visible.
- A second screenshot taken approximately 60 seconds later showed no additional Lagos air-quality request.
- The visible request list remained unchanged.

**Interpretation:** No automatic refresh was demonstrated during this approximately 60-second observation. This alone does not establish that automatic refresh is broken; the configured refresh interval was not established.

### 7.2 Automatic/background refresh observation — approximately two minutes

**Test date:** 28 December 2026
**Observation period:** Approximately two minutes

Test procedure:
- Opened Chrome DevTools after the dashboard had loaded.
- Selected Network → Fetch/XHR.
- Enabled Preserve log.
- Did not reload the browser or click “Refresh Live Model.”
- Observed network activity for approximately two minutes.

Observed:
- No new Fetch/XHR requests appeared during the observation period.
- Displayed AQI remained 116.
- Displayed model observation time remained 05:00 (Africa/Lagos).

**Interpretation:** No automatic API refresh was observed during this two-minute test. The configured refresh interval and implementation have not been inspected.

**Requirement/context:** Manual refresh is the intended refresh method for this application. Therefore, the absence of background requests during this short observation is not being recorded as a defect.

### 7.3 Manual browser refresh — latest Lagos response

**Test date:** 28 December 2026
**Refresh method:** Manual browser refresh (`Ctrl+R`)
**Location:** Lagos, Nigeria

After a manual browser reload, a new API response was observed. The user also confirmed that the dashboard displayed the updated AQI and observation time.

Observed response fields:

```json
{
  "classification": "current_model",
  "observation_time": "2026-12-28T06:00",
  "interval_seconds": 3600,
  "aqi": {
    "value": 113,
    "standard": "US EPA AQI (Open-Meteo Model Output)",
    "unit": "US AQI",
    "band": "Unhealthy for Sensitive Groups",
    "status": "available"
  },
  "pm2_5": {
    "code": "PM2.5",
    "parameter": "pm2_5",
    "name": "Fine Particulate Matter (<2.5 µm)",
    "value": 22,
    "unit": "µg/m³",
    "status": "available"
  },
  "pm10": {
    "code": "PM10",
    "parameter": "pm10",
    "name": "Coarse Particulate Matter (<10 µm)",
    "value": 31.1,
    "unit": "µg/m³",
    "status": "available"
  },
  "no2": {
    "code": "NO2",
    "parameter": "nitrogen_dioxide",
    "name": "Nitrogen Dioxide",
    "value": 10.1,
    "unit": "µg/m³",
    "status": "available"
  },
  "o3": {
    "code": "O3",
    "parameter": "ozone",
    "name": "Ground-Level Ozone",
    "value": 53,
    "unit": "µg/m³",
    "status": "available"
  },
  "so2": {
    "code": "SO2",
    "parameter": "sulphur_dioxide",
    "name": "Sulphur Dioxide",
    "value": 1.7,
    "unit": "µg/m³",
    "status": "available"
  }
}
```

Additional observed dashboard/API details:
- Dashboard AQI: 113.
- Model observation time: 06:00, 28 December 2026 (Africa/Lagos).
- Data provenance label: `LIVE PROVIDER DATA — MODEL-BASED ESTIMATE`.
- The browser reload triggered new API requests.

**Interpretation:** Manual browser refresh was observed to trigger new requests, and the dashboard displayed updated model data. This is evidence of the manual reload path, not evidence of automatic background polling.

**Evidence limitation:** A retrieval timestamp for this particular 06:00 response was not included in the captured details above. Do not infer one.

## 8. Evidence capture notes

When adding evidence:
1. Record the date, local time, timezone, environment, and test action.
2. Preserve exact UI labels and response values; do not paraphrase quoted status text.
3. Distinguish request status from application/dependency health.
4. Distinguish model observation time from API retrieval time.
5. Record the test conditions for timing measurements, including whether the request was warm or followed an idle period.
6. Redact credentials, tokens, cookies, API keys, and other secrets from screenshots and logs.
7. Do not make production changes or introduce faults as part of this baseline ticket.

## 9. Hourly Forecast — Expanded Table Verification

**Test environment:** Production frontend, Chrome browser.

**Location:** Lagos, Nigeria.

**Observed results:**
- Expanded forecast table opened successfully.
- 24 future hourly model records displayed.
- First forecast timestamp: `2026-12-28T07:00` (WAT).
- Last forecast timestamp: `2026-12-29T06:00` (WAT).
- All 24 records were classified as `hourly_forecast`.
- Displayed variables: US AQI, PM2.5, PM10, NO2, O3 and SO2.
- Historical model data was excluded from the forecast table.
- No missing values were apparent in the displayed records.

**AQI observations:**
- Initial forecast AQI: 110.
- Lowest forecast AQI: 87.
- Final forecast AQI: 93.
- The forecast initially declined before gradually increasing again.

**Finding:** The expanded hourly forecast table successfully displayed 24 future model points and their associated pollutant estimates.

**Limitation:** This confirms successful rendering and apparent completeness of the displayed records. It does not independently establish forecast accuracy or verify the underlying provider response.

**Source-code-confirmed resident-visible forecast labels:** Inspection of `frontend/src/components/DashboardClient.tsx` confirmed these exact strings in the forecast component:
- `HOURLY FORECAST (FUTURE MODEL POINTS ONLY)`
- `HISTORICAL MODEL DATA EXCLUDED ({historicalModelCount} earlier hours omitted)` — the number in parentheses is dynamically populated; the captured API response reported 10 earlier historical hours omitted.
- `Future Hourly Atmospheric Model Forecast — {activeLocation.display_name}`
- Individual cards use `+1h Forecast`, `+2h Forecast`, and subsequent hour offsets.

The component explains that only timestamps strictly later than the current model observation time are displayed and that hourly API intervals are interpolated from three-hourly CAMS Global model fields. These are source-code-confirmed labels and rendering rules; the source inspection alone does not prove which exact badge text was visible in every earlier screenshot.

## 10. Historical Trends — Expanded Table Verification

**Test environment:** Production frontend, Chrome browser.

**Location:** Lagos, Nigeria.

**Selected period:** December 21–27, 2026 (7 local days).

**Observed results:**
- Expanded historical data table opened successfully.
- Seven daily records were displayed.
- Each date contained 24 valid hourly records.
- Total expected hourly records: 168.
- Total populated hourly records: 168.
- Reported data completeness: 100%.
- Missing hourly records: 0.

**Summary statistics:**
- Seven-day average US AQI: 161.45.
- Peak hourly US AQI: 225, recorded December 21, 2026 at 00:00 WAT.
- Highest daily mean AQI: 217.71 on December 21.
- Lowest daily mean AQI: 126.58 on December 27.

**Displayed pollutant metrics:** Average PM2.5, PM10, NO2, O3 and SO2.

**Data provenance:** Open-Meteo Air Quality API using CAMS Global model data. Retrieval timestamp: `2026-12-28T05:32:49Z`.

**Finding:** The historical module successfully displayed seven daily records, associated pollutant statistics, and completeness information. All 168 expected hourly slots were reported as populated.

**Limitation:** This verifies the displayed historical data and reported completeness. It does not independently validate the accuracy of the underlying atmospheric model estimates.

**Observed historical provenance — 28 December 2026:** Chrome DevTools Network captured the production History API response for Lagos (`lagos-ng`). The response showed:

| Field | Observed value |
|---|---|
| `origin.storage_origin` | `fresh_provider_retrieval` |
| Resident-visible origin badge | `Fresh Upstream Retrieval` |
| `origin.cache_hit` | `false` |
| `origin.fallback_reason` | `null` |
| `origin.persisted_to_database` | `true` |
| `origin.served_from_persistence` | `false` |
| `data_mode` | `historical_model` |
| `is_demo_data` | `false` |
| `end_date` | `2026-12-27` |
| `retrieval_time` | `2026-12-28T15:59:42Z` |

The screenshot showed the `Fresh Upstream Retrieval` badge in the Historical Air Quality Trends panel and the matching `origin.storage_origin` value in the response preview. This is the observed healthy value for this capture. The fact that the response was also persisted to the database (`persisted_to_database: true`) does not mean it was served from persistence; `served_from_persistence` was `false`.

**Source-code-confirmed historical provenance label mappings:** Inspection of `frontend/src/components/HistoricalTrendsSection.tsx` confirmed these possible mappings:

| Storage origin | Exact UI label |
|---|---|
| `fresh_provider_retrieval` | `Fresh Upstream Retrieval` |
| `historical_cache` | `Historical In-Memory Cache` |
| `persisted_database_records` | `Persisted SQLite Records` |
| `persisted_database_fallback` | `Persisted SQLite Fallback (Upstream Unreachable)` |

The component also defines the fallback warning `PERSISTED SQLITE FALLBACK ACTIVE:`. The mappings describe possible states; the observed production state for this capture was `fresh_provider_retrieval` / `Fresh Upstream Retrieval`.

**Source-code-confirmed dashboard data-state labels:** `DashboardClient.tsx` defines `Live Model`, `Stale Cached`, `Demo Sample`, `Loading`, `Demo Excluded`, and `Data Unavailable` for pollutant-card badges. These are distinct from the historical storage-origin labels and the forecast labels above.

## 11. AIRWISE AI Assistant — First Production Request

**Test environment:** Production frontend, Chrome browser.

**Location:** Lagos, Nigeria.

**Model displayed:** `gemini-3.5-flash-lite`.

**Active grounding context:**
- Location: Lagos, Nigeria.
- Model AQI: 113.
- Classification: Unhealthy for Sensitive Groups.
- Observation: `2026-12-28T06:00:00`.

**Test question:** Asked the assistant to interpret the latest verified Lagos AQI, explain its meaning for sensitive groups, and recommend practical precautions.

**Observed request progression:**
1. Assistant accepted the submitted question.
2. Interface displayed `Analyzing Verified Data...`.
3. Interface displayed `Grounding Gemini response in verified Open-Meteo CAMS Global data for Lagos, Nigeria...`.
4. No completed assistant response was displayed.

**Exact error displayed:**

```text
Gemini Request Timed Out

Request timed out after 35s waiting for FastAPI backend
(the server may be waking up from idle—please retry).
```

**Finding:** The first production assistant request did not complete within the frontend's 35-second waiting limit.

**Unknowns:** The underlying cause has not been established. Possible areas for later investigation include Render cold-start behavior, FastAPI request processing, Gemini response latency, or dependency delays.

**Baseline decision:** Record this as an unsuccessful first assistant request. The later retry and separate five-minute-idle test are documented independently in Sections 12 and 17. Do not classify the assistant as consistently healthy based solely on its ready indicator or backend connection status.

**Additional test condition:** The production dashboard had been idle before the user navigated to the AIRWISE AI Assistant. The first assistant request was submitted after this idle period.

**Diagnostic note:** The timeout message mentioned that the server might be waking up from idle. A Render cold start is therefore a possible explanation, but this has not been independently confirmed.

**Idle period before first request:** Longer period; exact duration not measured.

## 12. AI Assistant — Idle Timeout and Recovery Observation

**Test date:** 28 December 2026
**Environment:** Production AIRWISE AI
**Location context:** Lagos, Nigeria
**Feature:** AIRWISE AI Urban Air-Quality Assistant
**Model:** Gemini 3.5 Flash Lite

### 12.1 Initial test conditions

The application had been left idle before the AI Assistant feature was opened.

The assistant displayed:
- Gemini status: `Gemini Ready (gemini-3.5-flash-lite)`.
- Context: Lagos, Nigeria (`lagos-ng`).
- Active grounding context: AQI 113.
- Model observation: `2026-12-28T06:00`.

The following prompt was submitted:

> Based on the latest verified air-quality data for Lagos, what is the current AQI, what does it mean for sensitive groups, and what practical precautions should residents take today?

### 12.2 Initial response — timeout

Observed:
- The assistant displayed a loading message: `Grounding Gemini response in verified Open-Meteo CAMS Global data for Lagos, Nigeria...`
- The request remained in the loading state.
- The application subsequently displayed:

**`Gemini Request Timed Out`**

The accompanying message stated:

> Request timed out after 35s waiting for FastAPI backend (the server may be waking up from idle—please retry).

A **Re-check Assistant Status** button was displayed.

### 12.3 Re-check Assistant Status

The user clicked **Re-check Assistant Status**.

**Observed:** The button did not produce a visible response or change in the assistant's displayed state.

No successful status-check result was observed.

### 12.4 Recovery test — browser refresh and retry

The user manually refreshed the website and submitted the same prompt again.

Observed:
- The website reloaded.
- The assistant displayed its initial loading state.
- The loading period lasted approximately **10–12 seconds**.
- The assistant successfully generated and displayed a response.

### 12.5 Successful assistant response

The generated response was structured into four clearly separated sections:

1. **Verified Provider Data** — reported the Lagos model observation, AQI of 113, and pollutant values from Open-Meteo CAMS Global.
2. **Forecast Data (Future Hours Only)** — presented future forecast context, including the forecast AQI range.
3. **AI Interpretation (Gemini)** — explained the AQI classification and its implications for sensitive groups.
4. **General Health Guidance** — provided practical precautions and clearly distinguished general guidance from verified provider data.

The response also displayed the Gemini model label and generated-response metadata.

### 12.6 Interpretation

The observations show that the AI Assistant did not complete its first request after the application had been idle. The request timed out after the displayed 35-second waiting period.

The **Re-check Assistant Status** control did not visibly resolve the condition. However, after a manual browser refresh and resubmission, the assistant successfully generated a response in approximately 10–12 seconds.

This suggests a possible relationship between the idle period, backend availability or wake-up behavior, and the first assistant request. However, the exact cause has not been established.

The successful retry demonstrates that the assistant could generate a grounded response after the refresh. It does not, by itself, establish why the initial request timed out or whether the status-check control is functioning correctly.

### 12.7 Evidence and outstanding checks

| Evidence | Status |
|---|---|
| Initial 35-second timeout message | Captured |
| Re-check Assistant Status button | Clicked; no visible response |
| Manual browser refresh | Performed |
| Retry loading duration | Approximately 10–12 seconds |
| Successful AI-generated response | Captured |
| Assistant response structure | Captured |
| Backend logs for timed-out request | Outstanding |
| Backend logs for successful retry | Outstanding |
| Exact first-request and retry network timings | Outstanding |
| Cause of timeout | Not established |

**Baseline conclusion:** Record the AI Assistant as **intermittent during this test**: the first request after idle timed out, while a subsequent request after browser refresh succeeded. Further evidence is required before attributing the timeout to a specific backend, hosting, or AI-service cause.

**Scope note:** This was an observation-only production test. No application changes, configuration changes, or fault injection were performed.

## 13. Production Health Endpoint — December 28, 2026

**Environment:** Production
**Endpoint:** `/api/v1/health`
**Backend:** `https://airwise-ai-pwxq.onrender.com`

### 13.1 Observed response

The endpoint returned the following JSON response in Chrome:

```json
{
  "status": "ok",
  "service": "AIRWISE AI API",
  "version": "0.9.1",
  "environment": "production",
  "data_mode": "live_model",
  "live_provider_connected": false,
  "provider_configured": true,
  "provider_name": "Open-Meteo (CAMS Global)",
  "assistant_configured": true,
  "history_store_status": "ok",
  "supported_locations_count": 4
}
```

### 13.2 Field interpretation

| Field | Observed value | Interpretation |
|---|---|---|
| `status` | `ok` | Health endpoint reports overall API status as OK. |
| `service` | `AIRWISE AI API` | Identifies the backend service. |
| `version` | `0.9.1` | Reported production API version. |
| `environment` | `production` | Endpoint identifies its environment as production. |
| `data_mode` | `live_model` | Application reports live-model data mode. |
| `provider_configured` | `true` | Provider configuration exists. |
| `provider_name` | `Open-Meteo (CAMS Global)` | Configured provider. |
| `live_provider_connected` | `false` | Expected constant for the lightweight `/health` endpoint; this endpoint performs no outbound provider connectivity probe. |
| `assistant_configured` | `true` | Assistant configuration exists. |
| `history_store_status` | `ok` | History store reports OK. |
| `supported_locations_count` | `4` | Four supported locations are reported. |

### 13.3 Interpretation and findings

The health endpoint reports an overall API status of `ok`. It also reports that the provider URL is configured, the assistant is configured, and the history store status is `ok`.

Source inspection of `backend/app/schemas/dashboard.py` and `backend/app/api/v1/routes.py` resolves `live_provider_connected: false`: the lightweight `/health` handler intentionally performs zero outbound network probes and explicitly sets this field to `false`. It is an expected value for this endpoint, not evidence of a provider outage or a contradiction with dashboard data.

`provider_configured: true` is calculated from whether the configured Open-Meteo base URL is non-empty. It confirms configuration, not current provider reachability. Actual provider availability must be assessed from an air-quality request and its response metadata. The captured Lagos request in Section 15 returned HTTP 200 and identified Open-Meteo CAMS Global, but `cache_hit: true` means that transaction does not prove a fresh upstream request occurred.

### 13.4 Evidence limitations

- The browser screenshot confirmed the response body, but did not independently establish the HTTP status code.
- The endpoint intentionally performs no outbound provider probe. `provider_configured: true` confirms URL configuration only; it does not establish current provider reachability.
- The captured Lagos API transaction was served from cache, so it does not prove a fresh upstream provider retrieval during that request.

### 13.5 Follow-up evidence captured

The later Lagos API inspection in Section 15 established that the backend returned a successful HTTP 200 response containing Open-Meteo CAMS Global model data. The response metadata reported `cache_hit: true`, so fresh upstream provider retrieval during that particular transaction remained unverified.

Source inspection resolved the health-field semantics: `live_provider_connected: false` is deliberately returned by the lightweight health handler because it makes no outbound connectivity probe. `provider_configured: true` confirms that the provider URL is configured, not that the provider is reachable at that moment.

**Current finding:** The health endpoint reports `status: ok`; provider configuration is present, but live upstream connectivity is not tested by this endpoint. No production changes or fault injection were performed.

## 14. Production Assistant Status Endpoint — December 28, 2026

**Endpoint**

`GET https://airwise-ai-pwxq.onrender.com/api/v1/assistant/status`

**Observed result:** HTTP 200 OK

**Exact response body:**

```json
{
    "configured": true,
    "status": "ready",
    "model": "gemini-3.5-flash-lite",
    "sdk": "google-genai",
    "message": "AIRWISE AI Assistant is ready (model: gemini-3.5-flash-lite)."
}
```

**Request evidence**

- Request ID: `7711241e90b243ce903669eb1f948f2d`
- Response date: `Mon, 28 Dec 2026 12:38:23 GMT`
- Backend server: Uvicorn (`x-render-origin-server: uvicorn`)
- Response content type: `application/json`
- Cloudflare cache status: `DYNAMIC`

**Interpretation**

The production Assistant Status endpoint returned HTTP 200 and reported that the assistant was configured and ready, using `gemini-3.5-flash-lite` through the `google-genai` SDK.

This confirms the readiness state reported by the endpoint at the time of observation. It does not, by itself, establish that every subsequent Gemini generation request will succeed. Successful generation requests are documented separately in the assistant response timing observations.

**Baseline reference:** A later observation can be compared against the exact status fields, model, SDK, HTTP result, and response message recorded above.

## 15. Lagos Air-Quality API — Provider Response Verification

**Test date:** December 28, 2026
**Environment:** Production
**Location:** Lagos, Nigeria (`lagos-ng`)
**Endpoint:** `GET /api/v1/air-quality?location_id=lagos-ng`

### 15.1 HTTP request observations

| Field | Observed value |
|---|---|
| HTTP status | `200 OK` |
| Response content type | `application/json` |
| Backend origin server | `uvicorn` |
| Cloudflare cache status | `DYNAMIC` |
| Backend request ID | `6c502c667ec54f10a3e6ac09b6a1bc54` |
| Response date | `2026-12-28 09:32:59 GMT` |
| Frontend origin | `https://frontend-lovat-rho-21.vercel.app` |

### 15.2 Provider response observations

| Field | Observed value |
|---|---|
| Provider | Open-Meteo Air Quality API (CAMS Global) |
| Data mode | `live_model` |
| Data label | `LIVE PROVIDER DATA — MODEL-BASED ESTIMATE` |
| Classification | `current_model` |
| AQI | 100 — Moderate |
| PM2.5 | 26.5 µg/m³ |
| PM10 | 41.3 µg/m³ |
| NO2 | 4.8 µg/m³ |
| O3 | 99.0 µg/m³ |
| SO2 | 1.6 µg/m³ |
| Observation time | `2026-12-28T10:00` (Africa/Lagos) |
| Retrieval time | `2026-12-28T09:32:27Z` |

### 15.3 Cache and fallback indicators

The response's provenance metadata reported:

| Field | Observed value | Interpretation |
|---|---|---|
| `cache_hit` | `true` | Backend served a cached response. |
| `stale_fallback` | `false` | Response was not identified as stale fallback data. |
| `fallback_reason` | `null` | No fallback reason was reported. |
| `is_demo_data` | `false` | Response was not identified as demo data. |
| `is_physical_station_measurement` | `false` | Data represents model estimates, not physical station measurements. |

### 15.4 Interpretation

The production frontend successfully reached the backend and received HTTP 200 with a complete JSON response containing Open-Meteo CAMS Global model data.

The response confirms that the returned data was marked as live-model data and was not marked as demo data or stale fallback data.

However, `cache_hit: true` is important. This request was served from cache, so it does not independently prove that the backend contacted Open-Meteo during this particular request.

The response's retrieval timestamp was approximately 32 seconds before the HTTP response date. The model observation timestamp was approximately 32 minutes before retrieval.

### 15.5 Current finding

**Finding:** Backend API response successful; provider data returned from cache.

The corresponding Render backend log was subsequently located and correlated using request ID `6c502c667ec54f10a3e6ac09b6a1bc54`. See Section 16.

**Not established:** Whether a fresh request from the backend to Open-Meteo succeeds when the cache is missed or refreshed.

No production changes or cache manipulation were performed.

## 16. Production Backend Log Correlation — 28 December 2026

### Test objective
Correlate the successful Lagos air-quality request observed in Chrome DevTools with its corresponding production backend log entry.

### Evidence captured

The Render Application Logs search returned one matching entry for request ID:

`6c502c667ec54f10a3e6ac09b6a1bc54`

```text
2026-12-28T09:32:58 INFO
[req=6c502c667ec54f10a3e6ac09b6a1bc54]
airwise.main: http_request_completed
method=GET
path=/api/v1/air-quality
status=200
duration_ms=1.16
```

### Interpretation

The matching request ID establishes correlation between the browser request and the production backend log.

The backend recorded a completed GET request to `/api/v1/air-quality`, returned HTTP 200, and reported a processing duration of 1.16 ms.

The response JSON separately reported `cache_hit: true`, `stale_fallback: false`, and `fallback_reason: null`. Together, these observations are consistent with a successful cached response.

The available log entry does not independently establish whether Open-Meteo was contacted during this request. It also does not establish the cache's age or the duration of any earlier provider retrieval.

### Baseline conclusion

The production request successfully reached the FastAPI backend and completed. The backend log and browser response can be correlated using the same request ID. Provider connectivity during this individual request remains unverified.

**Evidence classification:** Confirmed backend request completion; cached response indicated by response metadata; fresh upstream provider retrieval not established.

### Additional log search — Provider and cache activity

Render Application Logs were searched using the terms `Open-Meteo` and `cache`, with the time filter set to Last 24 hours.

**Result:** No matching logs were returned for either search term.

**Interpretation:** The available searchable application logs did not expose provider-fetch or cache-activity messages for this investigation. This does not establish that provider requests never occurred; it means that provider activity could not be independently verified from the searched logs.

The successful backend request and response metadata remain valid evidence. However, a fresh upstream Open-Meteo request during the captured transaction has not been demonstrated.

**Observability limitation:** Provider-fetch and cache activity are not currently verifiable through the log searches performed during this baseline exercise.

#### Additional Backend Log Evidence — Assistant Status Request

The production Assistant Status request was correlated with its corresponding Render backend log entry.

**Browser request**
- Endpoint: `GET /api/v1/assistant/status`
- HTTP status: `200 OK`
- Request ID: `7711241e90b243ce903669eb1f948f2d`
- Observation date: 28 December 2026, 12:38:23 GMT

**Matching Render log entry**

```text
2026-12-28T12:38:23 INFO [req=7711241e90b243ce903669eb1f948f2d] airwise.main: http_request_completed method=GET path=/api/v1/assistant/status status=200 duration_ms=92.07
```

**Interpretation**

The matching request ID confirms that the Assistant Status request observed in Chrome DevTools was recorded by the production FastAPI backend. The backend completed the request successfully with HTTP 200 in 92.07 ms.

This confirms backend request handling and correlation. It does not independently verify frontend application logs or direct Gemini provider-side logs.

### Gemini Provider-Level Observability

The production Render logs reviewed for this baseline contain backend application request-completion records, including successful `POST /api/v1/assistant/ask` requests. The browser request and backend log can be correlated using the request ID.

However, the available logs do not provide a separate Gemini provider-side trace or sufficient provider-level evidence to independently confirm the outcome of every Gemini generation request.

A backend HTTP 200 completion record must therefore not be treated as conclusive proof that Gemini successfully generated a valid answer. Potential causes of an assistant failure include provider quota or rate limits, request timeouts, provider service errors, and application-level response-processing errors.

**Baseline limitation:** Gemini provider-level success and failure observability has not yet been independently established from the available Render logs. This is an observability limitation, not evidence that Gemini is currently failing.

## 17. AI Assistant — First Response After Idle

### Test conditions
- Environment: Production AIRWISE AI frontend.
- Idle period: Approximately 5 minutes.
- Browser: Chrome DevTools Network panel.
- Request: `ask`
- Test prompt: "Based on the latest verified air-quality data for Lagos, what is the current AQI, what does it mean for sensitive groups, and what practical precautions should residents take today?"

### Observed result

The first request completed successfully with HTTP 200.

| Measurement | Result |
|---|---:|
| Total explanation duration | 29.47 seconds |
| Browser queueing | 25.85 seconds |
| Waiting for server response | 3.62 seconds |
| Content download | 2.66 ms |

The response was generated using Gemini 3.5 Flash-Lite.

The assistant displayed Lagos grounding context with AQI 97 (Moderate), observation time `2026-12-28T11:00`. The response generation timestamp displayed was `2026-12-28T10:42:06Z`.

### Interpretation
The AI Assistant successfully returned a response after the approximately five-minute idle period.

Most of the measured duration was attributed to browser-side queueing. The server-response waiting period was 3.62 seconds. Therefore, the total 29.47-second explanation duration must not be interpreted as backend processing time alone.

This test did not produce a timeout. The earlier timeout observation remains a separate event and should not be treated as the outcome of this test.

**Baseline result:** Successful first AI Assistant response after idle; total explanation duration 29.47 seconds.

## 18. AI Assistant — Warm Response Comparison

### Test conditions
The second request was submitted shortly after the successful first response, without another five-minute idle period.

The same Lagos air-quality question was used to maintain consistency.

### Observed result

| Measurement | First response after idle | Second warm response |
|---|---:|---:|
| Chrome DevTools recorded explanation duration | 29.47 s | 3.62 s |
| Waiting for server response | 3.62 s | 2.48 s |
| Browser queueing | 25.85 s | Not captured |
| Content download | 2.66 ms | 0.64 ms |
| HTTP status | 200 | 200 |

The second response used Gemini 3.5 Flash-Lite and displayed generation timestamp `2026-12-28T10:48:14Z`.

### Interpretation

Both requests completed successfully.

Chrome DevTools recorded an explanation duration of 29.47 seconds for the first request and 3.62 seconds for the second request. The first request's captured timing was dominated by browser queueing (25.85 seconds). For the second request, the captured server-wait value was 2.48 seconds and content download was 0.64 ms; the queueing value was not captured.

The warm timing breakdown is incomplete and does not fully reconcile to the recorded 3.62-second explanation duration from the values available in the capture. The 3.62-second figure is retained as the recorded Chrome duration, not recalculated from the incomplete breakdown. No unsupported explanation is assigned to the difference. The separate FastAPI log duration of 2,148.31 ms is a backend measurement and is not interchangeable with Chrome's browser duration.

The observed timing difference does not independently establish that backend cold-start behavior caused the initial delay.

**Baseline conclusion:** Both requests returned HTTP 200. Chrome recorded explanation durations of 29.47 seconds after approximately five minutes idle and 3.62 seconds for the subsequent request. The warm timing breakdown is incomplete; backend and browser measurements are recorded separately.


### Backend log correlation for the warm request

The successful warm AI Assistant request was correlated between Chrome DevTools and Render Application Logs using the matching request ID:

`0d62a03ab5e44fbf8fc8f3c1d259c752`

Render recorded:

```text
2026-12-28T10:48:14 INFO [req=0d62a03ab5e44fbf8fc8f3c1d259c752] airwise.main: http_request_completed method=POST path=/api/v1/assistant/ask status=200 duration_ms=2148.31
```

The backend-reported request duration was `2148.31 ms` (approximately 2.15 seconds). Chrome DevTools reported 3.62 seconds total for the same request, including 2.48 seconds waiting for the server response. These values measure different portions of the request path and should not be expected to match exactly.

Render logs also showed an application shutdown at approximately 11:29:59 WAT, a Uvicorn process start at approximately 11:41:45 WAT, and application startup completion at approximately 11:42:01 WAT. The log view displayed an inactivity/spin-down warning for the free instance. These are lifecycle observations only; they do not prove that the earlier assistant timeout or the first-response queueing was caused by a cold start.

**Correlation finding:** The warm assistant request reached FastAPI and completed successfully. The backend log does not independently establish Gemini's internal processing time.

## 19. Consolidated Baseline Assessment — TRFM-001

### Overall result

**Status: BASELINE CAPTURED WITH OBSERVED LIMITATIONS.**

The production investigation captured a useful reference for AIRWISE AI's observed behavior before controlled troubleshooting exercises. The evidence includes resident-visible module observations, provider provenance, forecast and history checks, health endpoint output, browser request timings, and correlated backend logs.

### Confirmed observations

- The initial set of ten observed production requests returned HTTP 200.
- Lagos current air-quality responses displayed Open-Meteo CAMS Global model data, with provider labels, observation timestamps, retrieval timestamps, AQI and pollutant values.
- The dashboard was observed recovering from an unavailable/loading state without manual interaction in one observation. The cause and exact recovery duration were not established.
- No background Fetch/XHR refresh was observed during the approximately 60-second and two-minute observation windows. Manual browser refresh triggered new requests. The absence of background requests is not classified as a defect because manual refresh is the intended behavior.
- The expanded hourly forecast displayed 24 future model records, classified as `hourly_forecast`.
- The historical module displayed seven days of records, with 168 of 168 expected hourly slots reported as populated.
- The health endpoint returned a body reporting `status: ok`, `provider_configured: true`, `assistant_configured: true`, `history_store_status: ok`, and `live_provider_connected: false`. The screenshot did not independently establish the HTTP status code.
- A Lagos air-quality API request returned HTTP 200 and was correlated with a Render backend log using request ID `6c502c667ec54f10a3e6ac09b6a1bc54`. Its response metadata reported `cache_hit: true`, `stale_fallback: false`, and `fallback_reason: null`.
- Render searches for `Open-Meteo` and `cache` returned no matching application-log entries in the selected Last 24 hours window. This is an observability limitation, not proof that no provider activity occurred.
- The AI Assistant experienced an earlier 35-second timeout after an unmeasured longer idle period. A subsequent manual refresh and retry succeeded.
- In a separate controlled observation after approximately five minutes idle, the first AI Assistant request completed with HTTP 200 and a 29.47-second browser explanation duration. Chrome showed 25.85 seconds of queueing and 3.62 seconds waiting for the server.
- The production Assistant Status endpoint `/api/v1/assistant/status` returned HTTP 200 and reported `configured: true`, `status: ready`, model `gemini-3.5-flash-lite`, and SDK `google-genai`. Its request was correlated with a Render backend log showing HTTP 200 and `duration_ms=92.07`. This confirms the readiness state reported by the endpoint, not the success of every subsequent Gemini generation.
- The warm AI Assistant request was correlated with a Render backend log using request ID `0d62a03ab5e44fbf8fc8f3c1d259c752`. The backend reported `duration_ms=2148.31` (approximately 2.15 seconds), while Chrome reported a 3.62-second total browser duration, including 2.48 seconds waiting for the server. These are measurements from different layers.
- Render Application Logs were searched for `RESOURCE_EXHAUSTED`, `429`, `Gemini`, `timeout`, and `google`. No provider-specific success or failure records were found. The `429` search results contained those digits in request IDs; no actual HTTP 429 response was identified.

### Observed limitations and unresolved questions

- Fresh upstream Open-Meteo retrieval during the captured cached Lagos API transaction was not established.
- The health endpoint does not test live provider connectivity. `live_provider_connected: false` is an intentional constant for this lightweight check; `provider_configured: true` confirms URL configuration only.
- The cause of the earlier AI Assistant timeout remains unknown.
- The long first-response browser duration after the five-minute idle period was dominated by browser queueing; it must not be attributed to backend cold-start time without further evidence.
- The application lifecycle shutdown/startup events and Render free-instance warning provide context, but do not prove the cause of either assistant timing observation.
- The exact backend log entries for every individual module request were not captured. The captured log correlations cover the Lagos air-quality request, the Assistant Status request, and the successful warm AI Assistant request.
- Successful-request logging is absent by design in the currently observed paths at three layers: at the Open-Meteo, Gemini and frontend layers a successful request produces no log entry. This absence is the healthy logging behavior of the current deploy, not evidence that the request failed. Open-Meteo success is evidenced by the successful HTTP response and returned fresh provider data; Gemini success is evidenced by the successful assistant HTTP response and generated answer; frontend success is evidenced by the successful browser request/response and resident-visible rendering. These response and UI observations are not provider/frontend log entries and are not represented as such. The FastAPI `http_request_completed` middleware record is an HTTP-layer completion log only; it does not independently prove downstream provider success. The reviewed provider paths emit warning logs on failures but no corresponding success log for successful Open-Meteo or Gemini calls.
- The observations cover a limited test window and do not establish long-term availability, forecast accuracy, or sustained performance.

### Data provenance limitation

Air-quality values are Open-Meteo CAMS Global atmospheric model estimates, not direct measurements from physical roadside monitoring stations. The underlying atmospheric model output is three-hourly and is interpolated to hourly API timestamps. Observation time and retrieval time must remain distinct in subsequent comparisons.

### Scope and change control

This ticket was treated as a read-only production baseline exercise. No production code, configuration, infrastructure, or cache changes were made, and no deliberate faults were introduced. Controlled fault exercises belong to a later, explicitly authorized phase and should use local or preview environments rather than production.

### Render Application Log Search — Provider-Level Evidence

**Observation date:** 28 December 2026
**Log source:** Render — AIRWISE AI — Application Logs
**Search window:** Last 24 hours

The following searches were performed:

| Search term | Result |
|---|---|
| `RESOURCE_EXHAUSTED` | No matching logs |
| `429` | Search returned entries containing the digits in request IDs; no actual HTTP 429 response was identified |
| `Gemini` | No matching logs |
| `timeout` | No matching logs |
| `google` | No matching logs |

**Interpretation**

The available Render Application Logs expose backend HTTP request-completion records. The reviewed Open-Meteo and Gemini provider call paths emit warning logs on failures but do not emit a success log when the provider request succeeds. The frontend also produces no application log entry for a successful request in the observed path.

For this healthy baseline, the expected successful-request logging behavior is therefore explicit: at the Open-Meteo, Gemini and frontend layers a successful request produces no log entry. Success is established through the corresponding HTTP 200 response and the returned fresh provider data or successful resident-visible assistant result, as applicable. A missing success log at these layers is not, by itself, an indication of failure. Conversely, the absence of a failure warning does not prove success; the response and displayed data must also be checked.

**Baseline conclusion**

FastAPI request handling is observable and can be correlated using request IDs. Its `http_request_completed` record confirms that the HTTP handler returned; it is not a provider success log. The healthy baseline at the Open-Meteo, Gemini and frontend layers is that a successful request produces no log entry. Later troubleshooting should compare response status, returned data freshness/content, resident-visible rendering, and any failure warnings rather than expecting success log lines that the current deploy does not emit. Instrumentation changes are not part of this baseline capture.

### Acceptance criteria assessment

| Acceptance criterion | Assessment | Evidence / limitation |
|---|---|---|
| Resident-visible healthy state for current readings, forecast, history, and assistant, including provenance labels | Substantially captured | Current readings, forecast, history, assistant response, and model provenance are documented. The assistant also showed an earlier timeout, so behavior was not uniformly successful. |
| Exact current healthy-deployment status answer | Captured | Exact Health and Assistant Status response bodies are recorded in Sections 13 and 14. The Health screenshot did not independently establish its HTTP status code. |
| Warm response timings and first response after idle, with idle period stated | Captured with qualification | Approximately five-minute idle period and warm comparison are recorded in Sections 17–18. The warm Chrome duration is retained as recorded, but its queueing breakdown was not captured and does not fully reconcile from the available values. Browser queueing dominates the first total duration; backend cold-start causation is not established. |
| Log entries produced by one successful request at each layer | Captured with explicit no-log behavior at three layers | Browser Network evidence and correlated FastAPI HTTP-completion logs are recorded. The healthy behavior is explicitly documented: at the Open-Meteo, Gemini and frontend layers a successful request produces no log entry. Success is confirmed by the HTTP 200 response and fresh provider data or successful resident-visible result, as applicable. The FastAPI completion record is identified only as HTTP-layer evidence, not provider success. |
| A reproducible reference for recognizing later deviations | Substantially captured | Test conditions, values, timestamps, request IDs, timings, and limitations are recorded. The observations represent a limited test window, not a long-term service-level baseline. |

### Final conclusion

This document records the observed production behavior of AIRWISE AI before controlled fault exercises. It provides a reference for current readings, forecast and historical views, resident-visible provenance, assistant behavior, health and assistant readiness responses, request timings, and the application/platform log evidence available during the observation window.

The observed historical provenance state for the captured Lagos History API response was `fresh_provider_retrieval`, displayed to residents as `Fresh Upstream Retrieval`. The response reported `cache_hit: false`, `fallback_reason: null`, `persisted_to_database: true`, and `served_from_persistence: false`.

The healthy logging behavior is also recorded explicitly: at the Open-Meteo, Gemini and frontend layers a successful request produces no log entry. Successful behavior is verified using the corresponding HTTP 200 response and fresh provider data or successful resident-visible result, as applicable. FastAPI `http_request_completed` records provide HTTP-layer completion evidence only and must not be interpreted as proof of downstream provider success.

The observations have defined limitations. They cover a limited production test window; they do not establish long-term availability, forecast accuracy, or sustained performance. The cause of the earlier assistant timeout remains unknown, and the browser timing measurements must remain distinct from backend processing durations. Air-quality values are CAMS Global model estimates, not physical station measurements.

**Overall assessment: BASELINE CAPTURED WITH OBSERVED LIMITATIONS.** The captured evidence and the known absence of success-path log entries at the Open-Meteo, Gemini and frontend layers provide the reference behavior for subsequent troubleshooting comparisons.

Future troubleshooting should compare new observations against the exact conditions and measurements recorded here. Any cause not demonstrated by the captured evidence must remain an open hypothesis rather than being presented as a confirmed root cause.
