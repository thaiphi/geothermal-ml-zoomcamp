# Lightning Dock data readiness

## Source and provenance

Zanskar Geothermal published the Lightning Dock data package through the U.S. Department of Energy Geothermal Data Repository under CC BY 4.0. The daily operations CSV contains one row per source report. Empty measurement cells represent unreported values. [DOE dataset metadata](https://catalog.data.gov/dataset/lightning-dock-geothermal-field-data-package-hidalgo-county-new-mexico)

The files in `data/raw/` were copied unchanged from local downloads. Fresh downloads from the official endpoints matched the copies by SHA-256.

| File | SHA-256 |
| --- | --- |
| [04_PRODUCTION_INJECTION_GENERATION.zip](https://gdr.openei.org/files/1856/04_PRODUCTION_INJECTION_GENERATION.zip) | `BB836EB083DDC22BCA405F9C38418156E2015351C6D44B240A2CA57E853870B7` |
| [00_DATA_PACKAGE_GUIDE.pdf](https://gdr.openei.org/files/1856/00_DATA_PACKAGE_GUIDE.pdf) | `85EFB41049C7C42C1AD025FEA13EAA0D36805F2C8CB8026B798785AF99639620` |

The prior executed notebook remains inaccessible. The signed-in link showed “Unable to switch to this workspace” after retrying. The local audit implements the rules reported in the handoff independently. [Original Library notebook](https://chatgpt.com/library?file_id=libfile_4efce61b08b88191825100894eba8088&account_id=38a1ff90-8b51-4e46-bd56-1764973cdaa9)

## Independently reproduced coverage

Run `node audit.mjs` from this folder with Node.js and a `tar` command that can read ZIP archives. The audit ran with Node.js 24.13.0 and Windows `tar.exe`.

The CSV has 6,850 rows, 70 columns and 14 well identifiers. There are 4,299 valid daily reports across 3,740 dates. Among 555 dates with multiple reports, 172 have at least one measurement with differing nonempty values and seven have conflicting net-power values. Selecting dates with exactly one distinct reported `net_to_grid_kw` value and applying the handoff’s inclusive 0–20,000 kW screen leaves 3,533 dates. Raw values stay intact, including negatives.

The provisional reserve starts on August 4, 2025. Both the origin and target dates must be in the same partition for the coverage counts below. The one-report rule also requires exactly one valid report for each paired day.

| Coverage | Development | Reserve | Boundary-crossing pairs excluded |
| --- | ---: | ---: | ---: |
| Next calendar day | 3,144 | 358 | 1 |
| Seven calendar days later | 3,077 | 351 | 7 |
| Next calendar day with one report per date | 2,588 | 356 | 1 |

## Readiness estimate

The CSV gives the calendar date that each report describes. Its columns provide no publication timestamp, revision ordering, or source report identifier to confirm what was available at a day-ahead cutoff. The supported question is retrospective prediction of next-calendar-day reported net electricity export under a stated assumption about historical data availability. Training remains paused pending review.

The local machine reports an AMD Ryzen 7 8845HS with 16 logical processors and about 28.8 GiB of visible RAM, with 2.5 GiB free at inspection. Windows lists AMD Radeon 780M integrated graphics. Given 3,144 development pairs, CPU baselines and modest tabular models look feasible. Training runtime and GPU acceleration are unverified.
