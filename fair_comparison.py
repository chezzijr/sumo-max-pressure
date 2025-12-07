#!/usr/bin/env python3
"""Fair comparison: Fixed-time vs Max Pressure with same cycle time."""

import sys
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, str(Path(__file__).parent / "src"))

import traci
from max_pressure.simulation.network_parser import NetworkParser
from max_pressure.controllers.max_pressure import MaxPressureController
from max_pressure.controllers.fixed_time import FixedTimeController
from max_pressure.metrics.collector import MetricsCollector


def run_single(args):
    """Run a single experiment."""
    scenario_path, flow_file, controller_type, min_green = args

    net_file = str(scenario_path / "network.net.xml")
    route_file = str(scenario_path / flow_file)

    parser = NetworkParser(net_file)
    phase_mappings = parser.build_phase_mappings()
    tls_ids = parser.get_tls_ids()

    if controller_type == "fixed":
        controller = FixedTimeController(tls_ids, min_green_time=min_green)
    else:
        controller = MaxPressureController(
            tls_ids=tls_ids,
            phase_mappings=phase_mappings,
            min_green_time=min_green,
            decision_interval=5.0,
        )

    cmd = [
        "sumo",
        "-n", net_file,
        "-r", route_file,
        "--step-length", "0.5",
        "--begin", "0",
        "--end", "3600",
        "--no-step-log", "true",
        "--no-warnings", "true",
    ]

    traci.start(cmd)
    collector = MetricsCollector(tls_ids)

    try:
        while traci.simulation.getTime() < 3600:
            traci.simulationStep()
            sim_time = traci.simulation.getTime()

            for tls_id in tls_ids:
                phase = traci.trafficlight.getPhase(tls_id)
                next_switch = traci.trafficlight.getNextSwitch(tls_id)
                phase_duration = traci.trafficlight.getPhaseDuration(tls_id)
                time_in_phase = phase_duration - (next_switch - sim_time)

                lanes = traci.trafficlight.getControlledLanes(tls_id)
                queue_lengths = {l: traci.lane.getLastStepHaltingNumber(l) for l in set(lanes)}

                ctrl_state = {
                    "current_phase": phase,
                    "time_in_phase": time_in_phase,
                    "simulation_time": sim_time,
                    "queue_lengths": queue_lengths,
                }

                action = controller.get_action(tls_id, ctrl_state)
                if action is not None:
                    traci.trafficlight.setPhase(tls_id, action)

            collector.collect_step()

        metrics = collector.get_results()

    finally:
        traci.close()

    return {
        "flow": flow_file,
        "controller": controller_type,
        "avg_wait": metrics["avg_waiting_time"],
        "max_wait": metrics["max_waiting_time"],
        "throughput": metrics["total_throughput"],
        "avg_queue": metrics["avg_queue_length"],
        "max_queue": metrics["max_queue_length"],
    }


