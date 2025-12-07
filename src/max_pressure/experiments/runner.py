"""Experiment orchestration for comparing controllers."""

import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..controllers.fixed_time import FixedTimeController
from ..controllers.max_pressure import MaxPressureController
from ..metrics.collector import MetricsCollector
from ..simulation.network_parser import NetworkParser
from ..simulation.runner import SimulationConfig, SimulationRunner


@dataclass
class ExperimentConfig:
    """Configuration for a single experiment."""

    scenario_name: str  # e.g., "1x1", "2x2"
    flow_variant: str  # e.g., "flows.rou.xml", "flows_training_balanced.rou.xml"
    controller_type: str  # "fixed" or "max_pressure"
    simulation_duration: float = 3600.0
    min_green_time: float = 25.0  # More realistic: allows adaptation while not too short
    decision_interval: float = 5.0
    seed: int = 42
    gui: bool = False


def _run_experiment_worker(args: tuple) -> Dict[str, Any]:
    """Worker function for parallel execution.

    Args:
        args: Tuple of (base_path, config_dict)

    Returns:
        Experiment result dict.
    """
    base_path, config_dict = args
    config = ExperimentConfig(**config_dict)

    base_path = Path(base_path)
    scenario_path = base_path / "scenarios" / config.scenario_name / f"{config.scenario_name}_vietnamese"
    net_file = str(scenario_path / "network.net.xml")
    route_file = str(scenario_path / config.flow_variant)

    try:
        # Parse network
        parser = NetworkParser(net_file)
        phase_mappings = parser.build_phase_mappings()
        tls_ids = parser.get_tls_ids()

        # Create controller
        if config.controller_type == "fixed":
            controller = FixedTimeController(tls_ids, config.min_green_time)
        else:
            controller = MaxPressureController(
                tls_ids=tls_ids,
                phase_mappings=phase_mappings,
                min_green_time=config.min_green_time,
                decision_interval=config.decision_interval,
            )

        # Create simulation config
        sim_config = SimulationConfig(
            net_file=net_file,
            route_file=route_file,
            end=config.simulation_duration,
            sumo_seed=config.seed,
            gui=config.gui,
        )

        # Run simulation
        runner = SimulationRunner(sim_config, controller)
        collector = MetricsCollector(tls_ids)
        metrics = runner.run(collector)

        return {
            "config": asdict(config),
            "metrics": metrics,
        }
    except Exception as e:
        return {
            "config": asdict(config),
            "error": str(e),
        }


