"""3D occupancy grid with explicit FREE, OCCUPIED and UNKNOWN voxels.

Rules
- Every voxel starts UNKNOWN. A real scene is never initialised as free space.
- FREE comes only from explicit observed-free regions, or from a synthetic benchmark that declares
  its free-space assumption (allowed only in SYNTHETIC_BENCHMARK mode).
- Solid objects mark voxels OCCUPIED using the true oriented box, not its bounding box.
- Unknown regions and unknown_region objects force UNKNOWN; they are never traversable.
- Memory is bounded by max_cells, checked before any allocation.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .analysis_modes import Mode
from .contracts import ScientificError, VoxelState
from .geometry import GridMap, points_inside_box
from .scene_adapter import OPENING_TYPES, SOLID_TYPES, UNKNOWN_TYPES, ScientificScene

DEFAULT_MAX_CELLS = 5_000_000


@dataclass
class OccupancyGrid:
    states: np.ndarray  # uint8, values from VoxelState
    grid: GridMap
    bounds_min: np.ndarray
    bounds_max: np.ndarray
    default_state: VoxelState
    assumptions: list[str]

    def counts(self) -> dict[str, int]:
        return {
            "FREE": int(np.count_nonzero(self.states == VoxelState.FREE)),
            "OCCUPIED": int(np.count_nonzero(self.states == VoxelState.OCCUPIED)),
            "UNKNOWN": int(np.count_nonzero(self.states == VoxelState.UNKNOWN)),
        }

    def state_at_world(self, point) -> VoxelState | None:
        idx = self.grid.world_to_index(point)
        if idx is None:
            return None
        return VoxelState(int(self.states[idx]))

    def summary(self) -> dict:
        total = int(self.states.size)
        counts = self.counts()
        return {
            **self.grid.to_dict(),
            "bounds_min_m": [float(v) for v in self.bounds_min],
            "bounds_max_m": [float(v) for v in self.bounds_max],
            "cell_count": total,
            "counts": counts,
            "fractions": {k: (v / total if total else 0.0) for k, v in counts.items()},
            "default_state": self.default_state.name,
            "assumptions": list(self.assumptions),
        }


def build_occupancy(
    scene: ScientificScene,
    *,
    bounds_min,
    bounds_max,
    resolution: float,
    default_state: VoxelState = VoxelState.UNKNOWN,
    max_cells: int = DEFAULT_MAX_CELLS,
) -> OccupancyGrid:
    if not resolution or resolution <= 0:
        raise ScientificError("INVALID_INPUT", "resolution must be positive.")
    lo = np.asarray(bounds_min, dtype=float)
    hi = np.asarray(bounds_max, dtype=float)
    if lo.shape != (3,) or hi.shape != (3,) or not np.all(np.isfinite(lo)) or not np.all(np.isfinite(hi)):
        raise ScientificError("INVALID_INPUT", "bounds must be two finite 3-vectors.")
    if not np.all(hi > lo):
        raise ScientificError("INVALID_INPUT", "bounds_max must exceed bounds_min on every axis.")
    shape = tuple(int(np.ceil((hi - lo)[i] / resolution)) for i in range(3))
    cells = int(np.prod(shape))
    if cells > max_cells:
        raise ScientificError(
            "GRID_TOO_LARGE",
            f"Grid would have {cells:,} voxels (limit {max_cells:,}). Increase the resolution or shrink the bounds.",
        )
    assumptions: list[str] = []
    if default_state == VoxelState.FREE:
        if scene.analysis_mode != Mode.SYNTHETIC_BENCHMARK.value:
            raise ScientificError(
                "UNSAFE_DEFAULT",
                "A FREE default is allowed only for SYNTHETIC_BENCHMARK scenes. Real scenes default to UNKNOWN.",
            )
        assumptions.append("Benchmark assumption: all space not otherwise declared is free.")

    grid = GridMap(lo, resolution, shape)
    states = np.full(shape, int(default_state), dtype=np.uint8)

    # 1. Observed free space (explicit only).
    for region in scene.regions_of("observed_free"):
        _paint_box(states, grid, region["min"], region["max"], VoxelState.FREE)
    # 2. Solid objects and ground.
    for obj in scene.objects.values():
        if obj.type in SOLID_TYPES:
            _paint_oriented(states, grid, obj, VoxelState.OCCUPIED)
    for region in scene.regions_of("ground"):
        _paint_box(states, grid, region["min"], region["max"], VoxelState.OCCUPIED)
    # 3. Openings carve passages through solids; unknown regions override everything.
    for obj in scene.objects.values():
        if obj.type in OPENING_TYPES:
            _paint_oriented(states, grid, obj, VoxelState.FREE)
    for region in scene.regions_of("unknown"):
        _paint_box(states, grid, region["min"], region["max"], VoxelState.UNKNOWN)
    for obj in scene.objects.values():
        if obj.type in UNKNOWN_TYPES:
            _paint_oriented(states, grid, obj, VoxelState.UNKNOWN)

    return OccupancyGrid(
        states=states,
        grid=grid,
        bounds_min=lo,
        bounds_max=hi,
        default_state=default_state,
        assumptions=assumptions,
    )


def _voxel_centres(grid: GridMap, i0, i1, j0, j1, k0, k1) -> np.ndarray:
    ii, jj, kk = np.meshgrid(np.arange(i0, i1), np.arange(j0, j1), np.arange(k0, k1), indexing="ij")
    idx = np.stack([ii.ravel(), jj.ravel(), kk.ravel()], axis=1)
    return grid.origin + (idx + 0.5) * grid.resolution


def _index_range(grid: GridMap, lo, hi):
    rel_lo = np.floor((np.asarray(lo) - grid.origin) / grid.resolution).astype(int)
    rel_hi = np.ceil((np.asarray(hi) - grid.origin) / grid.resolution).astype(int)
    rel_lo = np.clip(rel_lo, 0, np.array(grid.shape))
    rel_hi = np.clip(rel_hi, 0, np.array(grid.shape))
    return rel_lo, rel_hi


def _paint_oriented(states, grid: GridMap, obj, value: VoxelState) -> None:
    lo, hi = obj.bounds()
    (i0, j0, k0), (i1, j1, k1) = _index_range(grid, lo, hi)
    if i1 <= i0 or j1 <= j0 or k1 <= k0:
        return
    centres = _voxel_centres(grid, i0, i1, j0, j1, k0, k1)
    inside = points_inside_box(centres, obj.center, obj.dims, obj.quat)
    if not inside.any():
        return
    # A boolean-mask assignment writes through the view; reshape(-1) on a slice may copy.
    sub = states[i0:i1, j0:j1, k0:k1]
    sub[inside.reshape(sub.shape)] = int(value)


def _paint_box(states, grid: GridMap, lo, hi, value: VoxelState) -> None:
    (i0, j0, k0), (i1, j1, k1) = _index_range(grid, lo, hi)
    if i1 > i0 and j1 > j0 and k1 > k0:
        states[i0:i1, j0:j1, k0:k1] = int(value)
