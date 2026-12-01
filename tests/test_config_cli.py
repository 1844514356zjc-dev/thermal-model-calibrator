from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
import numpy as np
import pandas as pd
import pytest
import yaml
from thermal_calibrator.config import load_config, validate_config
from thermal_calibrator.data import load_condition
from thermal_calibrator.fit import fit_parameters
from thermal_calibrator.model import WiebeModel
from thermal_calibrator.cli import main, create_run_directory

@pytest.fixture
def config(tmp_path):
    c=yaml.safe_load(Path('examples/config.yaml').read_text())
    for kind in ('calibration','validation'): c['data'][kind]['csv_path']=str(tmp_path/f'{kind}.csv')
    c['output']['root_dir']=str(tmp_path/'runs')
    return c

def write_config(c,path):
    path.write_text(yaml.safe_dump(c,sort_keys=False))
    return str(path)

@pytest.mark.parametrize('change',[
 lambda c:c.update(parameters=[]),
 lambda c:c['parameters'].append(c['parameters'][0]),
 lambda c:c['parameters'][0].update(initial=20),
 lambda c:c['parameters'][0].update(lower_bound=5,upper_bound=5),
 lambda c:c['parameters'][0].update(initial=float('nan')),
 lambda c:c['parameters'][0].update(name='wrong'),
 lambda c:c['solver'].update(method='lm'),
 lambda c:c['solver'].update(max_nfev=0),
 lambda c:c['solver'].update(multi_start=-1),
 lambda c:c['solver'].update(multi_start=1.5),
 lambda c:c['solver'].update(multi_start=True),
 lambda c:c['solver'].update(confidence_level=1),
 lambda c:c['solver'].update(x_scale=[1,-1]),
 lambda c:c['output'].update(save_predictions_csv='yes'),
 lambda c:c.update(unexpected=True),
 lambda c:c['data']['calibration']['columns'].update(cycle_col='cycle'),
])
def test_invalid_config(config,change):
    change(config)
    with pytest.raises(ValueError): validate_config(config)

def test_json_yaml_paths(config,tmp_path):
    config['data']['calibration']['csv_path']='relative.csv'
    y=tmp_path/'config.yaml'; j=tmp_path/'config.json'
    y.write_text(yaml.safe_dump(config));j.write_text(json.dumps(config))
    assert load_config(y)==load_config(j)
    assert load_config(y)['data']['calibration']['csv_path']==str(tmp_path/'relative.csv')

def test_cycle_filter(config,tmp_path):
    path=tmp_path/'cycle.csv'
    pd.DataFrame({'a':[0,1,2,3,4]*2,'p':[1,2,3,4,5]*2,'cycle':[1]*5+[2]*5}).to_csv(path,index=False)
    cols=dict(x='a',y_obs='p',cycle_col='cycle',cycle_value=2)
    b=config['model']['operating_conditions']['calibration']
    assert len(load_condition(path,cols,b).angle)==5
    with pytest.raises(ValueError,match='strictly'): load_condition(path,dict(x='a',y_obs='p'),b)
    cols['cycle_value']=3
    with pytest.raises(ValueError,match='no rows'): load_condition(path,cols,b)
    with pytest.raises(ValueError,match='missing required'): load_condition(path,dict(x='wrong',y_obs='p'),b)

