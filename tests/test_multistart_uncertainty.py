"""Numerical inference invariants and multistart selection/failure behavior."""
from types import SimpleNamespace
import numpy as np
import pytest
from scipy.stats import chi2, norm
import thermal_calibrator.fit as fitting
from thermal_calibrator.data import Dataset
from thermal_calibrator.model import WiebeModel
from thermal_calibrator.metrics import metrics
from thermal_calibrator.sample import generate_samples, TRUE_PARAMETERS
from thermal_calibrator.data import load_csv
from thermal_calibrator.uncertainty import confidence_ellipse, estimate_uncertainty


def test_multistart_truth_and_seed(tmp_path):
    path,_=generate_samples(tmp_path)
    data=load_csv(path)
    a=fitting.fit_parameters(WiebeModel(),data,solver={'multi_start':3},seed=123)
    b=fitting.fit_parameters(WiebeModel(),data,solver={'multi_start':3},seed=123)
    c=fitting.fit_parameters(WiebeModel(),data,solver={'multi_start':2},seed=124)
    assert len(a.attempts)==4
    np.testing.assert_array_equal(a.attempts[0].initial,a.initial)
    for first,second in zip(a.attempts,b.attempts):
        np.testing.assert_array_equal(first.initial,second.initial)
        assert np.all(first.initial>=a.lower) and np.all(first.initial<=a.upper)
    np.testing.assert_array_equal(a.parameters,b.parameters)
    assert not np.array_equal(a.attempts[1].initial,c.attempts[1].initial)
    assert np.allclose(a.parameters,TRUE_PARAMETERS,atol=.04)
    assert a.cost==min(v.cost for v in a.attempts if v.success)
    assert a.total_nfev==sum(v.nfev for v in a.attempts)
    assert a.covariance is not None and a.correlation is not None and a.ellipse is not None


def test_selection_skips_failures_and_uses_cost(monkeypatch):
    calls=[]
    statuses=[(True,20.),(False,0.),(True,3.),(True,9.)]
    j=np.array([[1.,0],[0,1],[1,1],[2,1],[1,2]])
    def solve(fun,x,**kwargs):
        calls.append((x.copy(),kwargs))
        ok,cost=statuses[len(calls)-1]
        return SimpleNamespace(success=ok,cost=cost,x=np.array([2.,1.]),nfev=4,status=1 if ok else 0,message='test',jac=j,fun=np.ones(5),optimality=.001)
    monkeypatch.setattr(fitting,'least_squares',solve)
    result=fitting.fit_parameters(None,None,solver={'multi_start':3,'loss':'soft_l1'},seed=17)
    assert result.selected_start_index==2 and result.cost==3
    assert result.attempts[1].success is False
    assert all(c[1]['method']=='trf' for c in calls)
    assert all(c[1]['loss']=='soft_l1' for c in calls)
    assert any('failed' in d for d in result.diagnostics)
    np.testing.assert_array_equal(result.selected_initial,calls[2][0])


@pytest.mark.parametrize('count',[0,1])
def test_disabled_multistart_and_failure(monkeypatch,count):
    calls=[]
    def solve(fun,x,**kwargs):
        calls.append(x)
        raise ValueError('forward model cannot evaluate this starting point')
    monkeypatch.setattr(fitting,'least_squares',solve)
    with pytest.raises(RuntimeError,match='any of 1 starts'):
        fitting.fit_parameters(None,None,solver={'multi_start':count})
    assert len(calls)==1


def test_failed_start_does_not_abort_other_starts(monkeypatch):
    count=0
    def solve(fun,x,**kwargs):
        nonlocal count
        count+=1
        if count==1: raise ValueError('bad configured initial')
        return SimpleNamespace(success=True,cost=3.,x=np.array([2.,1.]),nfev=3,status=1,message='ok',jac=np.array([[1.,0],[0,1],[1,1],[2,1],[1,2]]),fun=np.ones(5),optimality=.001)
    monkeypatch.setattr(fitting,'least_squares',solve)
    result=fitting.fit_parameters(None,None,solver={'multi_start':2})
    assert count==3 and result.selected_start_index==1
    assert result.attempts[0].cost is None
    assert 'bad configured initial' in result.attempts[0].message


def test_covariance_correlation_and_joint_contour():
    j=np.array([[1.,0],[1,1],[0,1],[2,1],[1,2],[2,2]])
    residual=np.array([1.,-1.,2.,-2.,.5,-.5])
    center=np.array([2.,1.])
    result=estimate_uncertainty(j,residual,center,np.array([-10.,-10.]),np.array([10.,10.]),.90)
    variance=residual@residual/(len(residual)-2)
    expected=variance*np.linalg.inv(j.T@j)
    np.testing.assert_allclose(result.covariance,expected)
    np.testing.assert_allclose(result.std,np.sqrt(np.diag(expected)))
    assert result.correlation==pytest.approx(expected[0,1]/np.sqrt(expected[0,0]*expected[1,1]))
    assert result.correlation<0
    np.testing.assert_allclose(result.confidence_interval[:,1]-center,norm.ppf(.95)*result.std)
    ellipse=result.ellipse
    offsets=ellipse.points-center
    distances=np.einsum('ni,ij,nj->n',offsets,np.linalg.inv(expected),offsets)
    np.testing.assert_allclose(distances,chi2.ppf(.90,2),rtol=1e-12)
    np.testing.assert_allclose(ellipse.points[0],ellipse.points[-1])
    assert ellipse.semi_axes[0]>=ellipse.semi_axes[1]>0
    assert ellipse.chi2_threshold==pytest.approx(chi2.ppf(.90,2))
    angle=np.deg2rad(ellipse.angle_deg)
    vector=np.array([np.cos(angle),np.sin(angle)])
    np.testing.assert_allclose(expected@vector,ellipse.semi_axes[0]**2/ellipse.chi2_threshold*vector)


