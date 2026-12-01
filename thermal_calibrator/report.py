"""Portable Markdown, PNG diagnostics, JSON and self-contained HTML reports."""
from dataclasses import asdict
from pathlib import Path
from typing import Any
import base64
import html
import json
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .data import Dataset
from .fit import FitResult
from .metrics import metrics
from .model import ForwardModel, prediction

ASSUMPTIONS = (
    'Single-zone ideal gas; gamma=1.35; sinusoidal piston; fixed geometry '
    '(0.5 L, compression ratio 10), fixed area=0.035 m² and base h=250 W/(m² K); '
    'closed mass, no gas exchange. Initial pressure/temperature refer to the first CSV angle. '
    'Wiebe a=6.908, specified SOC and duration. Synthetic recovery demonstrates implementation '
    'consistency, not physical engine validity. Residual = prediction - measurement. '
    'Peak phase uses the first sampled maximum (no interpolation). '
    'Relative peak error = (predicted peak - measured peak) / abs(measured peak); '
    'undefined for a zero measured peak (null in JSON).'
)
UNCERTAINTY_ASSUMPTIONS = (
    'For linear loss: sigma² = sum(r²)/(N-2), Cov = sigma² (JᵀJ)^-1 computed by SVD. '
    '1 sigma = sqrt(diag(Cov)); marginal intervals use the normal quantile at the configured confidence level. '
    'The JOINT ellipse satisfies (p-p_hat)ᵀ Cov^-1 (p-p_hat) = chi2.ppf(confidence_level, df=2). '
    'These are asymptotic local Gaussian/linearized approximations, not exact finite-sample coverage. '
    'They assume independent homoscedastic errors, a correct model, sufficient identifiability, and an interior optimum; '
    'boundary-condition uncertainty and model discrepancy are excluded. '
    'A joint ellipse is not the product of two marginal confidence intervals. '
    'Parameter distance to bound below 1e-4 of its range or Jacobian condition number above 1e8/rank deficiency '
    'suppresses covariance, correlation and ellipse. Robust losses suppress ordinary least-squares inference; '
    'use bootstrap/profile likelihood for these cases. Zero variances make correlation/ellipse undefined. '
    'Intervals/ellipses crossing bounds are shown untruncated with warnings. '
    'Strong coupling is flagged at abs(rho_12) >= 0.95.'
)
FIGURES = {
    'calibration': '01_calibration_fit.png',
    'residuals': '02_residuals_analysis.png',
    'validation': '03_validation_pred.png',
    'parameters': '04_param_uncertainty_ellipse.png',
}


