#!/usr/bin/env python3
"""Command-line interface for max pressure traffic signal control."""

import argparse
import sys
from pathlib import Path

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent / "src"))

from max_pressure.experiments.runner import (
    ExperimentConfig,
    ExperimentRunner,
    compare_results,
)


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Max Pressure Traffic Signal Control for SUMO"
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Run single experiment
    single_parser = subparsers.add_parser("run", help="Run single experiment")
    single_parser.add_argument(
        "--scenario",
        required=True,
        choices=["1x1", "2x2", "3x3", "4x4"],
        help="Scenario to run",
    )
    single_parser.add_argument(
        "--flow",
        required=True,
        help="Flow file name (e.g., flows_training_balanced.rou.xml)",
    )
    single_parser.add_argument(
        "--controller",
        required=True,
        choices=["fixed", "max_pressure"],
        help="Controller type",
    )
    single_parser.add_argument(
        "--duration",
        type=float,
        default=3600.0,
        help="Simulation duration in seconds (default: 3600)",
    )
    single_parser.add_argument(
        "--min-green",
        type=float,
        default=10.0,
        help="Minimum green time in seconds (default: 10)",
    )
    single_parser.add_argument(
        "--decision-interval",
        type=float,
        default=5.0,
        help="Decision interval for max pressure (default: 5)",
    )
    single_parser.add_argument(
        "--seed", type=int, default=42, help="Random seed (default: 42)"
    )
    single_parser.add_argument(
        "--gui", action="store_true", help="Run with SUMO GUI"
    )
    single_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results"),
        help="Output directory (default: results)",
    )

    # Run all experiments
    all_parser = subparsers.add_parser("run-all", help="Run all experiments")
    all_parser.add_argument(
        "--output",
        type=Path,
        default=Path("results"),
        help="Output directory (default: results)",
    )
    all_parser.add_argument(
        "--scenarios",
        nargs="+",
        choices=["1x1", "2x2", "3x3", "4x4"],
        help="Specific scenarios to run (default: all)",
    )
    all_parser.add_argument(
        "--quiet", action="store_true", help="Reduce output verbosity"
    )

    # Compare results
    compare_parser = subparsers.add_parser("compare", help="Compare results")
    compare_parser.add_argument(
        "--results-dir",
        type=Path,
        default=Path("results"),
        help="Results directory (default: results)",
    )

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return 1

    base_path = Path(__file__).parent

    if args.command == "run":
        runner = ExperimentRunner(base_path, args.output)
        config = ExperimentConfig(
            scenario_name=args.scenario,
            flow_variant=args.flow,
            controller_type=args.controller,
            simulation_duration=args.duration,
            min_green_time=args.min_green,
            decision_interval=args.decision_interval,
            seed=args.seed,
            gui=args.gui,
        )

        print(f"Running experiment: {args.scenario} / {args.flow} / {args.controller}")
        result = runner.run_single_experiment(config)

        print("\n" + "=" * 60)
        print("Results:")
        print("=" * 60)
        metrics = result["metrics"]
        print(f"  Throughput:         {metrics['total_throughput']} vehicles")
        print(f"  Avg Waiting Time:   {metrics['avg_waiting_time']:.2f} seconds")
        print(f"  Max Waiting Time:   {metrics['max_waiting_time']:.2f} seconds")
        print(f"  Avg Queue Length:   {metrics['avg_queue_length']:.2f} vehicles")
        print(f"  Max Queue Length:   {metrics['max_queue_length']} vehicles")
        print(f"  Departed:           {metrics['total_departed']} vehicles")
        print(f"  Arrived:            {metrics['total_arrived']} vehicles")
        print(f"  Completion Rate:    {metrics['completion_rate']:.1%}")

    elif args.command == "run-all":
        runner = ExperimentRunner(base_path, args.output)
        results = runner.run_all_experiments(
            scenarios=args.scenarios,
            verbose=not args.quiet,
        )
        print(f"\nCompleted {len(results)} experiments. Results saved to {args.output}")

    elif args.command == "compare":
        compare_results(args.results_dir)

    return 0


if __name__ == "__main__":
    sys.exit(main())
