"""Bounded two-parameter TRF fitting and reproducible multistart selection."""
from dataclasses import dataclass
import logging
import numpy as np
from scipy.optimize import least_squares
from .data import Dataset
from .model import ForwardModel, residuals
from .uncertainty import ConfidenceEllipse, estimate_uncertainty


@dataclass
class StartAttempt:
    index: int
    initial: np.ndarray
    success: bool
    cost: float | None
    parameters: np.ndarray | None
    nfev: int
    status: int
    message: str


@dataclass
class FitResult:
    initial: np.ndarray
    lower: np.ndarray
    upper: np.ndarray
    parameters: np.ndarray
    covariance: np.ndarray | None
    std: np.ndarray | None
    confidence_interval: np.ndarray | None
    diagnostics: list[str]
    condition_number: float
    residual_variance: float
    nfev: int
    optimality: float
    confidence_level: float
    loss: str
    correlation: float | None
    ellipse: ConfidenceEllipse | None
    cost: float
    selected_start_index: int
    selected_initial: np.ndarray
    multi_start: int
    seed: int
    attempts: list[StartAttempt]
    total_nfev: int


def fit_parameters(model: ForwardModel, data: Dataset, initial=(1., .7),
                   lower=(.2, .1), upper=(5., 3.), *,
                   solver: dict | None = None, seed: int = 42) -> FitResult:
    """Fit configured point plus K uniformly sampled points; K<=1 disables extras.

    Select smallest SciPy cost among successful finite results, with earliest
    attempt winning exact ties. This is a heuristic, not a global optimum proof.
    max_nfev is per attempt; SciPy nfev excludes finite-difference Jacobian calls.
    """
    x, lo, hi = (np.asarray(v, dtype=float) for v in (initial, lower, upper))
    if any(v.shape != (2,) for v in (x, lo, hi)) or not all(np.isfinite(v).all() for v in (x, lo, hi)):
        raise ValueError('initial/lower/upper must contain exactly two finite parameters')
    if np.any(lo >= hi) or np.any(x < lo) or np.any(x > hi):
        raise ValueError('require lower < upper and lower <= initial <= upper')
    options = dict(method='trf', loss='linear', f_scale=1., x_scale='jac',
                   ftol=1e-8, xtol=1e-8, gtol=1e-8, max_nfev=200)
    supplied = dict(solver or {})
    confidence = supplied.pop('confidence_level', .95)
    count = supplied.pop('multi_start', 5)
    if type(count) is not int or count < 0:
        raise ValueError('multi_start must be a nonnegative integer')
    if type(seed) is not int or seed < 0:
        raise ValueError('seed must be a nonnegative integer')
    options.update(supplied)
    if options['method'] != 'trf': raise ValueError('method must be trf')
    if not 0 < confidence < 1: raise ValueError('confidence_level must be in (0,1)')
    rng = np.random.default_rng(seed)
    starts = [x.copy(), *list(rng.uniform(lo, hi, size=(count if count > 1 else 0, 2)))]
    attempts: list[StartAttempt] = []
    candidates = []
    logger = logging.getLogger('thermal_calibrator.run')
    for index, start in enumerate(starts):
        try:
            result = least_squares(lambda p: residuals(model, p, data), start,
                                   bounds=(lo, hi), **options)
            finite = np.isfinite(result.cost) and np.isfinite(result.x).all()
            success = bool(result.success and finite)
            attempt = StartAttempt(index, start.copy(), success,
                                   float(result.cost) if np.isfinite(result.cost) else None,
                                   result.x.copy() if np.isfinite(result.x).all() else None,
                                   int(result.nfev), int(result.status), str(result.message))
            if success: candidates.append((float(result.cost), index, result))
        except (ValueError, RuntimeError, FloatingPointError) as exc:
            attempt = StartAttempt(index, start.copy(), False, None, None, 0, -99, str(exc))
        attempts.append(attempt)
        logger.info('Start %d/%d initial=%s success=%s cost=%s nfev=%d: %s',
                    index, len(starts)-1, start.tolist(), attempt.success,
                    attempt.cost, attempt.nfev, attempt.message)
    if not candidates:
        detail = '; '.join(f'start {a.index}: {a.message}' for a in attempts)
        raise RuntimeError(f'fit did not converge at any of {len(starts)} starts: {detail}')
    _, chosen, result = min(candidates, key=lambda item: (item[0], item[1]))
    uncertainty = estimate_uncertainty(result.jac, result.fun, result.x, lo, hi,
                                       confidence, options['loss'])
    notes = uncertainty.diagnostics.copy()
    failures = sum(not a.success for a in attempts)
    if failures:
        notes.append(f'{failures}/{len(attempts)} multistart attempts failed; selected converged start {chosen}.')
    logger.info('Selected start %d of %d attempts, cost=%.9g', chosen, len(attempts), result.cost)
    return FitResult(
        initial=x.copy(), lower=lo.copy(), upper=hi.copy(), parameters=result.x.copy(),
        covariance=uncertainty.covariance, std=uncertainty.std,
        confidence_interval=uncertainty.confidence_interval, diagnostics=notes,
        condition_number=uncertainty.condition_number, residual_variance=uncertainty.residual_variance,
        nfev=int(result.nfev), optimality=float(result.optimality),
        confidence_level=confidence, loss=options['loss'], correlation=uncertainty.correlation,
        ellipse=uncertainty.ellipse, cost=float(result.cost), selected_start_index=chosen,
        selected_initial=starts[chosen].copy(), multi_start=count, seed=seed,
        attempts=attempts, total_nfev=sum(a.nfev for a in attempts))