@pytest.mark.parametrize('report_format,save_csv',[('both',True),('md',False),('html',True)])
def test_cli_end_to_end(config,tmp_path,report_format,save_csv):
    config['output'].update(report_format=report_format,save_predictions_csv=save_csv,dpi=75)
    path=write_config(config,tmp_path/'config.yaml')
    assert main(['sample-data','--config',path,'--seed','42'])==0
    command=[sys.executable,'-m','thermal_calibrator','run','--config',path,'--max-nfev','200','--log-level','DEBUG']
    result=subprocess.run(command,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    out=next((tmp_path/'runs').glob('wiebe_demo_*'))
    assert re.fullmatch(r'wiebe_demo_\d{8}_\d{6}',out.name)
    for name in ['fit_summary.json','config_snapshot.yaml','run.log','figures/01_calibration_fit.png','figures/02_residuals_analysis.png','figures/03_validation_pred.png','figures/04_param_uncertainty_ellipse.png']:
        assert (out/name).stat().st_size>0
    assert (out/'report.md').exists()==(report_format in ('both','md'))
    assert (out/'report.html').exists()==(report_format in ('both','html'))
    assert (out/'data/calibration_predictions.csv').exists()==save_csv
    summary=json.loads((out/'fit_summary.json').read_text())
    assert np.allclose(summary['fit']['parameters'],[2.2,1.25],atol=.04)
    assert summary['validation_refitted'] is False
    assert len(summary['fit']['attempts'])==6
    assert summary['fit']['ellipse']['confidence_level']==.95
    assert -1 <= summary['fit']['correlation'] <= 1
    assert summary['metrics']['validation']['rmse_pa']<20000
    assert 'Completed successfully' in (out/'run.log').read_text()
    assert load_config(out/'config_snapshot.yaml')['solver']['max_nfev']==200

def test_cli_failure_and_collision(config,tmp_path,capsys):
    path=write_config(config,tmp_path/'config.yaml')
    assert main(['run','--config',path])==2
    out=next((tmp_path/'runs').glob('wiebe_demo_*'))
    assert 'Run failed' in (out/'run.log').read_text()
    assert 'ERROR' in capsys.readouterr().err
    assert create_run_directory(str(tmp_path/'runs'),'wiebe_demo')!=out

def test_robust_and_confidence(config,tmp_path):
    path=write_config(config,tmp_path/'config.yaml')
    assert main(['sample-data','--config',path])==0
    spec=config['data']['calibration']
    data=load_condition(spec['csv_path'],spec['columns'],config['model']['operating_conditions']['calibration'])
    fit=fit_parameters(WiebeModel(),data,solver={'loss':'soft_l1','f_scale':15000})
    assert fit.std is None and any('Robust' in n for n in fit.diagnostics)
    a=fit_parameters(WiebeModel(),data,solver={'confidence_level':.80})
    b=fit_parameters(WiebeModel(),data,solver={'confidence_level':.99})
    assert np.all((a.confidence_interval[:,1]-a.confidence_interval[:,0])<(b.confidence_interval[:,1]-b.confidence_interval[:,0]))

def test_overrides_and_budget_failure(config,tmp_path):
    path=write_config(config,tmp_path/'config.yaml')
    assert main(['sample-data','--config',path])==0
    dest=tmp_path/'overridden'
    assert main(['run','--config',path,'--calib-csv',config['data']['calibration']['csv_path'],'--val-csv',config['data']['validation']['csv_path'],'--out-dir',str(dest),'--loss','huber','--multi-start','0','--seed','19','--report-format','md'])==0
    out=next(dest.glob('wiebe_demo_*'))
    snapshot=load_config(out/'config_snapshot.yaml')
    assert snapshot['solver']['loss']=='huber'
    assert snapshot['solver']['multi_start']==0
    fit=json.loads((out/'fit_summary.json').read_text())['fit']
    assert len(fit['attempts'])==1 and fit['seed']==19
    assert snapshot['output']['report_format']=='md'
    assert not (out/'report.html').exists()
    assert json.loads((out/'fit_summary.json').read_text())['fit']['covariance'] is None
    assert main(['run','--config',path,'--max-nfev','1'])==2
    failed=next((tmp_path/'runs').glob('wiebe_demo_*'))
    assert 'did not converge' in (failed/'run.log').read_text()
    assert not (failed/'fit_summary.json').exists()

@pytest.mark.parametrize('value',[float('nan'),float('inf'),'invalid'])
def test_mapped_observation_errors(config,tmp_path,value):
    path=tmp_path/'invalid_observations.csv'
    pd.DataFrame({'CAD':[0,1,2,3,4],'P':[1,2,value,4,5]}).to_csv(path,index=False)
    with pytest.raises(ValueError):
        load_condition(path,dict(x='CAD',y_obs='P'),config['model']['operating_conditions']['calibration'])
