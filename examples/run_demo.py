"""Run from project root: python examples/run_demo.py."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from thermal_calibrator.cli import main
config=str(Path(__file__).with_name('config.yaml'))
if main(['sample-data','--config',config]) != 0:
    raise SystemExit(2)
raise SystemExit(main(['run','--config',config]))
