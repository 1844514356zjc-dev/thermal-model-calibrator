from pathlib import Path
import json
import numpy as np
import pandas as pd
from .data import Dataset
from .model import WiebeModel

TRUE_PARAMETERS = (2.2, 1.25)

def generate_samples(directory: str | Path, seed: int = 42, noise_pa: float = 15000.) -> tuple[Path, Path]:
    if not np.isfinite(noise_pa) or noise_pa < 0:
        raise ValueError("noise_pa must be finite and nonnegative")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    paths = []
    for name, rpm, heat, wall, soc in [("calibration", 1800., 900., 430., -12.), ("validation", 2600., 1200., 460., -8.)]:
        angle = np.linspace(-140, 140, 281)
        boundary = dict(rpm=rpm, p_initial_pa=140000., t_initial_k=340., wall_temp_k=wall, heat_j=heat, soc_deg=soc, duration_deg=55.)
        data = Dataset(angle, np.ones(len(angle)), boundary, name)
        pressure = WiebeModel().predict(np.array(TRUE_PARAMETERS), data) + rng.normal(0, noise_pa, len(angle))
        frame = pd.DataFrame(dict(angle_deg=angle, pressure_pa=pressure, **boundary))
        path = directory / f"{name}.csv"
        frame.to_csv(path, index=False)
        paths.append(path)
    (directory/"truth.json").write_text(json.dumps(dict(parameters=TRUE_PARAMETERS, seed=seed, noise_std_pa=noise_pa), indent=2))
    return tuple(paths)
