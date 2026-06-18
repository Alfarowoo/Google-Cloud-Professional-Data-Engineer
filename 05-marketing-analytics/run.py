"""CLI entry point for the Marketing Analytics Platform.

Usage:
    python run.py --help
    python run.py generate --journeys 1000
    python run.py attribute --model last_click,linear
    python run.py kpis
    python run.py dashboard --export data/dashboard.json
    python run.py all
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure the project root is importable
_root = str(Path(__file__).resolve().parent)
if _root not in sys.path:
    sys.path.insert(0, _root)

from pipelines.ad_platform_connector import fetch_all_platforms
from pipelines.attribution_pipeline import run_attribution_pipeline
from pipelines.kpi_calculator import (
    calculate_all_campaign_kpis,
    calculate_summary_kpis,
)
from pipelines.dashboard_data import generate_dashboard_data
from attribution.journey_simulator import JourneySimulator


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------


def cmd_generate(args: argparse.Namespace) -> None:
    """Generate simulated campaigns, performance data, and journeys."""
    print("Generating {} customer journeys...".format(args.journeys))
    simulator = JourneySimulator(seed=args.seed)
    journeys = simulator.generate_journeys(n=args.journeys)

    print("  Created {} journeys across {} campaigns".format(
        len(journeys), len(simulator.campaigns),
    ))
    avg_tp = sum(j.touchpoint_count() for j in journeys) / len(journeys)
    conv_rate = sum(1 for j in journeys if j.converted) / len(journeys) * 100
    print("  Avg touchpoints/journey: {:.1f}".format(avg_tp))
    print("  Conversion rate: {:.1f}%".format(conv_rate))

    print("\nFetching platform performance data...")
    platform_data = fetch_all_platforms(seed=args.seed)
    total = sum(len(rs) for rs in platform_data.values())
    print("  Retrieved {} performance records".format(total))
    for plat, recs in platform_data.items():
        spend = sum(r.spend for r in recs)
        rev = sum(r.revenue for r in recs)
        print("    {:20s} {:5d} records, ${:>10,.2f} spend, ${:>10,.2f} revenue".format(
            plat, len(recs), spend, rev,
        ))


def cmd_attribute(args: argparse.Namespace) -> None:
    """Run attribution models on generated journeys."""
    simulator = JourneySimulator(seed=args.seed)
    journeys = simulator.generate_journeys(n=args.journeys)

    model_filter = args.model.split(",") if args.model else None
    results = run_attribution_pipeline(journeys, models=model_filter)

    for model_name, result in results.items():
        print("\n{:20s} Attribution".format(model_name))
        print("  Total attributed: ${:>12,.2f}".format(result.total_conversion_value))
        print("  Top channels:")
        for ch, val in sorted(result.by_channel.items(),
                              key=lambda x: x[1], reverse=True)[:5]:
            share = result.channel_shares[ch] * 100
            print("    {:25s} ${:>10,.2f}  ({:.1f}%)".format(ch, val, share))


def cmd_kpis(args: argparse.Namespace) -> None:
    """Calculate KPIs from generated performance data."""
    platform_data = fetch_all_platforms(seed=args.seed)
    all_records = [r for rs in platform_data.values() for r in rs]

    # Summary KPIs
    print("Summary KPIs (All Platforms)")
    print("-" * 55)
    summary = calculate_summary_kpis(all_records)
    for result in summary.values():
        if result.unit == "percentage":
            print("  {:6s}: {:.2f}%".format(result.name, result.value * 100))
        elif result.unit == "currency":
            print("  {:6s}: ${:.2f}".format(result.name, result.value))
        else:
            print("  {:6s}: {:.2f}".format(result.name, result.value))
        print("         {}".format(result.interpretation))
        print()

    # Campaign-level KPIs
    campaign_kpis = calculate_all_campaign_kpis(all_records)
    print("\nCampaign KPIs (top 10 by ROAS)")
    print("-" * 95)
    header = "{:<30s} {:>8s} {:>8s} {:>8s} {:>8s} {:>8s}"
    print(header.format("Campaign", "ROAS", "ROI", "CTR", "CPC", "CPA"))
    print("-" * 95)
    row = "{:<30s} {:>7.2f}x {:>7.1f}% {:>7.2f}% ${:>6.2f} ${:>6.2f}"
    for kpi in sorted(campaign_kpis, key=lambda x: x.roas, reverse=True)[:10]:
        print(row.format(kpi.campaign_name[:29], kpi.roas,
                         kpi.roi * 100, kpi.ctr * 100, kpi.cpc, kpi.cpa))


def cmd_dashboard(args: argparse.Namespace) -> None:
    """Generate dashboard data and optionally export to JSON."""
    platform_data = fetch_all_platforms(seed=args.seed)
    all_records = [r for rs in platform_data.values() for r in rs]

    simulator = JourneySimulator(seed=args.seed)
    journeys = simulator.generate_journeys(n=args.journeys)
    attribution_results = run_attribution_pipeline(journeys)

    dashboard = generate_dashboard_data(all_records, attribution_results)

    # Append attribution comparison to dashboard data
    dashboard["attribution_comparison"] = {
        mn: {
            "by_channel": result.by_channel,
            "channel_shares": result.channel_shares,
            "total_value": result.total_conversion_value,
        }
        for mn, result in attribution_results.items()
    }

    if args.export:
        path = Path(args.export)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dashboard, indent=2, default=str, ensure_ascii=False))
        print("Dashboard data exported to {}".format(path))
    else:
        text = json.dumps(dashboard, indent=2, default=str, ensure_ascii=False)
        print(text[:3000])
        print("\n... (use --export to save full data to file)")


def cmd_all(args: argparse.Namespace) -> None:
    """Run the full marketing analytics pipeline end-to-end."""
    sep = "=" * 60
    print(sep)
    print("  MARKETING ANALYTICS PLATFORM  --  Full Pipeline")
    print(sep)

    # Step 1 — Data generation
    print("\n[STEP 1/4]  Data Generation")
    platform_data = fetch_all_platforms(seed=args.seed)
    all_records = [r for rs in platform_data.values() for r in rs]
    print("  Performance records: {}".format(len(all_records)))

    simulator = JourneySimulator(seed=args.seed)
    journeys = simulator.generate_journeys(n=args.journeys)
    conv = sum(1 for j in journeys if j.converted)
    print("  Customer journeys: {} ({} converted, {:.1f}%)".format(
        len(journeys), conv, conv / len(journeys) * 100,
    ))

    # Step 2 — Attribution
    print("\n[STEP 2/4]  Attribution Modeling")
    attribution_results = run_attribution_pipeline(journeys)
    for mn, result in attribution_results.items():
        top_ch = max(result.by_channel.items(), key=lambda x: x[1])
        print("  {:20s}  ${:>12,.2f}  |  Top: {:20s} (${:,.2f})".format(
            mn, result.total_conversion_value, top_ch[0], top_ch[1],
        ))

    # Step 3 — KPI calculation
    print("\n[STEP 3/4]  KPI Calculation")
    summary = calculate_summary_kpis(all_records)
    for result in summary.values():
        if result.unit == "percentage":
            print("  {:6s} = {:.2f}%".format(result.name, result.value * 100))
        elif result.unit == "currency":
            print("  {:6s} = ${:.2f}".format(result.name, result.value))
        else:
            print("  {:6s} = {:.2f}".format(result.name, result.value))

    # Step 4 — Dashboard data
    print("\n[STEP 4/4]  Dashboard Data")
    dashboard = generate_dashboard_data(all_records, attribution_results)
    plat_count = len(set(d["platform"] for d in dashboard["daily_by_platform"]))
    print("  Daily records: {} across {} platforms".format(
        len(dashboard["daily_by_platform"]), plat_count,
    ))
    print("  Campaigns: {}".format(len(dashboard["campaign_comparison"])))

    print("\n" + sep)
    print("  PIPELINE COMPLETE")
    print(sep)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _shared_parser() -> argparse.ArgumentParser:
    """Parser with arguments shared across all subcommands."""
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--seed", type=int, default=42,
                   help="Random seed for reproducibility (default: 42)")
    p.add_argument("--journeys", type=int, default=1000,
                   help="Number of customer journeys to simulate (default: 1000)")
    return p


def main() -> None:
    shared = _shared_parser()
    parser = argparse.ArgumentParser(
        description="Marketing Analytics Platform  --  Pipeline CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[shared],
        epilog="""
