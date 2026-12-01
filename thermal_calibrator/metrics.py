import numpy as np

def metrics(angle: np.ndarray, measured: np.ndarray, predicted: np.ndarray) -> dict[str, float | None]:
    x, y, p = (np.asarray(v, dtype=float) for v in (angle, measured, predicted))
    if x.ndim != 1 or x.size == 0 or x.shape != y.shape or x.shape != p.shape or not all(np.isfinite(v).all() for v in (x,y,p)):
        raise ValueError("metrics require equal-length nonempty finite 1D arrays")
    r = p-y
    peak_measured = float(np.max(y))
    peak_bias = float(np.max(p)-peak_measured)
    # Signed relative peak error; zero measured peak has no defined denominator.
    relative = peak_bias/abs(peak_measured) if peak_measured != 0 else None
    return {"rmse_pa": float(np.sqrt(np.mean(r*r))), "mae_pa": float(np.mean(np.abs(r))), "max_abs_error_pa": float(np.max(np.abs(r))), "measured_peak_pa": float(np.max(y)), "predicted_peak_pa": float(np.max(p)), "peak_pressure_bias_pa": float(np.max(p)-np.max(y)), "peak_pressure_relative_error": relative, "peak_pressure_relative_error_pct": None if relative is None else 100*relative, "measured_peak_angle_deg": float(x[np.argmax(y)]), "predicted_peak_angle_deg": float(x[np.argmax(p)]), "peak_angle_bias_deg": float(x[np.argmax(p)]-x[np.argmax(y)])}
