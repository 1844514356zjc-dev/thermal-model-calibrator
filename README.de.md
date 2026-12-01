# Thermal-model-calibrator V1

[简体中文](README.zh-CN.md) · [English](README.en.md) · [日本語](README.ja.md) · [Deutsch](README.de.md)

Eine Python-CLI für die thermische Modellierung und Verbrennungsmotoren: **genau zwei Parameter** unter Einhaltung ihrer Grenzen identifizieren und anschließend bei einem unabhängigen Betriebspunkt mit festen Parametern validieren. Das Beispielmodell kombiniert eine Einzonen-Wiebe-Verbrennung mit vereinfachter Wärmeübertragung und schätzt `wiebe_m` und `ht_scale`.

## Beispielergebnisse

Die Abbildungen stammen aus einem tatsächlichen Lauf mit den enthaltenen synthetischen Daten. Seed: 42; wahre Parameter: `[2.2, 1.25]`; Standardabweichung des unabhängigen gaußschen Druckrauschens: 15 kPa. Der konfigurierte Startpunkt und fünf zusätzliche Kandidaten ergeben sechs Anpassungen.

| Größe | Ergebnis |
|---|---:|
| `wiebe_m` (Schätzung ± 1σ) | 2.20241 ± 0.00312 |
| `ht_scale` (Schätzung ± 1σ) | 1.24450 ± 0.01636 |
| Parameterkorrelation ρ₁₂ | −0.3196 |
| Kalibrierungs-RMSE | 13.88 kPa |
| Unabhängiger Validierungs-RMSE | 15.10 kPa |
| Relativer Spitzendruckfehler der Validierung | −0.332% |
| Phasenabweichung des Spitzendrucks der Validierung | 0° |

### Kalibrierung: Zylinderdruck vor und nach der Anpassung

![Gemessener Druck, Anfangsvorhersage und angepasste Kurve](docs/images/01_calibration_fit.png)

### Unabhängige Validierung mit festen Parametern

![Druckvorhersage am unabhängigen Betriebspunkt](docs/images/03_validation_pred.png)

### Residuenanalyse

![Residuen über Kurbelwinkel und Vorhersage sowie Histogramm](docs/images/02_residuals_analysis.png)

### Parameterunsicherheit und gemeinsame Konfidenzellipse

![Parametergrenzen, Standardabweichungen und gemeinsame 95%-Konfidenzellipse](docs/images/04_param_uncertainty_ellipse.png)

Die Wiedergewinnung synthetischer Parameter prüft die Konsistenz der Implementierung, nicht die physikalische Gültigkeit für reale Motoren. [Herkunft und Reproduktion der Abbildungen](docs/images/README.md).

## Installation und Schnellstart

Python 3.10 oder neuer. Im Stammverzeichnis des Repositorys ausführen:

```bash
python3 -m pip install -e '.[test]'
python3 -m thermal_calibrator run --config examples/config.yaml
```

Die CSV-Beispiele sind bereits enthalten. Daten erneut erzeugen, kalibrieren und testen:

```bash
thermal-calibrator sample-data --config examples/config.yaml --seed 42
thermal-calibrator run --config examples/config.yaml --multi-start 5 --seed 42
python3 -m pytest -q
```

Alternativ führt `python3 examples/run_demo.py` Datenerzeugung und Berechnung aus. `sample-data` überschreibt die beiden konfigurierten CSV-Dateien. `run --seed` steuert die zusätzlichen Startpunkte; der Seed wird in JSON und Log protokolliert.

## Konfiguration und Eingabedaten

Beispiele: [YAML](examples/config.yaml), [JSON](examples/config.json). Beide Unterbefehle benötigen `--config`. Relative Pfade in der Konfiguration beziehen sich auf deren Verzeichnis, CLI-Pfadüberschreibungen auf das Arbeitsverzeichnis. Unbekannte Konfigurationsschlüssel werden abgelehnt.

Die Blöcke sind `version: 1`, `run_name`, `data.calibration/validation`, `model`, genau zwei `parameters`, `solver` und `output`. Die Parameterreihenfolge lautet `wiebe_m`, `ht_scale`. Für das Standardmodell gelten `0 < lower_bound < upper_bound` und `lower_bound <= initial <= upper_bound`.

```yaml
columns:
  x: angle_deg
  y_obs: pressure_pa
  cycle_col: null
  cycle_value: null
```

Für eine Zyklusauswahl beide Felder `cycle_col` und `cycle_value` setzen. Nach der Auswahl müssen mindestens fünf endliche, gleich lange Messpunkte vorliegen. Druck in Pa muss positiv sein, Kurbelwinkel müssen in [-180,180] Grad streng steigen. Fehlende Spalten/Werte, nichtendliche oder nichtnumerische Beobachtungen, leere Auswahlen und doppelte Winkel führen zu Fehlern. Einheiten werden nicht automatisch erkannt.

Unter `model.operating_conditions.calibration/validation` sind `rpm` (r/min), `p_initial_pa` (Pa), `t_initial_k` (K), `wall_temp_k` (K), `heat_j` (J), `soc_deg` (Grad) und `duration_deg` (Grad) erforderlich. Anfangsdruck und -temperatur gelten beim ersten CSV-Winkel. Alle Werte sind endlich und außer `soc_deg` positiv. Die Betriebspunkte müssen verschiedene Dateien und mindestens eine unterschiedliche Randbedingung verwenden. Die experimentelle Unabhängigkeit muss der Anwender sicherstellen.

## CLI und Mehrfachstarts

```bash
thermal-calibrator run --config examples/config.yaml \
  --calib-csv examples/data/calibration.csv \
  --val-csv examples/data/validation.csv \
  --out-dir output --max-nfev 200 --loss linear --multi-start 5 \
  --report-format both --log-level INFO --seed 42
```

