# Thermal-model-calibrator V1

[简体中文](README.zh-CN.md) · [English](README.en.md) · [日本語](README.ja.md) · [Deutsch](README.de.md)

熱工学・内燃機関のモデル開発者向け CLI です。**2つのパラメータ**を上下限付きで同定し、その値を固定したまま独立した運転条件で検証します。標準モデルは単一領域の Wiebe 燃焼と簡易熱伝達で、`wiebe_m` と `ht_scale` を推定します。

## 実行結果の例

付属の合成データを実際に実行して生成した図です。乱数シードは 42、真値は `[2.2, 1.25]`、圧力ノイズの標準偏差は 15 kPa。設定初期値と5つの候補点で計6回の同定を行っています。

| 項目 | 結果 |
|---|---:|
| `wiebe_m`（推定値 ± 1σ） | 2.20241 ± 0.00312 |
| `ht_scale`（推定値 ± 1σ） | 1.24450 ± 0.01636 |
| パラメータ相関係数 ρ₁₂ | −0.3196 |
| 同定データの RMSE | 13.88 kPa |
| 独立検証データの RMSE | 15.10 kPa |
| 検証時の最大圧力の相対誤差 | −0.332% |
| 検証時の最大圧力位相の偏差 | 0° |

### 同定前後の筒内圧力

![測定圧力、初期予測、同定後の予測](docs/images/01_calibration_fit.png)

### 独立条件での検証

![パラメータを固定した独立条件の圧力予測](docs/images/03_validation_pred.png)

### 残差の診断

![クランク角・予測値に対する残差とヒストグラム](docs/images/02_residuals_analysis.png)

### パラメータの不確かさ

![上下限、標準偏差、95%同時信頼楕円](docs/images/04_param_uncertainty_ellipse.png)

合成データでの真値回復は実装の整合性を示すものであり、実エンジンの妥当性を保証しません。[図の生成条件](docs/images/README.md)。

## インストールと実行

Python 3.10 以上。リポジトリのルートで実行してください。

```bash
python3 -m pip install -e '.[test]'
python3 -m thermal_calibrator run --config examples/config.yaml
```

合成データの再生成、同定・検証、テスト：

```bash
thermal-calibrator sample-data --config examples/config.yaml --seed 42
thermal-calibrator run --config examples/config.yaml --multi-start 5 --seed 42
python3 -m pytest -q
```

`python3 examples/run_demo.py` でも生成からレポートまで実行できます。`sample-data` は設定された2つの CSV を上書きします。`run --seed` は追加初期点のサンプリングを制御し、値は JSON とログに保存されます。

## 設定と CSV

[YAML 設定](examples/config.yaml) と [JSON 設定](examples/config.json) は同じ構造です。両サブコマンドで `--config` は必須です。設定の相対パスは設定ファイルのディレクトリを基準に、CLI の上書きパスは作業ディレクトリを基準に解決します。未知の設定キーはエラーになります。

設定には `version: 1`、`run_name`、`data.calibration/validation`、`model`、2項目の `parameters`、`solver`、`output` を指定します。パラメータの順序は `wiebe_m`、`ht_scale`。標準モデルでは `0 < lower_bound < upper_bound` および `lower_bound <= initial <= upper_bound` が必要です。

```yaml
columns:
  x: angle_deg
  y_obs: pressure_pa
  cycle_col: null
  cycle_value: null
```

サイクルを選択する場合は `cycle_col` と `cycle_value` を両方指定します。選択後の観測値は5点以上、有限、同じ長さ、圧力は正（Pa）、クランク角は [-180,180] 度内で厳密な昇順である必要があります。必須列の欠落、欠損、非有限値、空の選択、重複角度などを検出します。単位は推測しません。

`model.operating_conditions.calibration/validation` に `rpm`（r/min）、`p_initial_pa`（Pa）、`t_initial_k`（K）、`wall_temp_k`（K）、`heat_j`（J）、`soc_deg`（度）、`duration_deg`（度）を指定します。初期圧力・温度は CSV の最初の角度に対応します。`soc_deg` 以外は正の有限値です。2組は異なるファイル・運転条件を使い、実験上の独立性は利用者が確認してください。

## CLI と多初期値探索

