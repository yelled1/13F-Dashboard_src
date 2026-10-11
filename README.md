# 13F Dashboard

Explore newly disclosed stocks, large reductions, concentrated bets, and holdings shared by 15 selected portfolio managers using SEC Form 13F filings.

The dashboard compares **each manager's latest captured report with the immediately preceding quarter**, rather than requiring a particular quarter such as Q3. Tickers and company names are the primary labels; original CUSIPs remain in filing evidence.

![13F manager activity dashboard](docs/images/activity.jpg)

## Quick start

1. Download this repository, or download [`13F-dashboard.html`](../13F-dashboard.html).
2. Open the HTML in Brave, Chrome, Edge, or another modern browser.
3. Choose managers, a reporting period, or a ticker/company search.
4. Explore the four tabs and download filtered CSV results.

The portable HTML contains its data and application code. Viewing it requires no installation, account, or local server. GitHub's file viewer shows the source; download the HTML to run the dashboard.

**Website:** [13F manager activity](https://thirteen-f-manager-activity.mailhyoon.chatgpt.site). Access is limited to the owner until others are invited. It contains the saved October 11, 2026 snapshot; SEC data updates remain manual. The HTML also remains usable locally.

## Features

| View | What it shows |
| --- | --- |
| New stocks & big sells | Newly disclosed issuers, share reductions, full exits, and all stock changes. |
| Big bets | Large stock portfolio weights and each manager's largest positions. |
| Shared favorites | Holder, buyer, and seller counts, plus a portfolio-weight heatmap. |
| Managers & evidence | Reporting periods, filing sources, reconciliation, and data-quality flags. |

Controls include sortable tables, pagination, adjustable sell thresholds, ticker search, stock inspection, and CSV exports containing all filtered rows rather than only the visible page.

## Screenshots

Actual browser captures of the local dashboard, with all managers selected and the original theme in dark appearance. They show the saved snapshot, not live holdings.

### Big bets

![Big bets and portfolio concentration](docs/images/big-bets.jpg)

### Shared favorites

![Shared stocks, manager weight heatmap, and ownership directions](docs/images/shared-favorites.jpg)

### Managers and filing evidence

![Manager coverage and filing reconciliation](docs/images/managers-evidence.jpg)

## Managers covered

Berkshire Hathaway, Pershing Square, Appaloosa, Duquesne Family Office, Third Point, Baupost, Greenlight Capital, Himalaya Capital, Viking Global, Lone Pine, Coatue, Tiger Global, Soros Fund Management, Elliott, and Akre Capital.

Greenlight uses the active DME Capital Management filer. Pershing's captured reporting entities are combined according to the reviewed reporting relationship.

## Current snapshot

| Item | Captured coverage |
| --- | --- |
| Generated | October 11, 2026 |
| Reporting periods | June 30, 2026 versus March 31, 2026 |
| Managers | 15 |
| SEC information tables | 31 |
| Original filing rows | 2,136 |
| Stock-class comparison rows | 957 |
| Ticker mappings | 607 of 671 stock classes; unmatched symbols are identified explicitly |

**Freshness qualification:** no selected-manager Q3 filing was located during collection. Complete newest-filing and amendment discovery remains unverified because direct SEC submissions access was unavailable. The snapshot must not be described as exhaustively current.

## How activity is measured

- **New stock:** an issuer was absent across included share classes in the previous quarter and is present in the latest captured quarter, without an exclusion flag.
- **Big sell:** a full exit, or at least 25% fewer adjusted shares from a position previously at least 1% of the included stock portfolio. Thresholds are adjustable.
- **Sell ranking:** prior portfolio weight multiplied by the fraction of shares reduced. This estimates position size removed, not cash proceeds.
- **Big bet:** at least 5% of included stock value by default.
- **Shared favorite:** each issuer counts once per manager. Opposing directions across share classes are reported as mixed.

Activity uses share counts rather than changes in market value. Portfolio weights use included stock holdings, not total fund assets. Verified corporate actions are adjusted or excluded; uncertain cases remain flagged for review.

## Data limitations

13F filings disclose delayed quarter-end holdings. They are not a transaction history or a complete fund portfolio, and omit shorts, cash, and much non-US exposure. A newly disclosed holding may result from a spin-off or another corporate action.

Baupost and Duquesne have unresolved dollar-scale inconsistencies in the captured filings. Absolute dollar values are withheld; relative weights remain available. Security classification, corporate-action handling, issuer grouping, and ticker enrichment are not exhaustive. Tickers do not establish current listing status.

Original source URLs and cached evidence are retained. Rankings do not establish investment performance or recommendations.

## Update the data

Reopening the HTML does **not** fetch new filings. To refresh:

1. Collect the newest SEC reports and their adjacent prior quarters.
2. Refresh ticker mappings and review security classifications and corporate actions.
3. Rebuild the analysis and run the checks.
4. Export a replacement portable HTML; republish separately if hosting is enabled.

The collection script supports `--fetch` with `SEC_USER_AGENT` set to an application name and real contact email. Live SEC collection remains unverified in this environment. Keep the existing dashboard until a replacement passes validation.

See [maintenance and rebuild instructions](../docs/MAINTENANCE.md) for commands and detailed methodology. Run those commands from the parent project directory (`C:/cPrj/ChatGPT/Bb_owns`). The local build launcher references the installed Codex Data plugin, so rebuilding on another computer requires that runtime or an adapted launcher.

## Project files

```text
13F-dashboard.html                    Portable dashboard
README.md                             Overview and screenshots
docs/images/                          Browser screenshots
docs/MAINTENANCE.md                    Maintenance instructions
13f-dashboard/src/content/dashboard/  Authored dashboard UI
13f-dashboard/src/content/shared/     Analysis, ticker mapping, and checks
13f-dashboard/src/content/assets/     Filing evidence and mapping caches
13f-dashboard/src/data.json           Reviewed analytical snapshot
```

Checks cover filing reconciliation, adjacent-quarter comparisons, weights, share-based changes, selected corporate actions, issuer deduplication, filtering, and CSV export. All four tabs were opened in a browser for the screenshots above; this visual check does not establish live collection or hosted publication readiness.

## Uploading to GitHub

Upload this README together with `docs/images/` inside the `13f-dashboard` project so all screenshots render on GitHub. Maintenance instructions and the portable HTML are linked from the parent project directory. Keep repository visibility **Private** if access should remain limited to you.

Project source can also be included after review. Exclude credentials, temporary publication outputs, unnecessary local caches, and machine-specific hosting state from any upload.
