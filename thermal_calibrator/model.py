"""Replace ForwardModel to calibrate another model; output must match measured Pa."""
from typing import Protocol
import numpy as np
from scipy.integrate import solve_ivp
from .data import Dataset

class ForwardModel(Protocol):
    def predict(self, parameters: np.ndarray, data: Dataset) -> np.ndarray: ...

class WiebeModel:
    """Single zone ideal gas, fixed gamma, sinusoidal piston, no mass exchange.

    dU = dQ_comb - p dV - h A (T-Twall) dt. Geometry and base h are fixed.
    This demonstrator is not a validated engine design model.
    """
    def predict(self, parameters: np.ndarray, data: Dataset) -> np.ndarray:
        m, h_scale = np.asarray(parameters, dtype=float)
        if not np.isfinite([m, h_scale]).all() or m <= 0 or h_scale <= 0:
            raise ValueError("m and h_scale must be finite and positive")
        b = data.boundary
        gamma, gas_r, swept, compression, area, base_h = 1.35, 287., 5e-4, 10., .035, 250.
        clearance = swept / (compression - 1)
        def volume(a: float | np.ndarray) -> np.ndarray:
            return clearance + swept * (1 - np.cos(np.deg2rad(a))) / 2
        mass = b["p_initial_pa"] * volume(data.angle[0]) / (gas_r * b["t_initial_k"])
        cv = gas_r / (gamma - 1)
        def rhs(a: float, state: np.ndarray) -> list[float]:
            temp = state[0]
            v = volume(a)
            dv = swept / 2 * np.sin(np.deg2rad(a)) * np.pi / 180
            z = (a - b["soc_deg"]) / b["duration_deg"]
            dq = (b["heat_j"] * 6.908 * (m + 1) * z**m * np.exp(-6.908*z**(m+1)) / b["duration_deg"]) if 0 < z < 1 else 0.
            loss = base_h*h_scale*area*(temp-b["wall_temp_k"])/(6*b["rpm"])
            return [(dq - mass*gas_r*temp/v*dv - loss)/(mass*cv)]
        solution = solve_ivp(rhs, (data.angle[0], data.angle[-1]), [b["t_initial_k"]], t_eval=data.angle, rtol=2e-7, atol=1e-7, max_step=1.)
        if not solution.success:
            raise ValueError(f"forward integration failed: {solution.message}")
        pressure = mass*gas_r*solution.y[0]/volume(data.angle)
        if not np.isfinite(pressure).all() or np.any(pressure <= 0):
            raise ValueError("forward model produced invalid pressure")
        return pressure

def prediction(model: ForwardModel, parameters: np.ndarray, data: Dataset) -> np.ndarray:
    result = np.asarray(model.predict(parameters, data), dtype=float)
    if result.shape != data.pressure.shape or not np.isfinite(result).all():
        raise ValueError("forward output must be finite and match observation length")
    return result


def residuals(model: ForwardModel, parameters: np.ndarray, data: Dataset) -> np.ndarray:
    """Unweighted physical residual in Pa, prediction minus observation."""
    return prediction(model, parameters, data) - data.pressure
