import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from thermal_calibrator.data import Dataset, load_csv
from thermal_calibrator.fit import fit_parameters
from thermal_calibrator.model import WiebeModel, prediction
from thermal_calibrator.metrics import metrics
from thermal_calibrator.sample import generate_samples, TRUE_PARAMETERS
from thermal_calibrator.report import export_report
from thermal_calibrator.cli import main

@pytest.fixture(scope='module')
def fitted(tmp_path_factory):
    out = tmp_path_factory.mktemp('samples')
    a,b = generate_samples(out)
    calibration, validation = load_csv(a),load_csv(b)
    model = WiebeModel()
    fit = fit_parameters(model, calibration)
    return out, calibration,validation,model,fit

def test_noisy_recovery(fitted):
    _,c,_,model,fit = fitted
    assert np.allclose(fit.parameters,TRUE_PARAMETERS,atol=.04)
    assert np.all(fit.parameters > fit.lower)
    assert np.all(fit.parameters < fit.upper)
    assert fit.covariance.shape == (2,2)
    assert np.linalg.eigvalsh(fit.covariance).min() >= 0
    assert fit.confidence_interval.shape == (2,2)
    assert np.linalg.norm(prediction(model,fit.parameters,c)-c.pressure) < np.linalg.norm(prediction(model,fit.initial,c)-c.pressure)

def test_csv_schema_and_mapping(fitted,tmp_path):
    out,*_ = fitted
    frame = pd.read_csv(out/'calibration.csv')
    frame.rename(columns={'angle_deg':'CAD'}).to_csv(tmp_path/'mapped.csv',index=False)
    assert len(load_csv(tmp_path/'mapped.csv',{'angle_deg':'CAD'}).angle)==281
    with pytest.raises(ValueError,match='missing required'): load_csv(tmp_path/'mapped.csv')
    for change in ('nan','order','boundary','negative'):
        f=frame.copy()
        if change=='nan': f.loc[3,'pressure_pa']=np.nan
        if change=='order': f.loc[3,'angle_deg']=f.loc[2,'angle_deg']
        if change=='boundary': f.loc[3,'rpm']=999
        if change=='negative': f.loc[3,'pressure_pa']=-1
        f.to_csv(tmp_path/'bad.csv',index=False)
        with pytest.raises(ValueError): load_csv(tmp_path/'bad.csv')

def test_length_and_metrics(fitted):
    _,c,*_=fitted
    with pytest.raises(ValueError,match='equal-length'): Dataset(c.angle,c.pressure[:-1],c.boundary)
    s=metrics(np.array([0,1,2]),np.array([1,3,2]),np.array([2,2,4]))
    assert s['rmse_pa']==pytest.approx(np.sqrt(2))
    assert s['mae_pa']==pytest.approx(4/3)
    assert s['max_abs_error_pa']==2
    assert s['peak_pressure_bias_pa']==1
    assert s['peak_angle_bias_deg']==1
    with pytest.raises(ValueError): metrics(np.array([0]),np.array([1,2]),np.array([1]))

def test_fixed_validation_and_report(fitted,tmp_path):
    _,c,v,model,fit=fitted
    original=fit.parameters.copy()
    expected=metrics(v.angle,v.pressure,prediction(model,original,v))
    result=export_report(tmp_path,model,fit,c,v)
    np.testing.assert_array_equal(fit.parameters,original)
    assert result['metrics']['validation']==expected
    for name in ['calibration.png','residuals.png','validation.png','parameters.png']:
        assert (tmp_path/'figures'/dict(zip(['calibration.png','residuals.png','validation.png','parameters.png'],['01_calibration_fit.png','02_residuals_analysis.png','03_validation_pred.png','04_param_uncertainty_ellipse.png']))[name]).read_bytes().startswith(b'\x89PNG')
    for name in ['report.md','report.html','fit_summary.json','data/calibration_predictions.csv','data/validation_predictions.csv']:
        assert (tmp_path/name).stat().st_size>100
    assert 'data:image/png;base64,' in (tmp_path/'report.html').read_text()
    assert json.loads((tmp_path/'fit_summary.json').read_text())['fit']['covariance'] is not None

def test_bound_and_singular_fallback(fitted):
    _,c,_,model,_=fitted
    bound=fit_parameters(model,c,initial=(1.,.7),upper=(1.5,3.))
    assert bound.std is None and any('bound' in n for n in bound.diagnostics)
    class Singular:
        def predict(self,p,data): return np.full_like(data.pressure,p[0]*1e5)
    fit=fit_parameters(Singular(),c)
    assert fit.covariance is None
    assert any('Jacobian' in n for n in fit.diagnostics)
    with pytest.raises(ValueError): fit_parameters(model,c,initial=(8.,1.))