```bash
thermal-calibrator run --config examples/config.yaml \
  --calib-csv examples/data/calibration.csv \
  --val-csv examples/data/validation.csv \
  --out-dir output --max-nfev 200 --loss linear --multi-start 5 \
  --report-format both --log-level INFO --seed 42
```

明示的な CLI 値が設定値より優先されます。既定値は `max_nfev=200`（各試行）、`multi_start=5`、`loss=linear`、`report_format=both`、`log_level=INFO`、`seed=42`。損失は `linear`、`soft_l1`、`huber`、`cauchy`、`arctan`、レポート形式は `md`、`html`、`both`、ログレベルは `DEBUG`、`INFO`、`WARNING`、`ERROR`。成功時は終了コード0、入力・同定エラーは2です。

SciPy `least_squares(method="trf", bounds=...)` を使用します。`multi_start` は設定初期点以外の候補数で、0または1では追加試行を無効化します。候補は境界内で一様サンプリングされます。収束した有限解のうち、同じ損失関数の `cost` が最小のものを採用し、完全な同点は先の試行を優先します。全試行が失敗した場合のみ全体を失敗とします。各試行の初期値、結果、代価、評価数、終了理由を保存します。大域最適性は保証しません。`nfev` には有限差分 Jacobian の追加呼び出しを含みません。

## 出力と指標

実行ごとに `<root_dir>/<run_name>_<YYYYMMDD_HHMMSS>/` を作成し、`report.md`、`report.html`、`fit_summary.json`、`config_snapshot.yaml`、`run.log`、`figures/` の4枚の PNG を保存します。画像はこの README と同名です。HTML は画像を内包し、オフラインで共有できます。`save_predictions_csv=true` の場合は `data/calibration_predictions.csv` と `data/validation_predictions.csv` も保存します。形式は `report_format` に従います。同名ディレクトリは上書きせず、秒を進めて空き名を確保します。

検証ではパラメータを再同定しません。RMSE、MAE、最大絶対誤差、最大圧力の偏差・相対誤差・百分率、最大圧力位相の偏差を算出します。残差は予測−観測、位相は標本上の最大位置（同値なら最初）で、補間しません。相対誤差は最大圧力偏差を観測最大値の絶対値で割り、分母0なら `null` とします。工学的な合格判定閾値は設定していません。

## 不確かさと物理的制約

線形損失では `sigma²=sum(r²)/(N-2)`、`Cov=sigma²*(JᵀJ)^-1` を SVD で計算します。1σは対角要素の平方根、個別区間には正規分位点を使います。相関は `Cov[0,1]/(std[0]*std[1])` で、絶対値0.95以上を強い結合として警告します。同時信頼楕円は `(p-p_hat)ᵀ Cov^-1 (p-p_hat)=chi2.ppf(level,2)`。95%の閾値は約5.991で、個別区間の1.96σとは異なります。

局所線形性、独立・等分散誤差、正しいモデル、識別可能性、内点最適解を仮定した漸近近似です。有限標本での厳密な被覆率や実機の妥当性は保証しません。境界までの距離が範囲の1e-4未満、Jacobian の階数不足・条件数1e8超、またはロバスト損失では通常の不確かさ推定を無効化して診断を出します。分散0では相関と非退化楕円は未定義です。境界をまたぐ領域は切り詰めず警告します。

標準モデルは閉じた質量の理想気体単一領域、γ=1.35、R=287 J/(kg K)、排気量0.5 L、圧縮比10、正弦ピストン運動、面積0.035 m²、基準 h=250 W/(m² K) を仮定します。`dU=dQ-p dV-h A (T-Twall) dt` を角度積分し、`dt/dtheta=1/(6*rpm)`。Wiebe 定数は6.908です。吸排気、可変比熱、放射、詳細な連桿形状は扱いません。

## モジュールと拡張

`config.py` は設定、`data.py` は CSV、`model.py` は前向きモデルと残差、`fit.py` は同定、`uncertainty.py` は統計診断、`metrics.py` は指標、`report.py` は出力、`cli.py` は実行管理を担当します。独自モデルは `ForwardModel.predict(parameters, data)` を実装し、観測と同じ長さの有限値を返します。標準モデルはクランク角と圧力用です。時間・温度を扱うにはデータ変換またはモデルの置換が必要です。詳細な API・出力構成は [English](README.en.md) を参照してください。