def clean_json(value: Any) -> Any:
    if isinstance(value, np.ndarray): return clean_json(value.tolist())
    if isinstance(value, dict): return {k: clean_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [clean_json(v) for v in value]
    if isinstance(value, float) and not np.isfinite(value): return None
    return value


def _fmt(value: Any) -> str:
    return 'unavailable' if value is None else f'{value:.6g}'


def _html_body(markdown: str) -> str:
    """Render the small fixed Markdown subset emitted here, escaping all content."""
    result: list[str] = []
    in_table = in_code = in_list = False
    for line in markdown.splitlines():
        if not line.startswith('|') and in_table:
            result.append('</tbody></table>'); in_table = False
        if not line.startswith('- ') and in_list:
            result.append('</ul>'); in_list = False
        if line.startswith('```'):
            result.append('</code></pre>' if in_code else '<pre><code>')
            in_code = not in_code
        elif in_code:
            result.append(html.escape(line)+'\n')
        elif line.startswith('|'):
            if line.startswith('|---'): continue
            tag = 'td' if in_table else 'th'
            if not in_table:
                result.append('<table><tbody>'); in_table = True
            result.append('<tr>'+''.join(f'<{tag}>{html.escape(v.strip())}</{tag}>' for v in line.strip('|').split('|'))+'</tr>')
        elif line.startswith('# '): result.append('<h1>'+html.escape(line[2:])+'</h1>')
        elif line.startswith('## '): result.append('<h2>'+html.escape(line[3:])+'</h2>')
        elif line.startswith('- '):
            if not in_list: result.append('<ul>'); in_list = True
            result.append('<li>'+html.escape(line[2:])+'</li>')
        elif line: result.append('<p>'+html.escape(line)+'</p>')
    if in_table: result.append('</tbody></table>')
    if in_list: result.append('</ul>')
    return ''.join(result)


def export_report(directory: str | Path, model: ForwardModel, fit: FitResult,
                  calibration: Dataset, validation: Dataset, *, config: dict | None = None) -> dict:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    settings = (config or {}).get('output', {})
    dpi, report_format = settings.get('dpi', 150), settings.get('report_format', 'both')
    (out/'figures').mkdir(exist_ok=True)
    before = prediction(model, fit.initial, calibration)
    after = prediction(model, fit.parameters, calibration)
    # Independent validation: exactly a forward prediction, with no refitting.
    validated = prediction(model, fit.parameters, validation)
    scores = {
        'calibration_initial': metrics(calibration.angle, calibration.pressure, before),
        'calibration': metrics(calibration.angle, calibration.pressure, after),
        'validation': metrics(validation.angle, validation.pressure, validated),
    }

    def save(fig: plt.Figure, key: str) -> None:
        fig.tight_layout()
        fig.savefig(out/'figures'/FIGURES[key], dpi=dpi)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(calibration.angle, calibration.pressure/1e5, label='Measured')
    ax.plot(calibration.angle, before/1e5, label='Configured initial')
    ax.plot(calibration.angle, after/1e5, label='Selected fit')
    ax.set(xlabel='Crank angle [deg]', ylabel='Pressure [bar]', title='Calibration')
    ax.legend(); save(fig, 'calibration')
    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    residual = (after-calibration.pressure)/1e5
    for ax, x, label in zip(axes, (calibration.angle, after/1e5), ('Crank angle [deg]', 'Predicted pressure [bar]')):
        ax.scatter(x, residual, s=7)
        ax.axhline(0, color='black', linewidth=.7)
        ax.set(xlabel=label, ylabel='Residual [bar]')
    axes[2].hist(residual, bins=25, color='steelblue')
    axes[2].set(xlabel='Residual [bar]', ylabel='Count', title='Residual distribution')
    save(fig, 'residuals')
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(validation.angle, validation.pressure/1e5, label='Measured')
    ax.plot(validation.angle, validated/1e5, label='Fixed-parameter prediction')
    ax.set(xlabel='Crank angle [deg]', ylabel='Pressure [bar]', title='Independent condition validation')
    ax.legend(); save(fig, 'validation')

    fig = plt.figure(figsize=(10, 8))
    grid = fig.add_gridspec(2, 2, height_ratios=[1, 1.3])
    for i, name in enumerate(('wiebe_m', 'ht_scale')):
        ax = fig.add_subplot(grid[0, i])
        ax.axhspan(fit.lower[i], fit.upper[i], color='lightgray', alpha=.4, label='Bounds')
        ax.scatter([0], [fit.initial[i]], marker='x', label='Configured initial')
        ax.errorbar([1], [fit.parameters[i]], yerr=None if fit.std is None else [fit.std[i]], fmt='o', label='Fit ±1 sigma')
        ax.set(xticks=[0, 1], xticklabels=['Initial', 'Selected fit'], title=name)
        label = f'{fit.parameters[i]:.5f}' + (' (sigma unavailable)' if fit.std is None else f' ± {fit.std[i]:.5f} (1 sigma)')
        ax.text(.04, .95, label, transform=ax.transAxes, va='top', fontsize=9)
        ax.legend(loc='lower right', fontsize=7)
    ax = fig.add_subplot(grid[1, :])
    ax.scatter(*fit.parameters, color='darkred', marker='+', s=80, label='Selected fit', zorder=3)
    if fit.ellipse is not None:
        points = fit.ellipse.points
        ax.plot(points[:, 0], points[:, 1], label=f'{fit.confidence_level:.1%} joint ellipse')
        ax.fill(points[:, 0], points[:, 1], alpha=.15)
        # Zoom to uncertainty; show any nearby bound without squeezing the ellipse.
        for i, fn in enumerate((ax.axvline, ax.axhline)):
            for bound in (fit.lower[i], fit.upper[i]):
                if points[:, i].min() <= bound <= points[:, i].max():
                    fn(bound, color='gray', linestyle='--', label='Parameter bound')
        ax.set_title(f'Local joint confidence region (zoom) | rho_12 = {fit.correlation:.4f}')
    else:
        ax.set_xlim(fit.lower[0], fit.upper[0]); ax.set_ylim(fit.lower[1], fit.upper[1])
        ax.text(.5, .82, 'Joint ellipse unavailable; see diagnostics', transform=ax.transAxes, ha='center')
        ax.set_title('Joint confidence region | rho_12 unavailable')
    ax.set(xlabel='wiebe_m [1]', ylabel='ht_scale [1]')
    ax.ticklabel_format(useOffset=False)
    ax.legend(loc='best', fontsize=8)
    save(fig, 'parameters')

    if settings.get('save_predictions_csv', True):
        (out/'data').mkdir(exist_ok=True)
        for data, pred, name in [(calibration, after, 'calibration'), (validation, validated, 'validation')]:
            np.savetxt(out/'data'/f'{name}_predictions.csv', np.column_stack((data.angle, data.pressure, pred, pred-data.pressure)), delimiter=',', header='angle_deg,measured_pa,predicted_pa,residual_pa', comments='')
    payload = clean_json({
        'fit': asdict(fit), 'metrics': scores,
        'conditions': {'calibration': dict(calibration.boundary), 'validation': dict(validation.boundary)},
        'assumptions': ASSUMPTIONS, 'uncertainty_assumptions': UNCERTAINTY_ASSUMPTIONS,
        'parameter_definitions': (config or {}).get('parameters', []),
        'solver': (config or {}).get('solver', {}),
        'confidence_level': fit.confidence_level, 'validation_refitted': False,
    })
    raw = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False)
    (out/'fit_summary.json').write_text(raw, encoding='utf-8')
    lines = ['# Thermal-model-calibrator V1', '', 'Validation uses fixed calibration parameters; no refit.', '',
             '| Parameter | Initial | Lower | Upper | Fit | 1 sigma | Marginal confidence interval |',
             '|---|---:|---:|---:|---:|---:|---|']
    for i, name in enumerate(('wiebe_m', 'ht_scale')):
        std = _fmt(None if fit.std is None else fit.std[i])
        ci = 'unavailable' if fit.confidence_interval is None else f'[{fit.confidence_interval[i, 0]:.6g}, {fit.confidence_interval[i, 1]:.6g}]'
        lines.append(f'| {name} | {fit.initial[i]} | {fit.lower[i]} | {fit.upper[i]} | {fit.parameters[i]:.6g} | {std} | {ci} |')
    lines += ['', f'Confidence level: {fit.confidence_level:.1%}. Solver loss: {fit.loss}. rho_12: {_fmt(fit.correlation)}.', '',
              '## Multistart summary', '',
              f'Configured extra starts: {fit.multi_start} (0 or 1 disables extras); actual attempts: {len(fit.attempts)}; converged: {sum(a.success for a in fit.attempts)}; seed: {fit.seed}.', '',
              f'Selected start: {fit.selected_start_index}; selected initial: {fit.selected_initial.tolist()}; selected cost: {fit.cost:.9g}; total nfev: {fit.total_nfev}.', '',
              'Cost is the SciPy loss-dependent objective (0.5 * sum(r²) for linear loss). Only converged finite results compete; lowest cost wins, earliest start breaks exact ties. Uniform bounded multistart is a heuristic, not proof of a global optimum. max_nfev applies to each attempt; nfev excludes finite-difference Jacobian calls.', '',
              '| Start | Initial | Converged | Cost | nfev | Parameters | Status/message |', '|---|---|---|---:|---:|---|---|']
    for attempt in fit.attempts:
        message = attempt.message.replace('|', '/').replace('\n', ' ')
        lines.append(f'| {attempt.index} | {attempt.initial.tolist()} | {attempt.success} | {_fmt(attempt.cost)} | {attempt.nfev} | {None if attempt.parameters is None else attempt.parameters.tolist()} | {attempt.status}: {message} |')
    lines += ['', '## Metrics (Pa, crank degrees, dimensionless relative error / percent)', '',
              '| Metric | Initial calibration | Fitted calibration | Validation |', '|---|---:|---:|---:|']
    for key in scores['calibration']:
        lines.append('| '+key+' | '+' | '.join(_fmt(scores[k][key]) for k in scores)+' |')
    lines += ['', '## Diagnostics and conclusions', '',
              f'Jacobian condition number: {fit.condition_number:.6g}; residual variance: {fit.residual_variance:.6g} Pa²; selected-start evaluations: {fit.nfev}; optimality: {fit.optimality:.6g}.', '',
              *['- '+n for n in fit.diagnostics], '',
              f"Calibration RMSE changed from {scores['calibration_initial']['rmse_pa']:.6g} to {scores['calibration']['rmse_pa']:.6g} Pa; independent validation RMSE is {scores['validation']['rmse_pa']:.6g} Pa. No acceptance tolerance was supplied; these results do not establish engineering acceptance.", '',
              '## Physical assumptions', '', ASSUMPTIONS, '',
              '## Uncertainty and joint ellipse assumptions', '', UNCERTAINTY_ASSUMPTIONS, '',
              '## Operating conditions', '', '```json', json.dumps(payload['conditions'], indent=2), '```', '', '## Figures', '']
    lines += [f'![{key}](figures/{name})' for key, name in FIGURES.items()]
    markdown = '\n'.join(lines)
    if report_format in ('md', 'both'):
        (out/'report.md').write_text(markdown, encoding='utf-8')
    if report_format in ('html', 'both'):
        embedded = ''.join(f'<figure><img alt="{key}" src="data:image/png;base64,{base64.b64encode((out/"figures"/name).read_bytes()).decode()}"><figcaption>{key}</figcaption></figure>' for key, name in FIGURES.items())
        page = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Thermal calibration V1</title>'
                '<style>body{max-width:1100px;margin:40px auto;padding:0 20px;font-family:system-ui;color:#25313c;line-height:1.5}pre{white-space:pre-wrap}img{max-width:100%}figure{margin:24px 0}table{border-collapse:collapse;width:100%;font-size:13px;display:block;overflow:auto}td,th{border:1px solid #cbd2d9;padding:8px;text-align:left}th{background:#edf1f4}h2{margin-top:32px}figcaption{color:#53606a}</style>'
                +_html_body(markdown.split('## Figures')[0])+'<h2>Figures</h2>'+embedded
                +'<details><summary>Machine-readable result</summary><pre>'+html.escape(raw)+'</pre></details></html>')
        (out/'report.html').write_text(page, encoding='utf-8')
    return payload
