# BG Toll public data sources

Verified 15 December 2026. **BG Toll publishes the datasets.** [BIRD.BG’s Facebook page](https://www.facebook.com/birdreporting) identifies the outlet, and [BIRD’s own reporting](https://bird.bg/tollpass-queen-millions-ctw-lorer/) establishes that it has covered the BG Toll vignette system. The accessible Facebook page did not substantiate a connection to this archive release, and neither [BG Toll’s open-data page](https://bgtoll.bg/otvoreni-danni) nor the [Road Infrastructure Agency’s 1 April 2026 announcement](https://www.api.bg/bg/novini/natsionalnoto-tol-upravlenie-razshiryava-dostupa-do-danni-i-ulesnyava-obrabotkata-im-publikuvana-e-statistika-za-trafika-prez-poslednite-5-godini.html) credits BIRD with a role in the release.

## Exact public Dropbox links

The direct-download variants use `dl=1`. All three returned HTTP 200 attachment responses after a redirect on HEAD requests: [historical passages (234.7 GB)](https://www.dropbox.com/scl/fo/mctdnfnj0zxy0vfx7pojs/AHJJlgz5tgagECN6lCY1Sdo?rlkey=2ohz50x7blm7ybkzmjhirul2p&st=v3fyxink&dl=1), [road weather (248 MB)](https://www.dropbox.com/scl/fo/3v3asm04vcf3oahhgb39w/AJ8-3EDvwDf7d3a6OGir1wo?rlkey=i95zfngdxye3lj6zwrk97cgg5&st=4pyajkii&dl=1), and [aggregate traffic intensity (1.31 GB)](https://www.dropbox.com/scl/fo/w5yf7blh96yfdud6ccw8d/APVwsqBtUgIPr55Pz-1_twA?rlkey=iqi91rbjplzc1ft9etl4i64ce&st=hxse2lss&dl=1). Sizes are reported attachment lengths.

These are the original `dl=0` folder links from [BG Toll’s open-data page](https://bgtoll.bg/otvoreni-danni). All three returned **HTTP 200** with the corresponding Dropbox folder preview in HTML. BG Toll lists all three datasets as [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.bg).

| Dataset | Official folder | Published coverage and format |
|---|---|---|
| Historical passages | [Historical passages data](https://www.dropbox.com/scl/fo/mctdnfnj0zxy0vfx7pojs/AHJJlgz5tgagECN6lCY1Sdo?rlkey=2ohz50x7blm7ybkzmjhirul2p&st=v3fyxink&dl=0) | The agency announcement specifies **1 March 2020 through the end of 2025**; BG Toll’s page says “from the beginning of 2020.” Daily ZIPs contain UTC CSVs of pseudonymized passage events. Historical aggregate counts would need to be derived from these files. |
| Road weather | [Meteo data](https://www.dropbox.com/scl/fo/3v3asm04vcf3oahhgb39w/AJ8-3EDvwDf7d3a6OGir1wo?rlkey=i95zfngdxye3lj6zwrk97cgg5&st=4pyajkii&dl=0) | From **27 January 2026**; UTC JSON station readings generated every 15 minutes, distributed in daily archives. |
| Aggregate traffic intensity | [Traffic data](https://www.dropbox.com/scl/fo/w5yf7blh96yfdud6ccw8d/APVwsqBtUgIPr55Pz-1_twA?rlkey=iqi91rbjplzc1ft9etl4i64ce&st=hxse2lss&dl=0) | From **5 March 2026**; UTC JSON generated every 15 minutes, with rolling 15-minute and one-hour counts by stationary control point and direction. |

The BIRD Facebook posts needed to confirm which dataset BIRD used were not available to inspect.

## What is in the local historical archive

Source: `/Volumes/disk10s1/2tbfolder/Mac/Historical passages data.zip`, read after the download completed. The archive is 234,706,209,820 bytes. Its outer ZIP stores a daily ZIP at `YYYY/MM/YYYY_M_D.zip`; daily ZIPs have a CSV per directional checkpoint code, e.g. `2024_1_1_10011.csv`. Day entries are not sorted chronologically.

The outer index contains **2,423 distinct days**, from **2020-01-29 through 2026-09-30**. Fourteen dates are absent within that interval: **2020-01-30 through 2020-02-10, plus 2020-02-12 and 2020-02-13**. The day `2025-11-30` is stored twice, in both the November and December folders; both members have the same size and CRC.

| Date (UTC) | Passage rows | CSV members |
|---|---:|---:|
| 2024-01-01 | 1,041,076 | 456 |
| 2024-01-03 | 1,472,382 | 460 |

Both daily ZIPs were read in full without row-width errors. Spot checks from December 2021, January and June 2022, and June 2024 also had 28 columns. The CSVs are comma-separated; sampled dates are `MM/DD/YYYY HH:MM:SS` UTC (e.g. `06/28/2024 00:12:14`). Both five- and six-digit position codes occurred. On 1 January, 51,067 rows had no vehicle class, 994 had no speed, 885,600 had no `grossWeight`, and 2,477 had no fused plate field. The `mcuValidationLicensePlate` column was empty on that sampled day.

Header from 1 January 2024:

```csv
id,type,enforcementPositionId,detectionTimestampUtc,frontCameraNumber,frontOCRNationality,frontOCRLicensePlate,frontOCRLicensePlateConfidence,rearCameraNumber,rearOCRNationality,rearOCRLicensePlate,rearOCRLicensePlateConfidence,vehicleSpeed,storeTimestampUtc,measuredVehicleClass,classConfidence,overallAxles,axleWeightRight,axleWeightLeft,grossWeight,adrPlate,adrPlateConfidence,fusionRelevantNationality,fusionRelevantLicensePlate,fusionRelevantLicensePlateConfidence,mcuValidationUser,mcuValidationLicensePlate,mcuValidationNationality
```

**Cross-checkpoint linkage works in the sample.** Using the nonblank 16-character hexadecimal `fusionRelevantLicensePlate` together with `fusionRelevantNationality`, 146,212 of 285,727 distinct keys on 1 January appeared at more than one base checkpoint (direction digit removed). The two sampled days shared 66,360 keys; 41,140 of those spanned more than one base checkpoint across the two days. This confirms repeatability in the sample, but does not establish a real-world identity, continuous road coverage, or stability through the entire archive.

## Live endpoints

Unauthenticated GETs at **16:39 UTC on 15 December 2026** returned **HTTP 200** and `application/json; charset=utf-8` for all three URLs with the `Mozilla/5.0` user agent. A repeat with Python urllib’s default user agent returned **HTTP 403** and HTML for all three. These are point-in-time observations of feeds used by BG Toll’s [traffic map](https://bgtoll.bg/traffic_passes/) and [weather map](https://bgtoll.bg/mto/); no uptime or schema guarantee was found.

| Endpoint | Observed response shape |
|---|---|
| [Traffic counts](https://bgtoll.bg/index.php/traffic_passes/data) | JSON array, 522 objects. `scp` is an integer directional point code; names and coordinates are strings. Integer `count15min`/`count1Hour`, numeric average speeds, nested count and average-speed objects by vehicle class for both windows, and a `time` string. These windows overlap. |
| [Weather observations](https://bgtoll.bg/index.php/mto/data) | JSON array, 92 objects. Integer `station_id` and `scp`, station names, numeric coordinates and sensor readings (`air`, `surface`, `humidity`, `pressure`, `wind`, `wind_dir`), and a `time` string. |
| [Rain and model weather](https://bgtoll.bg/index.php/mto/raindata) | JSON object with 92 string keys corresponding to weather `station_id`, as used by the weather map. Each value includes integer `ts`/`data_ts`, boolean `stale`, string `source_note`, and numeric fields including `rain`, `snow`, `precip`, `precip_1h`, `precip_3h`, and `rain_1h`. The weather map uses `data_ts` (falling back to `ts`) for data age. The separate sensor-archive description does not establish historical coverage for this feed. |

## Can the live traffic feed look up an archive vehicle key?

**No public lookup is documented or exposed by the BG Toll TrafficMap client.** Checked 16 December 2026. The map publishes recent totals and speeds by directional checkpoint. Its normal feed returned the same aggregate data when sent a deliberately invalid `fusionRelevantLicensePlate` value. No real vehicle key was submitted.

### Official live map and feed

- The [Road Infrastructure Agency announcement](https://www.api.bg/bg/vizh-planiray-i-putuvay-s-bgtoll-trafficmap.html) and [BG Toll's English announcement](https://bgtoll.bg/en/news/up-to-date-information/plan-and-travel-with-bg-toll-trafficmap) describe counts over the past 15 minutes and one hour, with a view of traffic load along a selected road.
- The [live map's inline JavaScript](https://bgtoll.bg/traffic_passes/) sets `DATA_URL` to `/index.php/traffic_passes/data` and loads it with `fetch(DATA_URL, { cache: "no-store" })`, without a query string. `doSearch()` uses `buildRoadSuggestions()` and `getPointSearchMatches()` to match local road data and checkpoint names. The client also requests an [auxiliary speed/congestion feed](https://bgtoll.bg/traffic_passes/?feed=speed&_tsv=20260930-testv3-speed). That returned JSON with 561 entries in `points`, which `installTrafficSpeedPayload()` matches to count rows using `scp`; the entries describe speed, volume and congestion at each point.
- At about 15:39 UTC, ordinary web requests to the [bare counts feed](https://bgtoll.bg/index.php/traffic_passes/data) and to [the same feed with `fusionRelevantLicensePlate=not-a-vehicle-key`](https://bgtoll.bg/index.php/traffic_passes/data?fusionRelevantLicensePlate=not-a-vehicle-key) returned byte-identical JSON: 519 rows with 519 distinct `scp` values, all with report timestamp `2026-12-16 15:29:53`. Every row describes a checkpoint with names, coordinates, rolling counts, average speeds and class breakdowns. There were no vehicle identifiers or individual passage records. For example, Pokrovnik (`scp` `10122`) showed 94 passages in 15 minutes and 438 in one hour. Plain Python requests received HTTP 403 for both URLs; the comparison is based on the successful web fetches. The comparison shows how this input behaved at that time; it does not establish what every possible query value or private system does.

### Historical passage data and Shtrack

- [BG Toll Open Data](https://bgtoll.bg/otvoreni-danni) describes the historical passage download as daily ZIPs of UTC event-level CSVs with pseudonymized registration numbers. The [1 April 2026 release announcement](https://bgtoll.bg/novini/aktualno/nacionalnoto-tol-upravlenie-razshiryava-dostpa-do-danni-i-ulesnyava-obrabotkata-im-publikuvana-e-statistika-za-trafika-prez-poslednite-5-godini) distinguishes these downloads from the live map and separately describes the bulk archive of aggregate traffic intensity.
- Locally, [`archive_store.py`](archive_store.py#L24-L25) requires `fusionRelevantLicensePlate` and [converts the hex key to a numeric `vehicle_id`](archive_store.py#L110-L111); [`indexed_search.py`](indexed_search.py#L184-L187) renders it as 16 uppercase hex digits. The directional checkpoint `scp` in the live catalog corresponds to archive `enforcementPositionId` ([README](README.md#L73)). That link supplies a **location** shared by many passage records; it provides no link from a vehicle pseudonym to a live record.
- [Shtrack's “Пътепис · Архив на преминаванията”](https://traffic.shtrack.net/) is a separate archive viewer. Its own “За данните” panel identifies its code as `fusionRelevantLicensePlate` and credits the official map for current coordinates and roads. The [app's Shtrack link](README.md#L54) uses the code for archive trips. Neither source describes those trips as current sightings.

### Other documented access

- [BG Toll's public toll-product check](https://web.bgtoll.bg/TollProduct) takes a registration country and plate number to check toll-product status. It does not offer a passage history or an archive-key lookup.
- Bulgaria's [Ministry of Transport and Communications](https://www.mtc.government.bg/en/category/294/national-access-points-transport-related-data) links the Road Infrastructure Agency's LIMA road-traffic access point. The [LIMA datasheet](https://datasheet.api.bg/) lists road incidents, weather, closures and related road information; the [multimodal National Access Point instructions](https://sipbg.gov.bg/bgnap/portal/en/instructions) describe road events and network load. Neither documents a public lookup for individual toll sightings.
- The [State Gazette amendment to Instruction РД-02-21-1](https://dv.parliament.bg/DVWeb/showMaterialDV.jsp?idMat=240928) documents separate data exchange among the Road Infrastructure Agency, Ministry of Interior and Customs Agency for enforcement, including average-speed violation records and route data supplied on request to Customs (§§ 6, 15 and 19). This is interagency access and does not document any public access by `fusionRelevantLicensePlate`.

## Existing tooling

Tested [`suricactus/bgtoll` at `e47eaeb`](https://github.com/suricactus/bgtoll/tree/e47eaeb04854929885f618bac6c8c455c8683578) with Python 3.13 in a temporary environment. Its DuckDB ingest and station CSV export worked against the bundled fixtures. A fresh live ingest inserted 522 traffic, 92 simplified weather, and 92 detailed weather rows. This tool ingests the three JSON feeds; its CLI does not ingest the historical passage ZIPs.
