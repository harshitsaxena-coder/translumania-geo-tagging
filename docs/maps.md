# Maps: Google Maps (primary) and OpenStreetMap (fallback)

The dashboard's maps (Overview, Consoles → Map, the console page, the alert panel) use **Google
Maps** when a key is configured at build time, and our own **OpenStreetMap** tiles otherwise or
whenever Google fails (no network, key refused). The field app has no maps.

| | Google Maps | OpenStreetMap (fallback) |
|---|---|---|
| When | `VITE_GOOGLE_MAPS_API_KEY` set | no key, or Google failed on that page |
| Extras | Map / Satellite switch, rich place names | works offline from Google, no third party |
| Requests | `maps.googleapis.com`, `maps.gstatic.com`, Google Fonts | only our server (`/tiles/basemap.pmtiles`) |
| Cost | free tier (see below) | free |

Both show the same things: status-coloured dots, groups of consoles coloured by their most serious
status, allowed-distance circles, and popups that open the console.

## Setting up Google Maps (one time, Google Cloud console)

1. **Project and billing.** In https://console.cloud.google.com create (or pick) a project and link
   a billing account. Google requires billing even for free use; without it maps show
   "For development purposes only".
2. **Enable** *Maps JavaScript API* (APIs & Services → Library).
3. **Restrict the key** (APIs & Services → Credentials → the key):
   - *Application restrictions* → **Websites**: `http://localhost:5175/*` (dev),
     `http://localhost:5185/*` (`make guides` screenshots), `http://localhost:8080/*` (Docker stack),
     and later `https://<dashboard domain>/*` (staging and production).
   - *API restrictions* → **Restrict key** → only *Maps JavaScript API*.
   A Maps key is always visible in the browser; these restrictions are what stop others using it.
4. **Stay free:**
   - APIs & Services → *Maps JavaScript API* → **Quotas** → set *Map loads per day* to e.g. **300**.
     Google's free monthly allowance (about 10,000 dynamic map loads per month at the time of
     writing; check https://mapsplatform.google.com/pricing/) is then never exceeded.
   - Billing → **Budgets & alerts** → a budget of ₹1 with email alerts.
   A map load happens each time a page with a map opens (maps load only on those pages).
5. **Map ID** (free; needed for the markers): Google Maps Platform → **Map Management** → Create
   map ID → type *JavaScript*, *Vector* or *Raster*. Put it in `VITE_GOOGLE_MAPS_MAP_ID`. Until then
   the dashboard uses Google's `DEMO_MAP_ID`, which is fine for local work.

## Where the key goes

| Where | File / setting |
|---|---|
| Local dev (`localhost:5175`) | `apps/admin-web/.env.local` (git-ignored): `VITE_GOOGLE_MAPS_API_KEY`, `VITE_GOOGLE_MAPS_MAP_ID` |
| Docker stack (`make up`) | `infra/.env` (git-ignored), same two names; passed to the gateway image build |
| Staging deploy | GitHub secret `STAGING_GOOGLE_MAPS_API_KEY`, variable `STAGING_GOOGLE_MAPS_MAP_ID` |

The key is baked into the dashboard's JavaScript at build time: rebuild after changing it.
Leave it empty to use OpenStreetMap only.

## Security and privacy

- The dashboard's Content-Security-Policy allows Google's map and font hosts only
  (`infra/nginx/nginx.conf`, `$csp_admin`); the field app's stays same-origin only. Verified in a
  real browser on a production build: no violations, no `'unsafe-eval'` needed.
- Google receives the map area being viewed and the viewer's IP address; our console list and
  positions are drawn in the browser. Mention this to the client (DPDP) and in the privacy notice.
- Address lookup for the hospital import stays on OpenStreetMap Nominatim (free).

## Code

`apps/admin-web/src/components/map/`: `LazyMap.tsx` (chooses the provider, falls back),
`GoogleConsoleMap.tsx`, `ConsoleMap.tsx` (OpenStreetMap), `mapShared.ts` (shapes, colours, popups),
`mapProvider.ts` (key, Map ID, Google's key-refused signal).
