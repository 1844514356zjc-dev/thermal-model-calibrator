# Thermal-model-calibrator V1

[简体中文](README.zh-CN.md) · [English](README.en.md) · [日本語](README.ja.md) · [Deutsch](README.de.md)

热工模型双参数边界辨识与独立工况验证 CLI。默认示例为单区 Wiebe 燃烧 + 简化传热，参数严格为 `wiebe_m`、`ht_scale`，采用 SciPy `least_squares(method="trf", bounds=...)`，支持可复现的多起点试探、参数耦合诊断与联合置信椭圆。验证工况只用最优参数做前向预测，不重新拟合。

## 运行示例与图表

以下图片来自项目真实生成的合成数据运行（seed=42），不是界面效果图。真值 `wiebe_m=2.2`、`ht_scale=1.25`，压力噪声标准差为 15 kPa；默认共试探 6 个起点。

| 指标 | 样例结果 |
|---|---:|
| `wiebe_m`（估计值 ± 1σ） | 2.20241 ± 0.00312 |
| `ht_scale`（估计值 ± 1σ） | 1.24450 ± 0.01636 |
| 参数相关系数 ρ₁₂ | −0.3196 |
| 标定 RMSE | 13.88 kPa |
| 独立验证 RMSE | 15.10 kPa |
| 验证峰值压力相对误差 | −0.332% |
| 验证峰值相位偏差 | 0° |

### 标定前后缸压对比

![标定前后缸压曲线](docs/images/01_calibration_fit.png)

### 独立工况验证（固定参数）

![独立工况缸压预测](docs/images/03_validation_pred.png)

### 残差诊断

![残差随曲轴转角、预测值及分布的诊断图](docs/images/02_residuals_analysis.png)

### 参数不确定性与联合置信椭圆

![双参数边界、标准差和95%联合置信椭圆](docs/images/04_param_uncertainty_ellipse.png)

图表可通过下文命令重新生成。合成恢复只证明实现一致性，不代表真实发动机验证通过。[图表来源与复现说明](docs/images/README.md)。

## 快速运行

Python 3.10+，在本项目目录安装依赖：

```bash
python3 -m pip install -e '.[test]'
```

自带 `examples/data/calibration.csv` 和 `validation.csv`；一条命令完成读入、拟合、独立验证与导出：

```bash
python3 -m thermal_calibrator run --config examples/config.yaml
```

重新生成种子 42 的样例，再运行（也可一条 `python3 examples/run_demo.py`）：

```bash
thermal-calibrator sample-data --config examples/config.yaml --seed 42
thermal-calibrator run --config examples/config.yaml
python3 -m pytest -q
```

`sample-data` 根据配置的列名、循环值和工况生成数据，覆盖配置指定的两份 CSV；真值为 `wiebe_m=2.2`、`ht_scale=1.25`，独立高斯噪声标准差 15000 Pa。真值与种子另存 `<root_dir>/sample_truth.json`。`run --seed` 控制额外起点的均匀随机采样；给定配置、数据、种子和数值环境可复现。种子写入 `fit_summary.json` 和 `run.log`；重放配置快照时应传入同一 `--seed`。

## 模块

| 文件 | 职责 |
|---|---|
| `config.py` | YAML/JSON 严格结构、参数、求解器和输出校验，相对路径解析 |
| `data.py` | CSV 导入、映射、循环筛选、数据有效性校验 |
| `model.py` | `ForwardModel.predict(parameters, data)` 协议、默认模型、`residuals` 接口 |
| `fit.py` | 两参数 TRF、多起点试探、最优收敛主解选择和试探摘要 |
| `uncertainty.py` | SVD 协方差、标准差/区间、相关系数、二维联合置信椭圆与回退 |
| `metrics.py` | RMSE、MAE、最大绝对误差、峰值偏差/相对误差和峰值相位偏差 |
| `report.py` | PNG、Markdown、离线单文件 HTML、JSON 和逐点预测 CSV |
| `cli.py` | 配置覆盖、独立运行目录、日志与执行流程 |
| `examples/`、`tests/` | YAML/JSON 配置、数据、完整示例与测试 |

替换模型时实现 `predict(parameters: np.ndarray, data: Dataset) -> np.ndarray`，返回与观测等长的有限值；调用 `fit_parameters`、`residuals` 和 `export_report`。默认模型、CLI 参数名称/模型注册和报告物理说明需要随新模型同步更新。V1 默认只支持曲轴转角与压力，时间或温度目标需先转换或替换模型。

