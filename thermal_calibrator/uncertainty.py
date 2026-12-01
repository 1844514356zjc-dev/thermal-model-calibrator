"""Local Gaussian uncertainty for two interior, identifiable least-squares parameters.

The joint ellipse uses chi-square(df=2), rather than the marginal normal
quantile. Both are asymptotic linearizations, not exact finite-sample coverage.
"""
from dataclasses import dataclass, field
import numpy as np
from scipy.stats import chi2, norm


@dataclass
class ConfidenceEllipse:
    center: np.ndarray
    semi_axes: np.ndarray
    angle_deg: float
    confidence_level: float
    chi2_threshold: float
    points: np.ndarray


@dataclass
class Uncertainty:
    covariance: np.ndarray | None = None
    std: np.ndarray | None = None
    confidence_interval: np.ndarray | None = None
    correlation: float | None = None
    ellipse: ConfidenceEllipse | None = None
    condition_number: float = float('inf')
    residual_variance: float = float('nan')
    diagnostics: list[str] = field(default_factory=list)


def confidence_ellipse(center: np.ndarray, covariance: np.ndarray,
                       confidence_level: float = .95) -> ConfidenceEllipse:
    """Return contour (p-center)^T Cov^-1 (p-center) = chi2.ppf(level, 2).

    Coordinates and semi-axis lengths are in native parameter units. A singular
    covariance has no nondegenerate ellipse and is rejected explicitly.
    """
    center = np.asarray(center, dtype=float)
    covariance = np.asarray(covariance, dtype=float)
    if center.shape != (2,) or covariance.shape != (2, 2):
        raise ValueError('ellipse requires a length-2 center and 2x2 covariance')
    if not np.isfinite(center).all() or not np.isfinite(covariance).all():
        raise ValueError('ellipse inputs must be finite')
    if not 0 < confidence_level < 1:
        raise ValueError('confidence_level must be in (0,1)')
    if not np.allclose(covariance, covariance.T, rtol=1e-10, atol=0):
        raise ValueError('ellipse covariance must be symmetric')
    eigenvalues, eigenvectors = np.linalg.eigh(covariance)
    if np.any(eigenvalues <= 0):
        raise ValueError('ellipse covariance must be positive definite')
    order = np.argsort(eigenvalues)[::-1]
    eigenvalues, eigenvectors = eigenvalues[order], eigenvectors[:, order]
    threshold = float(chi2.ppf(confidence_level, df=2))
    axes = np.sqrt(threshold * eigenvalues)
    theta = np.linspace(0, 2*np.pi, 181)
    points = center + (eigenvectors @ (axes[:, None] * np.vstack((np.cos(theta), np.sin(theta))))).T
    angle = float(np.degrees(np.arctan2(eigenvectors[1, 0], eigenvectors[0, 0])))
    return ConfidenceEllipse(center.copy(), axes, angle, confidence_level, threshold, points)


def estimate_uncertainty(jacobian: np.ndarray, residual: np.ndarray,
                         parameters: np.ndarray, lower: np.ndarray,
                         upper: np.ndarray, confidence_level: float = .95,
                         loss: str = 'linear') -> Uncertainty:
    """SVD covariance sigma² (JᵀJ)^-1; suppress unsafe Gaussian inference.

    Assumes locally linear response, independent homoscedastic errors, a correct
    model, full rank, and an interior optimum. No pseudoinverse is reported as
    finite uncertainty for an unidentifiable direction. Robust loss needs a
    separate inference method (e.g. bootstrap), not this ordinary covariance.
    """
    j = np.asarray(jacobian, dtype=float)
    r = np.asarray(residual, dtype=float)
    p, lo, hi = (np.asarray(v, dtype=float) for v in (parameters, lower, upper))
    if j.ndim != 2 or j.shape[1] != 2 or r.shape != (j.shape[0],):
        raise ValueError('uncertainty requires an Nx2 Jacobian and N residuals')
    if any(v.shape != (2,) for v in (p, lo, hi)):
        raise ValueError('uncertainty requires two parameters and bounds')
    if not all(np.isfinite(v).all() for v in (j, r, p, lo, hi)):
        raise ValueError('uncertainty inputs must be finite')
    if np.any(lo >= hi) or np.any(p < lo) or np.any(p > hi):
        raise ValueError('uncertainty requires valid bounds and feasible parameters')
    if not 0 < confidence_level < 1:
        raise ValueError('confidence_level must be in (0,1)')
    result = Uncertainty()
    if len(r) <= 2:
        result.diagnostics.append('Insufficient residual degrees of freedom: uncertainty unavailable.')
        return result
    result.residual_variance = float(r @ r / (len(r)-2))
    if not np.isfinite(result.residual_variance):
        result.diagnostics.append('Residual variance overflow: uncertainty unavailable.')
        return result
    try:
        _, singular, vt = np.linalg.svd(j, full_matrices=False)
    except np.linalg.LinAlgError:
        result.diagnostics.append('Jacobian SVD failed: uncertainty unavailable.')
        return result
    result.condition_number = float(singular[0]/singular[-1]) if singular[-1] > 0 else float('inf')
    if np.any(np.minimum(p-lo, hi-p)/(hi-lo) < 1e-4):
        result.diagnostics.append('Parameter near bound: covariance, correlation and joint ellipse suppressed; use profile likelihood/bootstrap.')
    if result.condition_number > 1e8 or singular[-1] <= np.finfo(float).eps * max(j.shape) * singular[0]:
        result.diagnostics.append('Jacobian rank deficient/ill-conditioned: covariance, correlation and ellipse unavailable; parameters may be unidentifiable.')
    if loss != 'linear':
        result.diagnostics.append('Robust loss selected: ordinary homoscedastic least-squares covariance is not valid; uncertainty suppressed. Use bootstrap for robust inference.')
    if result.diagnostics:
        return result
    covariance = (vt.T * (result.residual_variance/singular**2)) @ vt
    if not np.isfinite(covariance).all():
        result.diagnostics.append('Non-finite covariance: uncertainty unavailable.')
        return result
    result.covariance = covariance
    result.std = np.sqrt(np.maximum(np.diag(covariance), 0))
    margin = norm.ppf((1+confidence_level)/2)*result.std
    result.confidence_interval = np.column_stack((p-margin, p+margin))
    if np.any(result.std == 0):
        result.diagnostics.append('Zero parameter variance: correlation undefined and nondegenerate joint ellipse unavailable.')
        return result
    result.correlation = float(np.clip(covariance[0, 1]/result.std[0]/result.std[1], -1., 1.))
    try:
        result.ellipse = confidence_ellipse(p, covariance, confidence_level)
    except (ValueError, np.linalg.LinAlgError) as exc:
        result.diagnostics.append(f'Joint ellipse unavailable: {exc}')
    if abs(result.correlation) >= .95:
        result.diagnostics.append('Strong parameter coupling: abs(rho_12) >= 0.95; individual estimates may be weakly distinguishable.')
    if np.any(result.confidence_interval[:, 0] < lo) or np.any(result.confidence_interval[:, 1] > hi):
        result.diagnostics.append('Approximate marginal confidence interval crosses bounds; shown untruncated, interpret cautiously.')
    # Coordinate extrema of the continuous ellipse, not a sampled contour test.
    joint_margin = np.sqrt(chi2.ppf(confidence_level, 2))*result.std
    if result.ellipse is not None and (np.any(p-joint_margin < lo) or np.any(p+joint_margin > hi)):
        result.diagnostics.append('Joint confidence ellipse crosses bounds; shown untruncated, Gaussian approximation may be unreliable.')
    return result
