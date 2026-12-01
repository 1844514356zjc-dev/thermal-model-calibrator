"""Versioned configuration, strict keys, explicit units and resolved paths."""
from copy import deepcopy
from pathlib import Path
import math
import json
import re
from typing import Any
import yaml
from .data import BOUNDARIES

SOLVER = dict(method='trf', loss='linear', f_scale=1., x_scale='jac', ftol=1e-8, xtol=1e-8, gtol=1e-8, max_nfev=200, multi_start=5, confidence_level=.95)
OUTPUT = dict(root_dir='output', report_format='both', dpi=150, save_predictions_csv=True)

def keys(obj: Any, allowed: set[str], required: set[str], where: str) -> None:
    if not isinstance(obj, dict): raise ValueError(f'{where} must be a mapping')
    if set(obj)-allowed: raise ValueError(f'{where}: unknown keys {set(obj)-allowed}')
    if required-set(obj): raise ValueError(f'{where}: missing keys {required-set(obj)}')

def number(value: Any, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float,int)) or not math.isfinite(value):
        raise ValueError(f'{where} must be a finite number')
    return float(value)

def validate_config(raw: dict, base: Path = Path('.')) -> dict:
    c = deepcopy(raw)
    required = {'version','run_name','data','model','parameters'}
    keys(c, required|{'solver','output'},required,'config')
    if type(c['version']) is not int or c['version'] != 1: raise ValueError('version must be integer 1')
    if not isinstance(c['run_name'],str) or not re.fullmatch(r'[A-Za-z0-9_-]+',c['run_name']): raise ValueError('run_name must contain letters, digits, _ or -')
    keys(c['data'],{'calibration','validation'},{'calibration','validation'},'data')
    for kind, spec in c['data'].items():
        keys(spec,{'csv_path','columns'},{'csv_path','columns'},f'data.{kind}')
        if not isinstance(spec['csv_path'],str) or not spec['csv_path']: raise ValueError('csv_path must be a nonempty string')
        spec['csv_path'] = str((base/spec['csv_path']).resolve())
        cols=spec['columns']
        keys(cols,{'x','y_obs','cycle_col','cycle_value'},{'x','y_obs'},'columns')
        cols.setdefault('cycle_col',None); cols.setdefault('cycle_value',None)
        names=[cols['x'],cols['y_obs']]+([cols['cycle_col']] if cols['cycle_col'] is not None else [])
        if any(not isinstance(n,str) or not n for n in names) or len(set(names)) != len(names): raise ValueError('column names must be distinct nonempty strings')
        if (cols['cycle_col'] is None) != (cols['cycle_value'] is None): raise ValueError('cycle_col and cycle_value must be specified together')
        if cols['cycle_value'] is not None and not isinstance(cols['cycle_value'],(str,int,float)): raise ValueError('cycle_value must be a scalar')
    keys(c['model'],{'name','operating_conditions'},{'name','operating_conditions'},'model')
    if c['model']['name'] != 'wiebe_heat_transfer': raise ValueError('supported model: wiebe_heat_transfer')
    oc=c['model']['operating_conditions']
    keys(oc,{'calibration','validation'},{'calibration','validation'},'operating_conditions')
    for kind,b in oc.items():
        keys(b,set(BOUNDARIES),set(BOUNDARIES),f'conditions.{kind}')
        for k,v in b.items():
            n=number(v,k)
            if k != 'soc_deg' and n <= 0: raise ValueError(f'{k} must be positive')
    pars=c['parameters']
    if not isinstance(pars,list) or len(pars)!=2: raise ValueError('parameters must contain exactly 2 entries')
    for i,p in enumerate(pars):
        fields={'name','initial','lower_bound','upper_bound','unit','description'}
        keys(p,fields,fields,f'parameters[{i}]')
        if p['name'] != ('wiebe_m','ht_scale')[i]: raise ValueError('parameter order must be wiebe_m, ht_scale for default model')
        for k in ('unit','description'):
            if not isinstance(p[k],str): raise ValueError(f'{k} must be a string')
        a,lo,hi=(number(p[k],k) for k in ('initial','lower_bound','upper_bound'))
        if not 0 < lo < hi or not lo <= a <= hi: raise ValueError('require 0 < lower_bound < upper_bound and lower_bound <= initial <= upper_bound')
    keys(c.get('solver',{}),set(SOLVER),set(),'solver')
    c['solver']={**SOLVER,**c.get('solver',{})}; s=c['solver']
    if s['method']!='trf': raise ValueError('solver.method must be trf')
    if s['loss'] not in ('linear','soft_l1','huber','cauchy','arctan'): raise ValueError('unsupported solver.loss')
    for k in ('f_scale','ftol','xtol','gtol'):
        if number(s[k],k)<=0: raise ValueError(f'{k} must be positive')
    for k in ('ftol','xtol','gtol'):
        if s[k] <= 2.23e-16: raise ValueError(f'{k} must exceed machine epsilon')
    if type(s['max_nfev']) is not int or s['max_nfev']<=0: raise ValueError('max_nfev must be a positive integer')
    if type(s['multi_start']) is not int or s['multi_start'] < 0: raise ValueError('multi_start must be a nonnegative integer')
    if not 0 < number(s['confidence_level'],'confidence_level') < 1: raise ValueError('confidence_level must be in (0,1)')
    scale=s['x_scale']
    if not (isinstance(scale,str) and scale == 'jac'):
        if not isinstance(scale,(int,float,list)) or isinstance(scale,bool): raise ValueError('x_scale must be jac, positive scalar or length-2 list')
        vals=scale if isinstance(scale,list) else [scale]
        if isinstance(scale,list) and len(vals)!=2: raise ValueError('x_scale list must have length 2')
        if any(number(v,'x_scale')<=0 for v in vals): raise ValueError('x_scale must be positive')
    keys(c.get('output',{}),set(OUTPUT),set(),'output')
    c['output']={**OUTPUT,**c.get('output',{})}; o=c['output']
    if not isinstance(o['root_dir'],str) or not o['root_dir']: raise ValueError('root_dir must be a nonempty string')
    o['root_dir']=str((base/o['root_dir']).resolve())
    if o['report_format'] not in ('md','html','both'): raise ValueError('report_format must be md, html or both')
    if type(o['dpi']) is not int or o['dpi']<50 or o['dpi']>1200: raise ValueError('dpi must be an integer in [50,1200]')
    if type(o['save_predictions_csv']) is not bool: raise ValueError('save_predictions_csv must be boolean')
    return c

def load_config(path: str | Path) -> dict:
    p=Path(path)
    if p.suffix.lower() not in ('.yaml','.yml','.json'): raise ValueError('config must be YAML or JSON')
    text=p.read_text(encoding='utf-8')
    raw=json.loads(text) if p.suffix.lower()=='.json' else yaml.safe_load(text)
    return validate_config(raw,p.resolve().parent)