## CLI

两个子命令均要求 `--config PATH`，支持 `.yaml`、`.yml`、`.json`。完整配置见 [examples/config.yaml](examples/config.yaml) 和 [examples/config.json](examples/config.json)。

```bash
thermal-calibrator run --config examples/config.yaml \
  --calib-csv examples/data/calibration.csv \
  --val-csv examples/data/validation.csv \
  --out-dir output --max-nfev 200 --loss linear --multi-start 5 \
  --report-format both --log-level INFO --seed 42
```

优先级：显式 CLI 参数 > 配置 > 默认值。CLI 未指定时保留配置中的值，默认 `max_nfev=200`（每个起点）、`multi_start=5`、`loss=linear`、`report_format=both`、`log_level=INFO`、`seed=42`。损失支持 `linear`、`soft_l1`、`huber`、`cauchy`、`arctan`。报告支持 `md`、`html`、`both`。日志支持 `DEBUG`、`INFO`、`WARNING`、`ERROR`。成功退出 0，数据/配置/拟合错误退出 2。

配置里的相对路径相对于配置文件目录；CLI 路径覆盖相对于当前工作目录。配置未知字段报错，参数必须恰好两个且顺序为 `wiebe_m`、`ht_scale`；默认模型要求 `0 < lower_bound < upper_bound` 和 `lower_bound <= initial <= upper_bound`。`solver.method` 只接受 `trf`；支持 `f_scale`、`x_scale`（`jac`、正标量或两个正数）、三个收敛容差、单起点评估次数、额外起点数量和置信水平。输出 DPI 范围 50–1200。

## 数据与工况

每个 CSV 对应一个工况；只需映射的 x、y 观测列，以及配置启用时的循环列。额外列忽略，不自动推断单位。

```yaml
columns:
  x: angle_deg
  y_obs: pressure_pa
  cycle_col: cycle_id   # 不筛选时与 cycle_value 一起设为 null
  cycle_value: 3
```

先按循环列精确筛选，再验证观测：至少 5 点，有限、等长，压力为正，曲轴转角严格递增且在 [-180,180] 度。循环列缺失、空值、非有限值、筛选后为空、非数值观测、重复或逆序转角均报错。未选中循环的观测不参与有效性检查。循环值应与 CSV 列类型匹配。

工况从 `model.operating_conditions.calibration/validation` 读取；必需键：

| 键 | 含义及单位 |
|---|---|
| `rpm` | 转速 r/min |
| `p_initial_pa` | CSV 第一转角处的初始压力 Pa |
| `t_initial_k` | CSV 第一转角处的初始温度 K |
| `wall_temp_k` | 壁温 K |
| `heat_j` | 总放热量 J |
| `soc_deg` | 燃烧起始角 度 |
| `duration_deg` | 燃烧持续角 度 |

除 `soc_deg` 外均须为有限正数。边界来自已知设定或独立测量，本工具只辨识两个指定参数。两组输入须是不同文件且至少一个工况参数不同；这些检查不能证明实验来源独立，需使用者确保验证集未参与标定。

## 输出

每次运行原子创建 `<root_dir>/<run_name>_<YYYYMMDD_HHMMSS>/`，不会覆盖历史结果。同秒冲突时递增目录时间戳，直到获得空闲名称。有效配置解析后创建运行目录；后续失败也会保留配置快照和错误日志。

```text
<run>/
├── report.md                     # 根据 report_format 输出
├── report.html                   # 内嵌图像，离线单文件
├── fit_summary.json
├── config_snapshot.yaml          # 合并覆盖、默认值、绝对路径；可再次作为输入
├── run.log
├── figures/
│   ├── 01_calibration_fit.png
│   ├── 02_residuals_analysis.png
│   ├── 03_validation_pred.png
│   └── 04_param_uncertainty_ellipse.png
└── data/                         # save_predictions_csv=true 时
    ├── calibration_predictions.csv
    └── validation_predictions.csv
```

