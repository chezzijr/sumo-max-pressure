# Max Pressure Traffic Signal Control

Implementation of the max pressure algorithm for adaptive traffic signal control using SUMO and TraCI.

## Installation

```bash
uv sync
```

## Running Experiments

```bash
# Run fair comparison on a specific grid size
uv run python fair_comparison.py 1x1
uv run python fair_comparison.py 2x2
uv run python fair_comparison.py 3x3
uv run python fair_comparison.py 4x4
```

Both controllers use the same cycle time (25s green + 3s yellow) for fair comparison.

## Results

### Waiting Time Improvement

| Grid | Intersections | Fixed (s) | Max Pressure (s) | Improvement |
|------|---------------|-----------|------------------|-------------|
| 1x1  | 1             | 2.92      | 3.13             | -7.1%       |
| 2x2  | 4             | 2.03      | 1.85             | +8.9%       |
| 3x3  | 9             | 2.58      | 1.75             | +32.3%      |
| 4x4  | 16            | 2.70      | 1.80             | +33.4%      |

### Throughput Improvement

| Grid | Fixed (vehicles) | Max Pressure (vehicles) | Improvement |
|------|------------------|-------------------------|-------------|
| 1x1  | 15,896           | 15,966                  | +0.4%       |
| 2x2  | 17,377           | 17,195                  | -1.0%       |
| 3x3  | 17,396           | 17,399                  | +0.0%       |
| 4x4  | 16,981           | 16,999                  | +0.1%       |

### Queue Length Improvement

| Grid | Fixed | Max Pressure | Improvement |
|------|-------|--------------|-------------|
| 1x1  | 1.75  | 1.64         | +6.4%       |
| 2x2  | 0.26  | 0.26         | +3.0%       |
| 3x3  | 0.21  | 0.15         | +26.6%      |
| 4x4  | 0.15  | 0.11         | +26.3%      |

### Heavy Traffic Performance

| Grid | Fixed Wait (s) | Max Pressure Wait (s) | Improvement |
|------|----------------|----------------------|-------------|
| 1x1  | 5.97           | 5.97                 | 0.0%        |
| 2x2  | 3.68           | 16.49                | -348.5%     |
| 3x3  | 2.74           | 1.92                 | +30.1%      |
| 4x4  | 2.75           | 2.13                 | +22.5%      |

## Key Findings

1. **Max pressure performance scales with network size:**
   - 1x1: -5% (overhead > benefit, single intersection)
   - 2x2: +9% (marginal benefit, fails under heavy load)
   - 3x3: +32% (significant benefit, handles heavy traffic)
   - 4x4: +33% (significant benefit, handles heavy traffic)

2. **Throughput is nearly identical** - max pressure reduces waiting time, not road capacity.

3. **Heavy traffic:** Max pressure fails on small grids (2x2) but works well on larger grids (3x3+).