@pytest.mark.parametrize('case',['rank','condition','bound','robust'])
def test_uncertainty_safe_fallback(case):
    j=np.array([[1.,0],[0,1],[1,1],[2,1],[1,2]])
    center=np.array([2.,1.])
    lo,hi=np.array([0.,0.]),np.array([5.,3.])
    loss='linear'
    if case=='rank': j[:,1]=j[:,0]
    if case=='condition': j[:,1]*=1e-10
    if case=='bound': center[0]=1e-6
    if case=='robust': loss='huber'
    result=estimate_uncertainty(j,np.ones(5),center,lo,hi,loss=loss)
    assert result.covariance is None and result.std is None
    assert result.correlation is None and result.ellipse is None and result.confidence_interval is None
    assert result.diagnostics


def test_zero_variance_and_strong_coupling():
    j=np.array([[1.,0],[0,1],[1,1],[2,1],[1,2]])
    p=np.array([2.,1.]);lo=np.array([-100.,-100.]);hi=-lo
    zero=estimate_uncertainty(j,np.zeros(5),p,lo,hi)
    assert zero.correlation is None and zero.ellipse is None
    np.testing.assert_array_equal(zero.covariance,np.zeros((2,2)))
    coupled=j.copy();coupled[:,1]=j[:,0]+.01*j[:,1]
    result=estimate_uncertainty(coupled,np.ones(5),p,lo,hi)
    assert abs(result.correlation)>.95 and result.ellipse is not None
    assert any('Strong parameter coupling' in n for n in result.diagnostics)


def test_bounds_crossing_and_invalid_ellipse():
    j=np.array([[1.,0],[0,1],[1,1],[2,1],[1,2]])
    result=estimate_uncertainty(j,np.ones(5)*10,np.array([2.,1.]),np.zeros(2),np.array([5.,3.]))
    assert result.ellipse is not None
    assert any('ellipse crosses bounds' in n for n in result.diagnostics)
    for covariance in (np.zeros((2,2)),np.diag([1.,-1.]),np.array([[1.,2.],[0,1.]])):
        with pytest.raises(ValueError): confidence_ellipse(np.zeros(2),covariance)


def test_thermal_peak_metrics():
    scores=metrics(np.array([-2.,0.,2.]),np.array([2.,5.,3.])*1e5,np.array([3.,4.,6.])*1e5)
    assert scores['peak_pressure_bias_pa']==1e5
    assert scores['peak_pressure_relative_error']==pytest.approx(.2)
    assert scores['peak_pressure_relative_error_pct']==pytest.approx(20)
    assert scores['peak_angle_bias_deg']==2
    assert scores['measured_peak_angle_deg']==0
    assert scores['predicted_peak_angle_deg']==2
    zero=metrics(np.arange(3),np.zeros(3),np.ones(3))
    assert zero['peak_pressure_relative_error'] is None
    # Tied sampled maxima consistently select the first occurrence.
    tied=metrics(np.arange(3),np.array([1.,3.,3.]),np.array([4.,4.,1.]))
    assert tied['peak_angle_bias_deg']==-1


def test_real_multistart_escapes_worse_local_minimum():
    class Nonconvex:
        def predict(self,parameters,data):
            a,b=parameters
            x=data.angle
            return 100 + a*a*x + .15*a*x*x + b*x*x*x
    x=np.linspace(0,1,31)
    b=dict(rpm=1800.,p_initial_pa=140000.,t_initial_k=340.,wall_temp_k=430.,heat_j=900.,soc_deg=-12.,duration_deg=55.)
    model=Nonconvex()
    placeholder=Dataset(x,np.ones_like(x),b)
    data=Dataset(x,model.predict(np.array([2.,.8]),placeholder),b)
    single=fitting.fit_parameters(model,data,initial=(-2.,.8),lower=(-3.,.1),upper=(3.,2.),solver={'multi_start':0})
    multi=fitting.fit_parameters(model,data,initial=(-2.,.8),lower=(-3.,.1),upper=(3.,2.),solver={'multi_start':5},seed=42)
    assert single.parameters[0]<0 and single.cost>1e-4
    np.testing.assert_allclose(multi.parameters,[2.,.8],atol=1e-5)
    assert multi.cost<single.cost*1e-6
    assert multi.selected_start_index>0