`fit_summary.json` 包含参数定义、初值/边界/最优值、协方差、标准差、配置置信水平对应的 `confidence_interval`、`correlation`（ρ₁₂）、`ellipse`（中心、半轴、方向、χ² 阈值和轮廓点）、多起点 `attempts` 摘要、选中起点/代价、总评估次数、种子、Jacobian 条件数、残差方差、优化诊断、工况和全部指标。不可用数值为 `null`。残差为预测减实测，数值误差以 Pa、峰值位置偏差以度输出，图表用 bar。峰值位置为离散采样最大点（并列时取首点），无插值。`peak_pressure_relative_error = ΔPmax / abs(Pmax_obs)`，另输出百分数 `peak_pressure_relative_error_pct`；零实测峰值时相对误差为 `null`。报告不设工程验收阈值，不自动宣称模型通过工程验证。

## 物理假设与不确定性

封闭质量单区理想气体，γ=1.35、R=287 J/(kg K)，排量 0.5 L、压缩比 10、正弦活塞运动；固定换热面积 0.035 m²、基准 h=250 W/(m² K)。第一定律 `dU=dQ-p dV-h A (T-Twall) dt` 按曲轴转角积分，秒/度为 `1/(6*rpm)`。初始质量由配置初始压力/温度与首行转角体积计算，不用含噪首点初始化。Wiebe 常数 a=6.908，燃烧持续角外放热率为零，结束约 99.9% 放热。无进排气、变比热、辐射或详细连杆几何。合成数据恢复仅证明实现一致性，不能代替真实发动机模型验证。

线性损失下 `sigma² = sum(r²)/(N-2)`，`Cov = sigma² (JᵀJ)^-1`，采用 SVD 计算；`1σ=sqrt(diag(Cov))`，区间为最优值 ± 正态分位数 × 标准差（默认 95%）。适用前提是局部线性、独立同方差残差、正确模型、参数可辨识、最优点位于边界内部。不包含模型误差、边界工况不确定性或同时覆盖保证。

参数距边界小于区间的 1e-4、Jacobian 秩不足或条件数超过 1e8 时，抑制协方差/标准差/区间/相关系数/椭圆并给出诊断。使用稳健损失时，普通最小二乘协方差不再适用，同样抑制并建议 bootstrap。区间或联合椭圆跨边界时保留未截断区域并警告，避免制造虚假精度。单起点失败不会阻止其他起点试探；所有起点均不收敛（包括耗尽各自 max_nfev）才退出并记录错误，不输出成功报告。


## 多起点与耦合诊断

`solver.multi_start` / `--multi-start` 表示配置初值之外的候选数量，默认 5，因此默认共 6 次拟合。按接口约定，值为 0 或 1 时均不增加候选，只运行配置初值。大于 1 时用 `numpy.random.default_rng(seed)` 在两个参数的边界内独立均匀采样。每个起点使用同一 TRF、边界、损失、尺度、容差和 `max_nfev`。只在收敛且代价/解有限的结果中选取 SciPy `cost` 最小者；精确同代价时保留更早的起点。非收敛结果即使代价更低也不会选为主解。`cost` 在线性损失下为 `0.5*sum(r²)`，稳健损失下为 SciPy 对应目标，不可混用残差平方和选解。

多起点是局部优化的启发式补充，不保证全局最优。报告与 JSON 记录每个起点的初值、结果参数、收敛状态、代价、评估次数和退出消息；日志逐次记录。`nfev` 为 SciPy 的函数评估计数，不含有限差分 Jacobian 的额外调用；`total_nfev` 是所有已返回试探计数之和，前向异常中断的试探计为 0，不代表没有执行计算。报告保留配置初值用于“标定前”对比，同时单独给出选中试探的初值。

相关系数 `rho_12 = Cov[0,1]/(std[0]*std[1])`；`abs(rho_12)>=0.95` 提示强耦合。联合置信椭圆使用二维 χ² 分位数：

```text
(p - p_hat)^T Cov^-1 (p - p_hat) = chi2.ppf(confidence_level, df=2)
semi_axis_i = sqrt(chi2_threshold * eigenvalue_i(Cov))
```

默认 95% 的二维阈值约 5.991，区别于单参数区间的 1.96σ。椭圆方向由协方差特征向量确定，在参数原始单位下绘制；图上上排显示初值、完整边界与 1σ，下排放大显示联合区域与相关系数。χ² 椭圆是渐近局部高斯近似，不是使用估计方差时的精确有限样本覆盖，也不等价于两个边际区间的乘积。病态、贴边或稳健损失时输出 `null`，图上明确显示不可用。零残差方差时可保留零协方差和点区间，但相关系数和非退化椭圆不可用。