Explizite CLI-Werte überschreiben die Konfiguration. Standardwerte: `max_nfev=200` je Versuch, `multi_start=5`, `loss=linear`, `report_format=both`, `log_level=INFO`, `seed=42`. Verlustfunktionen: `linear`, `soft_l1`, `huber`, `cauchy`, `arctan`. Berichtsformate: `md`, `html`, `both`. Log-Level: `DEBUG`, `INFO`, `WARNING`, `ERROR`. Exit-Code 0 bedeutet Erfolg, 2 einen Eingabe- oder Anpassungsfehler.

Verwendet wird SciPy `least_squares(method="trf", bounds=...)`. `multi_start` zählt Kandidaten zusätzlich zum konfigurierten Startpunkt; 0 oder 1 deaktiviert zusätzliche Versuche. Die Kandidaten werden gleichverteilt innerhalb der Grenzen gezogen. Unter den konvergierten endlichen Ergebnissen gewinnt der kleinste SciPy-`cost` derselben Verlustfunktion; exakte Gleichstände bevorzugen den früheren Versuch. Einzelne Fehlschläge stoppen die übrigen Versuche nicht. Erst wenn alle scheitern, schlägt der Lauf fehl. Startpunkte, Lösungen, Kosten, Status, Meldungen und Auswertungszahlen werden gespeichert. Eine globale Optimalität wird nicht garantiert. `nfev` enthält keine zusätzlichen Funktionsaufrufe zur numerischen Jacobian-Berechnung.

## Ausgaben und Kennzahlen

Jeder Lauf erzeugt `<root_dir>/<run_name>_<YYYYMMDD_HHMMSS>/` mit `report.md`, `report.html`, `fit_summary.json`, `config_snapshot.yaml`, `run.log` und vier PNG-Dateien in `figures/`, benannt wie die Abbildungen dieser README. HTML enthält die Bilder und lässt sich offline als einzelne Datei teilen. Mit `save_predictions_csv=true` entstehen zusätzlich `data/calibration_predictions.csv` und `data/validation_predictions.csv`. `report_format` steuert die Berichtsdateien. Bestehende Laufverzeichnisse werden nicht überschrieben; bei Kollisionen wird der Zeitstempel sekundenweise erhöht.

Die Validierung passt keine Parameter erneut an. Kennzahlen: RMSE, MAE, maximaler Absolutfehler, vorzeichenbehaftete Spitzendruckabweichung, relativer Fehler und Prozentwert sowie Phasenabweichung des Spitzendrucks. Residuum = Vorhersage − Messung. Die Peakposition ist das erste abgetastete Maximum ohne Interpolation. Der relative Fehler teilt die Peakabweichung durch den Betrag des gemessenen Peaks; bei Nenner 0 ist er `null`. Es wird kein technischer Abnahmegrenzwert vorausgesetzt.

## Unsicherheit und Modellgrenzen

Bei linearem Verlust: `sigma²=sum(r²)/(N-2)` und `Cov=sigma²*(JᵀJ)^-1`, berechnet per SVD. Standardabweichungen sind die Wurzeln der Diagonale; marginale Intervalle verwenden Normalquantile. Korrelation: `Cov[0,1]/(std[0]*std[1])`; Beträge ab 0.95 lösen eine Kopplungswarnung aus. Die gemeinsame Konfidenzellipse erfüllt `(p-p_hat)ᵀ Cov^-1 (p-p_hat)=chi2.ppf(level,2)`. Die 95%-Schwelle beträgt etwa 5.991 und ist nicht der marginale Faktor 1.96σ.

Dies ist eine asymptotische lokale Gauß-Näherung mit lokal linearem Modell, unabhängigen homoskedastischen Fehlern, Identifizierbarkeit und innerem Optimum. Sie liefert keine exakte Überdeckung für endliche Stichproben. Modellfehler und Unsicherheit der Randbedingungen bleiben unberücksichtigt. Bei Grenzabstand unter 1e-4 der Parameterspanne, Rangmangel, Jacobian-Konditionszahl über 1e8 oder robustem Verlust wird die gewöhnliche Unsicherheitsschätzung unterdrückt und diagnostiziert. Nullvarianzen machen Korrelation und nichtentartete Ellipse undefiniert. Bereiche über Grenzen hinaus bleiben unbeschnitten und erhalten Warnungen.

Das Standardmodell nutzt ein geschlossenes Einzonen-Idealgas mit γ=1.35, R=287 J/(kg K), 0.5 L Hubvolumen, Verdichtungsverhältnis 10, sinusförmiger Kolbenbewegung, Fläche 0.035 m² und Basis-h=250 W/(m² K). `dU=dQ-p dV-h A (T-Twall) dt` wird über den Kurbelwinkel integriert, `dt/dtheta=1/(6*rpm)`. Die Wiebe-Konstante ist 6.908. Gaswechsel, variable Wärmekapazität, Strahlung und detaillierte Pleuelgeometrie sind nicht enthalten.

## Module und Erweiterung

`config.py` validiert Einstellungen, `data.py` lädt CSV, `model.py` definiert Vorwärtsmodell und Residuen, `fit.py` passt an, `uncertainty.py` berechnet statistische Diagnosen, `metrics.py` Kennzahlen, `report.py` Ausgaben und `cli.py` den Ablauf. Eigene Modelle implementieren `ForwardModel.predict(parameters, data)` und liefern endliche Vorhersagen gleicher Länge wie die Beobachtungen. Das Standardmodell verwendet Kurbelwinkel und Druck; für Zeit- oder Temperaturziele sind Umrechnung oder Modellersatz erforderlich. Weitere API- und Ausgabedetails stehen in [English](README.en.md).
