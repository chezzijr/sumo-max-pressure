"""Metrics collection during SUMO simulation."""

import statistics
from dataclasses import dataclass, field
from typing import Any, Dict, List

import traci


@dataclass
class SimulationMetrics:
    """Aggregated simulation metrics."""

    # Waiting time metrics
    total_waiting_time: float = 0.0
    avg_waiting_time: float = 0.0
    max_waiting_time: float = 0.0

    # Queue metrics
    avg_queue_length: float = 0.0
    max_queue_length: int = 0
    total_queue_samples: int = 0

    # Throughput metrics
    total_throughput: int = 0
    total_departed: int = 0
    total_arrived: int = 0
    completion_rate: float = 0.0

    # Time series data (for plotting)
    queue_lengths_over_time: List[float] = field(default_factory=list)
    waiting_time_over_time: List[float] = field(default_factory=list)
    throughput_over_time: List[int] = field(default_factory=list)


class MetricsCollector:
    """Collects metrics during SUMO simulation."""

    def __init__(
        self,
        tls_ids: List[str],
        collection_interval: float = 60.0,
    ):
        """Initialize metrics collector.

        Args:
            tls_ids: List of traffic light IDs to collect metrics for.
            collection_interval: Seconds between time series data points.
        """
        self.tls_ids = tls_ids
        self.collection_interval = collection_interval

        # Step-by-step data
        self._queue_lengths: List[int] = []
        self._waiting_times: List[float] = []
        self._step_waiting_times: List[float] = []

        # Cumulative counts
        self._total_departed = 0
        self._total_arrived = 0

        # Time series
        self._last_collection_time = 0.0
        self._ts_queues: List[float] = []
        self._ts_waiting: List[float] = []
        self._ts_throughput: List[int] = []
        self._ts_arrived_since_last: int = 0

    def collect_step(self) -> None:
        """Collect metrics for current simulation step."""
        try:
            sim_time = traci.simulation.getTime()
        except traci.TraCIException:
            return

        # Collect queue lengths from all TLS-controlled lanes
        total_queue = 0
        lanes_checked = set()

        for tls_id in self.tls_ids:
            try:
                lanes = traci.trafficlight.getControlledLanes(tls_id)
                for lane in lanes:
                    if lane in lanes_checked:
                        continue
                    lanes_checked.add(lane)

                    try:
                        queue = traci.lane.getLastStepHaltingNumber(lane)
                        total_queue += queue
                        self._queue_lengths.append(queue)
                    except traci.TraCIException:
                        pass
            except traci.TraCIException:
                pass

        # Collect waiting times for all vehicles
        step_waiting = 0.0
        max_waiting = 0.0
        try:
            vehicle_ids = traci.vehicle.getIDList()
            for veh_id in vehicle_ids:
                try:
                    waiting = traci.vehicle.getWaitingTime(veh_id)
                    step_waiting += waiting
                    max_waiting = max(max_waiting, waiting)
                    self._waiting_times.append(waiting)
                except traci.TraCIException:
                    pass
        except traci.TraCIException:
            pass

        self._step_waiting_times.append(step_waiting)

        # Track departed and arrived
        try:
            self._total_departed += traci.simulation.getDepartedNumber()
            arrived = traci.simulation.getArrivedNumber()
            self._total_arrived += arrived
            self._ts_arrived_since_last += arrived
        except traci.TraCIException:
            pass

        # Time series collection at intervals
        if sim_time - self._last_collection_time >= self.collection_interval:
            self._ts_queues.append(float(total_queue))
            self._ts_waiting.append(step_waiting)
            self._ts_throughput.append(self._ts_arrived_since_last)

            self._ts_arrived_since_last = 0
            self._last_collection_time = sim_time

    def get_results(self) -> Dict[str, Any]:
        """Calculate and return final metrics.

        Returns:
            Dict with all metric values.
        """
        metrics = SimulationMetrics()

        # Waiting time metrics
        if self._waiting_times:
            metrics.total_waiting_time = sum(self._step_waiting_times)
            metrics.avg_waiting_time = statistics.mean(self._waiting_times)
            metrics.max_waiting_time = max(self._waiting_times)

        # Queue metrics
        if self._queue_lengths:
            metrics.avg_queue_length = statistics.mean(self._queue_lengths)
            metrics.max_queue_length = max(self._queue_lengths)
            metrics.total_queue_samples = len(self._queue_lengths)

        # Throughput metrics
        metrics.total_throughput = self._total_arrived
        metrics.total_departed = self._total_departed
        metrics.total_arrived = self._total_arrived

        if self._total_departed > 0:
            metrics.completion_rate = self._total_arrived / self._total_departed

        # Time series
        metrics.queue_lengths_over_time = self._ts_queues
        metrics.waiting_time_over_time = self._ts_waiting
        metrics.throughput_over_time = self._ts_throughput

        return {
            "total_waiting_time": metrics.total_waiting_time,
            "avg_waiting_time": metrics.avg_waiting_time,
            "max_waiting_time": metrics.max_waiting_time,
            "avg_queue_length": metrics.avg_queue_length,
            "max_queue_length": metrics.max_queue_length,
            "total_queue_samples": metrics.total_queue_samples,
            "total_throughput": metrics.total_throughput,
            "total_departed": metrics.total_departed,
            "total_arrived": metrics.total_arrived,
            "completion_rate": metrics.completion_rate,
            "queue_lengths_over_time": metrics.queue_lengths_over_time,
            "waiting_time_over_time": metrics.waiting_time_over_time,
            "throughput_over_time": metrics.throughput_over_time,
        }

    def reset(self) -> None:
        """Reset collector state for a new run."""
        self._queue_lengths.clear()
        self._waiting_times.clear()
        self._step_waiting_times.clear()
        self._total_departed = 0
        self._total_arrived = 0
        self._last_collection_time = 0.0
        self._ts_queues.clear()
        self._ts_waiting.clear()
        self._ts_throughput.clear()
        self._ts_arrived_since_last = 0