Examples:
  python run.py generate --journeys 500
  python run.py attribute --model last_click,linear
  python run.py kpis
  python run.py dashboard --export data/dashboard.json
  python run.py all --journeys 10000
        """,
    )

    sub = parser.add_subparsers(dest="command")

    p_gen = sub.add_parser("generate", parents=[shared], add_help=False,
                           help="Generate simulated data")
    p_gen.set_defaults(func=cmd_generate)

    p_attr = sub.add_parser("attribute", parents=[shared], add_help=False,
                            help="Run attribution models")
    p_attr.add_argument("--model", type=str, default=None,
                        help="Comma-separated model keys (last_click,linear,...)")
    p_attr.set_defaults(func=cmd_attribute)

    p_kpi = sub.add_parser("kpis", parents=[shared], add_help=False,
                           help="Calculate marketing KPIs")
    p_kpi.set_defaults(func=cmd_kpis)

    p_dash = sub.add_parser("dashboard", parents=[shared], add_help=False,
                            help="Generate dashboard data")
    p_dash.add_argument("--export", type=str, default=None,
                        help="Export dashboard data to JSON file")
    p_dash.set_defaults(func=cmd_dashboard)

    p_all = sub.add_parser("all", parents=[shared], add_help=False,
                           help="Run full pipeline")
    p_all.set_defaults(func=cmd_all)

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return

    args.func(args)


if __name__ == "__main__":
    main()
