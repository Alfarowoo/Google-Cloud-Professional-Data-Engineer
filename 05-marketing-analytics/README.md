# Marketing Analytics Platform

Enterprise marketing measurement platform for **Google Cloud Data Engineering** (Project 05).
Aggregates data from multiple ad platforms, computes multi-touch attribution, calculates
marketing KPIs, and generates executive dashboard data.

> **100 % local, no API keys needed.** All data is simulated with configurable random seeds.

---

## Project Structure

```
05-marketing-analytics/
├── attribution/
│   ├── attribution_models.py    # Pure multi-touch attribution implementations
│   └── journey_simulator.py     # Life-like customer journey simulation (10 000+)
├── dashboards/
│   ├── executive_overview.json  # Looker Studio executive dashboard template
│   └── campaign_analytics.json  # Looker Studio campaign analytics template
├── pipelines/
│   ├── ad_platform_connector.py # Abstract connector + 4 platform implementations
│   ├── attribution_pipeline.py  # Pipeline orchestrating models over journeys
│   ├── kpi_calculator.py        # Marketing KPI calculations (8 KPIs)
│   └── dashboard_data.py        # Pre-aggregated data for BI tools
├── tests/
│   ├── test_attribution.py      # Mathematical correctness for all models
│   └── test_pipelines.py        # Connectors, KPIs, data quality
├── run.py                       # CLI entry point
└── README.md
```

---

## Quick Start

```bash
# Run the full pipeline end-to-end
python run.py all

# Generate simulated data only
python run.py generate --journeys 10000

# Run specific attribution models
python run.py attribute --model last_click,linear,position_based

# Calculate across-platform KPIs
python run.py kpis

# Generate dashboard data and export to JSON
python run.py dashboard --export data/dashboard.json
```

### Run Tests

```bash
python tests/test_attribution.py
python tests/test_pipelines.py
```

---

## Attribution Models

| Model         | Split       | When to Use                                         |
|---------------|-------------|-----------------------------------------------------|
| **Last Click**  | 0 / 0 / 100 | Performance / direct-response campaigns             |
| **First Click** | 100 / 0 / 0 | Brand awareness, top-of-funnel optimisation         |
| **Linear**      | Even split  | Content marketing, long sales cycles                |
| **Time Decay**  | Exponential | Short funnels, promotions with expiry               |
| **Position Based** | 40/20/40 | Full-funnel balanced reporting                      |

### Last Click
100 % of conversion credit goes to the final touchpoint before conversion. The most
widely-used model in digital advertising. Simple to implement but heavily biases
toward bottom-of-funnel channels.

### First Click
100 % to the first touchpoint. Highlights which channels drive initial discovery
and acquisition. Useful for understanding top-of-funnel performance.

### Linear
Equal credit across every touchpoint. The most democratic model. Useful for
content-heavy funnels where each interaction plays a role.

### Time Decay
Exponentially decaying weights based on recency. Controlled by the decay rate
`lambda` (default 0.1). A higher lambda means steeper decay. A half-life parameter
is also supported:

```python
# Equivalent configurations:
TimeDecayModel(decay_rate=0.1)
TimeDecayModel(half_life_days=6.93)    # ln(2) / 0.1
```

### Position Based (U-Shaped)
40 % first touch, 40 % last touch, 20 % distributed equally among middle touches.
Custom weights are supported:

```python
# Traditional 40/20/40
PositionBasedModel()

# Custom W-shaped (30/10/10/10/40 for 5 touches)
PositionBasedModel(first_weight=0.3, last_weight=0.4)
```

---

## KPI Definitions

| KPI    | Formula                                              | Unit         | Description                                      |
|--------|------------------------------------------------------|--------------|--------------------------------------------------|
| ROAS   | Revenue / Spend                                      | ratio        | Revenue per advertising dollar spent             |
| ROI    | (Revenue - Cost) / Cost                              | ratio        | Overall return percentage                        |
| CTR    | Clicks / Impressions                                 | percentage   | Ad engagement rate                               |
| CPC    | Spend / Clicks                                       | currency ($) | Cost per ad click                                |
| CPA    | Spend / Conversions                                  | currency ($) | Cost per acquisition                             |
| CAC    | Total Sales & Marketing Cost / New Customers         | currency ($) | Full customer acquisition cost                   |
| CLTV   | Avg Purchase Value x Frequency x Customer Lifespan   | currency ($) | Predicted revenue per customer over lifetime     |
| ROMI   | (Incremental Revenue - Marketing Cost) / Mktg Cost   | ratio        | True marketing efficiency (vs. baseline)         |

### ROAS vs ROMI

**ROAS** divides total revenue by ad spend. It is simple and widely used but
includes revenue that would have happened without advertising.

**ROMI** compares *incremental* revenue (above a baseline) against *total*
marketing cost. It is more accurate for decision-making but requires a
counterfactual baseline.

---

## Data Model

### Campaign
| Field            | Type     | Description                            |
|------------------|----------|----------------------------------------|
| `id`             | `str`    | Unique campaign identifier             |
| `name`           | `str`    | Campaign name                          |
| `platform`       | `str`    | Ad platform (Google Ads, Meta, etc.)   |
| `type`           | `str`    | Awareness / Consideration / Conversion |
| `budget`         | `float`  | Total campaign budget                  |
| `start_date`     | `date`   | Campaign start                         |
| `end_date`       | `date`   | Campaign end                           |
| `target_audience`| `str`    | Target segment                         |

