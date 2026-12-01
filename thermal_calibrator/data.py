"""Strict schema for one closed-cylinder operating condition (SI except degrees)."""
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
import numpy as np
import pandas as pd

BOUNDARIES = ("rpm", "p_initial_pa", "t_initial_k", "wall_temp_k", "heat_j", "soc_deg", "duration_deg")
REQUIRED = ("angle_deg", "pressure_pa", *BOUNDARIES)

@dataclass(frozen=True)
class Dataset:
    angle: np.ndarray
    pressure: np.ndarray
    boundary: Mapping[str, float]
    name: str = "condition"

    def __post_init__(self) -> None:
        x, y = np.asarray(self.angle, dtype=float), np.asarray(self.pressure, dtype=float)
        if x.ndim != 1 or y.ndim != 1 or len(x) != len(y) or len(x) < 5:
            raise ValueError("angle/pressure must be equal-length 1D arrays with at least 5 rows")
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("angle/pressure contains missing or non-finite values")
        if np.any(np.diff(x) <= 0) or x[0] < -180 or x[-1] > 180:
            raise ValueError("angle_deg must strictly increase within [-180, 180]")
        if np.any(y <= 0):
            raise ValueError("pressure_pa must be positive (unit: Pa)")
        for key in BOUNDARIES:
            if key not in self.boundary or not np.isfinite(self.boundary[key]):
                raise ValueError(f"missing/non-finite boundary: {key}")
            if key != "soc_deg" and self.boundary[key] <= 0:
                raise ValueError(f"boundary {key} must be positive")
        object.__setattr__(self, "angle", x.copy())
        object.__setattr__(self, "pressure", y.copy())
        object.__setattr__(self, "boundary", dict(self.boundary))

def load_csv(path: str | Path, mapping: Mapping[str, str] | None = None) -> Dataset:
    """mapping maps canonical names to source CSV headers; units are never inferred."""
    frame = pd.read_csv(path)
    mapping = dict(mapping or {})
    if set(mapping) - set(REQUIRED):
        raise ValueError(f"unknown mapping keys: {set(mapping) - set(REQUIRED)}")
    sources = [mapping.get(k, k) for k in REQUIRED]
    if len(set(sources)) != len(sources):
        raise ValueError("column mapping must be one-to-one")
    missing = [k for k, source in zip(REQUIRED, sources) if source not in frame]
    if missing:
        raise ValueError(f"CSV missing required columns: {missing}")
    values = frame[sources].apply(pd.to_numeric, errors="raise")
    values.columns = REQUIRED
    if not np.isfinite(values.to_numpy()).all():
        raise ValueError("CSV contains missing/non-finite values")
    boundary = {}
    for key in BOUNDARIES:
        if values.empty or not np.allclose(values[key], values[key].iloc[0], rtol=1e-10, atol=1e-10):
            raise ValueError(f"boundary {key} must be constant within one condition")
        boundary[key] = float(values[key].iloc[0])
    return Dataset(values.angle_deg.to_numpy(), values.pressure_pa.to_numpy(), boundary, Path(path).stem)

def load_condition(path: str | Path, columns: Mapping, boundary: Mapping[str, float]) -> Dataset:
    """Read mapped observations and filter a single cycle before monotonicity checks."""
    frame = pd.read_csv(path)
    required = [columns['x'], columns['y_obs']]
    cycle = columns.get('cycle_col')
    if cycle is not None: required.append(cycle)
    missing = set(required)-set(frame.columns)
    if missing: raise ValueError(f'CSV missing required columns: {sorted(missing)}')
    if cycle is not None:
        if frame[cycle].isna().any(): raise ValueError('cycle column contains missing values')
        if pd.api.types.is_numeric_dtype(frame[cycle]) and not np.isfinite(frame[cycle]).all(): raise ValueError('cycle column contains non-finite values')
        frame=frame.loc[frame[cycle] == columns['cycle_value']]
        if frame.empty: raise ValueError(f'no rows match cycle_value={columns["cycle_value"]!r}')
    observations=frame[[columns['x'],columns['y_obs']]].apply(pd.to_numeric,errors='raise')
    return Dataset(observations.iloc[:,0].to_numpy(),observations.iloc[:,1].to_numpy(),boundary,Path(path).stem)