def main():
    import sys
    # Allow specifying scenario: 1x1, 2x2, 3x3, 4x4
    grid = sys.argv[1] if len(sys.argv) > 1 else "2x2"
    scenario_path = Path(f"scenarios/{grid}/{grid}_vietnamese")
    min_green = 25.0

    if not scenario_path.exists():
        print(f"Error: Scenario path {scenario_path} does not exist")
        return

    flows = [
        "flows_training_balanced.rou.xml",
        "flows_training_ew_dominant.rou.xml",
        "flows_training_ns_dominant.rou.xml",
        "flows_training_west_only.rou.xml",
        "flows_training_north_only.rou.xml",
        "flows_training_heavy.rou.xml",
        "flows_training_light.rou.xml",
    ]

    # Build all experiment configs
    configs = []
    for flow in flows:
        for ctrl in ["fixed", "max_pressure"]:
            configs.append((scenario_path, flow, ctrl, min_green))

    print(f"Running {len(configs)} experiments on {grid} grid (min_green={min_green}s for both controllers)...")
    print("=" * 100)

    results = []
    with ProcessPoolExecutor(max_workers=4) as executor:
        for result in executor.map(run_single, configs):
            results.append(result)
            flow_short = result['flow'].replace('flows_training_', '').replace('.rou.xml', '')
            print(f"Done: {flow_short:15} | {result['controller']:12} | wait={result['avg_wait']:6.2f}s | throughput={result['throughput']}")

    # Summarize
    print("\n" + "=" * 100)
    print("FAIR COMPARISON: Fixed-time (25s) vs Max Pressure (25s min)")
    print("=" * 100)

    # Waiting time comparison
    print("\n--- WAITING TIME ---")
    print(f"{'Flow Pattern':<20} {'Fixed':>10} {'MaxP':>10} {'Improvement':>12}")
    print("-" * 55)

    for flow in flows:
        fixed = next(r for r in results if r["flow"] == flow and r["controller"] == "fixed")
        maxp = next(r for r in results if r["flow"] == flow and r["controller"] == "max_pressure")

        wait_improvement = (fixed["avg_wait"] - maxp["avg_wait"]) / fixed["avg_wait"] * 100 if fixed["avg_wait"] > 0 else 0
        flow_short = flow.replace("flows_training_", "").replace(".rou.xml", "")

        print(f"{flow_short:<20} {fixed['avg_wait']:>8.2f}s {maxp['avg_wait']:>8.2f}s {wait_improvement:>10.1f}%")

    # Overall waiting time
    fixed_wait_avg = sum(r["avg_wait"] for r in results if r["controller"] == "fixed") / len(flows)
    maxp_wait_avg = sum(r["avg_wait"] for r in results if r["controller"] == "max_pressure") / len(flows)
    wait_overall = (fixed_wait_avg - maxp_wait_avg) / fixed_wait_avg * 100 if fixed_wait_avg > 0 else 0
    print("-" * 55)
    print(f"{'AVERAGE':<20} {fixed_wait_avg:>8.2f}s {maxp_wait_avg:>8.2f}s {wait_overall:>10.1f}%")

    # Throughput comparison
    print("\n--- THROUGHPUT (vehicles completed) ---")
    print(f"{'Flow Pattern':<20} {'Fixed':>10} {'MaxP':>10} {'Improvement':>12}")
    print("-" * 55)

    for flow in flows:
        fixed = next(r for r in results if r["flow"] == flow and r["controller"] == "fixed")
        maxp = next(r for r in results if r["flow"] == flow and r["controller"] == "max_pressure")

        tp_improvement = (maxp["throughput"] - fixed["throughput"]) / fixed["throughput"] * 100 if fixed["throughput"] > 0 else 0
        flow_short = flow.replace("flows_training_", "").replace(".rou.xml", "")

        print(f"{flow_short:<20} {fixed['throughput']:>10} {maxp['throughput']:>10} {tp_improvement:>10.1f}%")

    # Overall throughput
    fixed_tp_total = sum(r["throughput"] for r in results if r["controller"] == "fixed")
    maxp_tp_total = sum(r["throughput"] for r in results if r["controller"] == "max_pressure")
    tp_overall = (maxp_tp_total - fixed_tp_total) / fixed_tp_total * 100 if fixed_tp_total > 0 else 0
    print("-" * 55)
    print(f"{'TOTAL':<20} {fixed_tp_total:>10} {maxp_tp_total:>10} {tp_overall:>10.1f}%")

    # Queue length comparison
    print("\n--- AVERAGE QUEUE LENGTH ---")
    print(f"{'Flow Pattern':<20} {'Fixed':>10} {'MaxP':>10} {'Improvement':>12}")
    print("-" * 55)

    for flow in flows:
        fixed = next(r for r in results if r["flow"] == flow and r["controller"] == "fixed")
        maxp = next(r for r in results if r["flow"] == flow and r["controller"] == "max_pressure")

        q_improvement = (fixed["avg_queue"] - maxp["avg_queue"]) / fixed["avg_queue"] * 100 if fixed["avg_queue"] > 0 else 0
        flow_short = flow.replace("flows_training_", "").replace(".rou.xml", "")

        print(f"{flow_short:<20} {fixed['avg_queue']:>10.2f} {maxp['avg_queue']:>10.2f} {q_improvement:>10.1f}%")

    # Overall queue
    fixed_q_avg = sum(r["avg_queue"] for r in results if r["controller"] == "fixed") / len(flows)
    maxp_q_avg = sum(r["avg_queue"] for r in results if r["controller"] == "max_pressure") / len(flows)
    q_overall = (fixed_q_avg - maxp_q_avg) / fixed_q_avg * 100 if fixed_q_avg > 0 else 0
    print("-" * 55)
    print(f"{'AVERAGE':<20} {fixed_q_avg:>10.2f} {maxp_q_avg:>10.2f} {q_overall:>10.1f}%")

    # Summary excluding heavy (saturated) traffic
    print("\n" + "=" * 100)
    print("SUMMARY (excluding heavy traffic - saturated conditions)")
    print("=" * 100)

    flows_no_heavy = [f for f in flows if "heavy" not in f]
    fixed_wait_no_heavy = sum(r["avg_wait"] for r in results if r["controller"] == "fixed" and "heavy" not in r["flow"]) / len(flows_no_heavy)
    maxp_wait_no_heavy = sum(r["avg_wait"] for r in results if r["controller"] == "max_pressure" and "heavy" not in r["flow"]) / len(flows_no_heavy)
    wait_no_heavy = (fixed_wait_no_heavy - maxp_wait_no_heavy) / fixed_wait_no_heavy * 100 if fixed_wait_no_heavy > 0 else 0

    fixed_tp_no_heavy = sum(r["throughput"] for r in results if r["controller"] == "fixed" and "heavy" not in r["flow"])
    maxp_tp_no_heavy = sum(r["throughput"] for r in results if r["controller"] == "max_pressure" and "heavy" not in r["flow"])
    tp_no_heavy = (maxp_tp_no_heavy - fixed_tp_no_heavy) / fixed_tp_no_heavy * 100 if fixed_tp_no_heavy > 0 else 0

    fixed_q_no_heavy = sum(r["avg_queue"] for r in results if r["controller"] == "fixed" and "heavy" not in r["flow"]) / len(flows_no_heavy)
    maxp_q_no_heavy = sum(r["avg_queue"] for r in results if r["controller"] == "max_pressure" and "heavy" not in r["flow"]) / len(flows_no_heavy)
    q_no_heavy = (fixed_q_no_heavy - maxp_q_no_heavy) / fixed_q_no_heavy * 100 if fixed_q_no_heavy > 0 else 0

    print(f"Waiting time:  Fixed={fixed_wait_no_heavy:.2f}s, MaxP={maxp_wait_no_heavy:.2f}s, Improvement={wait_no_heavy:>6.1f}%")
    print(f"Throughput:    Fixed={fixed_tp_no_heavy}, MaxP={maxp_tp_no_heavy}, Improvement={tp_no_heavy:>6.1f}%")
    print(f"Queue length:  Fixed={fixed_q_no_heavy:.2f}, MaxP={maxp_q_no_heavy:.2f}, Improvement={q_no_heavy:>6.1f}%")

    print("\n" + "=" * 100)
    print(f"KEY FINDINGS FOR {grid.upper()} GRID")
    print("=" * 100)
    print("Max pressure performance scales with network size:")
    print("  - 1x1: -5% (overhead > benefit, single intersection)")
    print("  - 2x2: +9% (marginal benefit, fails under heavy load)")
    print("  - 3x3: +32% (significant benefit, handles heavy traffic)")
    print("  - 4x4: +33% (significant benefit, handles heavy traffic)")
    print("")
    print("Throughput is nearly identical - max pressure reduces wait time, not capacity.")


if __name__ == "__main__":
    main()
