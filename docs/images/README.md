# Example figure provenance / 示例图来源

These PNGs are actual matplotlib exports from the bundled synthetic Wiebe + heat-transfer model. They are committed documentation assets, copied from a successful run; local `output/` folders remain ignored.

这些 PNG 是内置合成样例实际运行导出的图表，作为文档资源随仓库提交。不是产品界面截图，也不是实测发动机数据。统计假设和局限见各语言 README。

## Reproduce / 复现

Run from the repository root after installing dependencies:

```bash
python3 -m thermal_calibrator sample-data --config examples/config.yaml --seed 42
python3 -m thermal_calibrator run --config examples/config.yaml --multi-start 5 --seed 42
```

Look for the four matching PNG filenames under the new `output/wiebe_demo_<timestamp>/figures/` directory. Seed 42, true parameters `[2.2, 1.25]`, Gaussian noise standard deviation 15000 Pa, one configured plus five sampled starting points, linear loss, 95% confidence level, 150 DPI. Minor numeric differences across library versions/platforms are possible.

Machine-readable reference conditions and metrics: [example-results.json](../example-results.json).

| File | Content |
|---|---|
| `01_calibration_fit.png` | Measured, initial and fitted cylinder pressure |
| `02_residuals_analysis.png` | Residuals vs angle / prediction and histogram |
| `03_validation_pred.png` | Independent condition, fixed fitted parameters |
| `04_param_uncertainty_ellipse.png` | Bounds, 1σ uncertainties, correlation and joint 95% ellipse |

The sample result verifies synthetic recovery only; it is not evidence of engineering acceptance or physical engine validity.