class ExperimentRunner:
    """Orchestrates running experiments across scenarios."""

    SCENARIOS = ["1x1", "2x2", "3x3", "4x4"]

    FLOW_VARIANTS = [
        "flows.rou.xml",
        "flows_training_balanced.rou.xml",
        "flows_training_ew_dominant.rou.xml",
        "flows_training_heavy.rou.xml",
        "flows_training_light.rou.xml",
        "flows_training_north_only.rou.xml",
        "flows_training_ns_dominant.rou.xml",
        "flows_training_time_varying.rou.xml",
        "flows_training_west_only.rou.xml",
    ]

    def __init__(self, base_path: Path, results_path: Path):
        """Initialize experiment runner.

        Args:
            base_path: Base path containing scenarios directory.
            results_path: Directory to save results.
        """
        self.base_path = Path(base_path)
        self.results_path = Path(results_path)
        self.results_path.mkdir(parents=True, exist_ok=True)

    def get_scenario_path(self, scenario: str) -> Path:
        """Get path to scenario directory.

        Args:
            scenario: Scenario name (e.g., "1x1").

        Returns:
            Path to scenario directory.
        """
        return self.base_path / "scenarios" / scenario / f"{scenario}_vietnamese"

    def run_single_experiment(
        self,
        config: ExperimentConfig,
        verbose: bool = True,
    ) -> Dict[str, Any]:
        """Run a single experiment and return metrics.

        Args:
            config: Experiment configuration.
            verbose: Print progress messages.

        Returns:
            Dict containing config and metrics.
        """
        scenario_path = self.get_scenario_path(config.scenario_name)
        net_file = str(scenario_path / "network.net.xml")
        route_file = str(scenario_path / config.flow_variant)

        if verbose:
            print(f"  Loading network: {net_file}")

        # Parse network
        parser = NetworkParser(net_file)
        phase_mappings = parser.build_phase_mappings()
        tls_ids = parser.get_tls_ids()

        if verbose:
            print(f"  Found {len(tls_ids)} traffic lights: {tls_ids}")

        # Create controller
        if config.controller_type == "fixed":
            controller = FixedTimeController(tls_ids, config.min_green_time)
        else:
            controller = MaxPressureController(
                tls_ids=tls_ids,
                phase_mappings=phase_mappings,
                min_green_time=config.min_green_time,
                decision_interval=config.decision_interval,
            )

        # Create simulation config
        sim_config = SimulationConfig(
            net_file=net_file,
            route_file=route_file,
            end=config.simulation_duration,
            sumo_seed=config.seed,
            gui=config.gui,
        )

        # Run simulation
        if verbose:
            print(f"  Running simulation for {config.simulation_duration}s...")

        runner = SimulationRunner(sim_config, controller)
        collector = MetricsCollector(tls_ids)
        metrics = runner.run(collector)

        if verbose:
            print(
                f"  Completed: throughput={metrics['total_throughput']}, "
                f"avg_wait={metrics['avg_waiting_time']:.2f}s"
            )

        return {
            "config": asdict(config),
            "metrics": metrics,
        }

    def run_all_experiments(
        self,
        scenarios: Optional[List[str]] = None,
        flow_variants: Optional[List[str]] = None,
        verbose: bool = True,
        max_workers: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Run experiments across all scenarios and variants in parallel.

        Args:
            scenarios: List of scenarios to run (default: all).
            flow_variants: List of flow variants to run (default: all).
            verbose: Print progress messages.
            max_workers: Max parallel workers (default: CPU count).

        Returns:
            List of experiment results.
        """
        scenarios = scenarios or self.SCENARIOS
        flow_variants = flow_variants or self.FLOW_VARIANTS

        # Build list of all experiment configs
        configs = []
        for scenario in scenarios:
            for flow_file in flow_variants:
                for controller_type in ["fixed", "max_pressure"]:
                    config = ExperimentConfig(
                        scenario_name=scenario,
                        flow_variant=flow_file,
                        controller_type=controller_type,
                    )
                    configs.append((str(self.base_path), asdict(config)))

        total = len(configs)
        if max_workers is None:
            max_workers = min(os.cpu_count() or 4, 8)  # Cap at 8 to avoid overwhelming system

        if verbose:
            print(f"Running {total} experiments with {max_workers} parallel workers...")

        results = []
        completed = 0

        with ProcessPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(_run_experiment_worker, cfg): cfg for cfg in configs}

            for future in as_completed(futures):
                completed += 1
                try:
                    result = future.result()
                    results.append(result)

                    # Save intermediate result
                    self._save_result(result)

                    if verbose:
                        cfg = result["config"]
                        if "error" in result:
                            print(f"[{completed}/{total}] ERROR: {cfg['scenario_name']}/{cfg['flow_variant']}/{cfg['controller_type']}")
                        else:
                            metrics = result["metrics"]
                            print(
                                f"[{completed}/{total}] {cfg['scenario_name']}/{cfg['flow_variant']}/{cfg['controller_type']} "
                                f"- wait={metrics['avg_waiting_time']:.2f}s, throughput={metrics['total_throughput']}"
                            )
                except Exception as e:
                    if verbose:
                        print(f"[{completed}/{total}] FAILED: {e}")

        # Save summary
        self._save_summary(results)

        return results

    def _save_result(self, result: Dict[str, Any]) -> None:
        """Save individual experiment result.

        Args:
            result: Experiment result dict.
        """
        config = result["config"]
        flow_name = Path(config["flow_variant"]).stem
        filename = (
            f"{config['scenario_name']}_{flow_name}_{config['controller_type']}.json"
        )
        filepath = self.results_path / filename

        # Remove time series for JSON (can be large)
        result_copy = result.copy()
        if "metrics" in result_copy:
            metrics_copy = result_copy["metrics"].copy()
            metrics_copy.pop("queue_lengths_over_time", None)
            metrics_copy.pop("waiting_time_over_time", None)
            metrics_copy.pop("throughput_over_time", None)
            result_copy["metrics"] = metrics_copy

        with open(filepath, "w") as f:
            json.dump(result_copy, f, indent=2)

    def _save_summary(self, results: List[Dict[str, Any]]) -> None:
        """Save summary CSV for easy comparison.

        Args:
            results: List of all experiment results.
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_path = self.results_path / f"summary_{timestamp}.csv"

        with open(csv_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "scenario",
                    "flow_variant",
                    "controller",
                    "avg_waiting_time",
                    "max_waiting_time",
                    "avg_queue_length",
                    "max_queue_length",
                    "throughput",
                    "departed",
                    "arrived",
                    "completion_rate",
                ]
            )

            for result in results:
                config = result["config"]
                metrics = result.get("metrics", {})

                if "error" in result:
                    continue

                writer.writerow(
                    [
                        config["scenario_name"],
                        config["flow_variant"],
                        config["controller_type"],
                        f"{metrics.get('avg_waiting_time', 0):.2f}",
                        f"{metrics.get('max_waiting_time', 0):.2f}",
                        f"{metrics.get('avg_queue_length', 0):.2f}",
                        metrics.get("max_queue_length", 0),
                        metrics.get("total_throughput", 0),
                        metrics.get("total_departed", 0),
                        metrics.get("total_arrived", 0),
                        f"{metrics.get('completion_rate', 0):.2%}",
                    ]
                )

        print(f"\nSummary saved to: {csv_path}")


def compare_results(results_dir: Path) -> None:
    """Load and display comparison of results.

    Args:
        results_dir: Directory containing result files.
    """
    results_dir = Path(results_dir)

    # Find most recent summary file
    summary_files = sorted(results_dir.glob("summary_*.csv"))
    if not summary_files:
        print("No summary files found.")
        return

    latest = summary_files[-1]
    print(f"\nLoading: {latest}")
    print("-" * 80)

    # Read and display
    with open(latest) as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    # Group by scenario and flow
    from collections import defaultdict

    grouped = defaultdict(dict)
    for row in rows:
        key = (row["scenario"], row["flow_variant"])
        grouped[key][row["controller"]] = row

    # Print comparison
    print(
        f"{'Scenario':<8} {'Flow':<35} {'Controller':<12} "
        f"{'Avg Wait':<10} {'Throughput':<12}"
    )
    print("-" * 80)

    for (scenario, flow), controllers in sorted(grouped.items()):
        for ctrl_type in ["fixed", "max_pressure"]:
            if ctrl_type in controllers:
                row = controllers[ctrl_type]
                flow_short = Path(flow).stem[:30]
                print(
                    f"{scenario:<8} {flow_short:<35} {ctrl_type:<12} "
                    f"{row['avg_waiting_time']:<10} {row['throughput']:<12}"
                )
        print()