### AdPerformance
| Field         | Type     | Description              |
|---------------|----------|--------------------------|
| `date`        | `date`   | Performance date         |
| `campaign_id` | `str`    | Campaign reference       |
| `platform`    | `str`    | Ad platform              |
| `impressions` | `int`    | Ad impressions served    |
| `clicks`      | `int`    | Ad clicks received       |
| `spend`       | `float`  | Cost incurred            |
| `conversions` | `int`    | Conversions attributed   |
| `revenue`     | `float`  | Revenue generated        |

### CustomerJourney
| Field              | Type     | Description                         |
|--------------------|----------|-------------------------------------|
| `journey_id`       | `str`    | Unique journey identifier           |
| `customer_id`      | `str`    | Customer reference                  |
| `touchpoints[]`    | `list`   | Array of {platform, campaign, channel, timestamp, cost} |
| `conversion_value` | `float`  | Value if the journey converted      |
| `converted`        | `bool`   | Whether the journey ended in conversion |

---

## Platform Connectors

Each connector simulates realistic performance data based on platform-specific
benchmarks:

| Platform        | CTR     | CPC      | CVR    | AOV     | Key Channels                        |
|-----------------|---------|----------|--------|---------|-------------------------------------|
| **Google Ads**  | 3.5 %   | $2.50    | 4.0 %  | $150    | Search, Display, YouTube, Shopping  |
| **Meta Ads**    | 1.2 %   | $1.20    | 2.5 %  | $120    | Feed, Stories, Reels, Messenger     |
| **LinkedIn Ads**| 0.6 %   | $6.50    | 1.5 %  | $500    | Sponsored Content, InMail, Text     |
| **TikTok Ads**  | 0.8 %   | $0.80    | 1.5 %  | $80     | In-Feed, Brand Takeover, Hashtag    |

Connectors are created via the factory:

```python
from pipelines.ad_platform_connector import create_connector

conn = create_connector("google_ads")
campaigns = conn.fetch_campaigns()
records = conn.fetch_performance(campaigns[0], start_date, end_date)
```

---

## Dashboards (Looker Studio)

The `dashboards/` directory contains Looker Studio-compatible JSON templates.

### Executive Overview (`executive_overview.json`)

- **Top KPI Cards** — Revenue, ROAS, CPA, CAC, CLTV with WoW change indicators
- **Revenue by Platform** — Stacked bar chart (daily breakdown)
- **Channel Mix** — Donut chart showing spend distribution across platforms
- **ROAS Trend** — Weekly line chart with trend line
- **Campaign Performance** — Sortable table with key metrics and calculated fields
- **Attribution Comparison** — Side-by-side bar chart comparing model results
- **Geographic Performance** — Map visualisation

### Campaign Analytics (`campaign_analytics.json`)

- **Interactive Filters** — Date range, platform, campaign type
- **Campaign Drill-Down** — Full detail table with all metrics
- **Funnel Analysis** — Impressions > Clicks > Conversions
- **Audience Insights** — Performance by target segment
- **Creative Performance** — Ad format / creative type breakdown
- **Budget Utilisation** — Gauge chart comparing spend to budget
- **Weekly Heatmap** — Campaign x Week revenue matrix

---

## Command Reference

```
usage: run.py [-h] [--seed SEED] [--journeys JOURNEYS]
              {generate,attribute,kpis,dashboard,all} ...

positional arguments:
  {generate,attribute,kpis,dashboard,all}
    generate         Generate simulated data
    attribute        Run attribution models
    kpis             Calculate marketing KPIs
    dashboard        Generate dashboard data
    all              Run full pipeline

optional arguments:
  --seed SEED        Random seed for reproducibility (default: 42)
  --journeys JOURNEYS
                    Number of customer journeys (default: 1000)
```

---

## Architecture

```
  ┌─────────────────────────────────────────────────────────┐
  │                       run.py CLI                        │
  └──────┬──────────┬──────────┬──────────┬─────────────────┘
         │          │          │          │
  ┌──────▼──┐ ┌─────▼──────┐ ┌─▼────────┐ ┌▼────────────────┐
  │ Platform│ │Attribution │ │   KPI    │ │   Dashboard     │
  │Connector│ │ Pipeline   │ │Calculator│ │   Data          │
  ├─────────┤ ├────────────┤ ├──────────┤ ├─────────────────┤
  │GoogleAds│ │Last Click  │ │ROAS, ROI │ │Daily by Platform│
  │MetaAds  │ │First Click │ │CTR, CPC  │ │Campaign Compare │
  │LinkedIn │ │Linear      │ │CPA, CAC  │ │Channel Mix      │
  │TikTok   │ │Time Decay  │ │CLTV, ROMI│ │Trends (WoW/MoM) │
  └─────────┘ └────────────┘ └──────────┘ └─────────────────┘
         │          │
  ┌──────▼──────────▼──────────────────────────────────────┐
  │              Attribution Models (core)                  │
  │   attribution/attribution_models.py                    │
  └─────────────────────────────────────────────────────────┘
         │
  ┌──────▼──────────────────────────────────────────────────┐
  │              Journey Simulator                          │
  │   attribution/journey_simulator.py                     │
  └─────────────────────────────────────────────────────────┘
```

---

## Requirements

- **Python 3.12+** (uses `datetime` UTC, `Random` with seeding, `dataclass`)
- **No external dependencies** — standard library only
- Tested on Windows, macOS, Linux

---

## License

Portfolio project — Google Cloud Professional Data Engineer preparation.
