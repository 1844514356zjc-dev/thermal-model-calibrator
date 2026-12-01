"""Configuration-driven reproducible CLI and run lifecycle."""
import argparse
from datetime import datetime
import logging
from pathlib import Path
import sys
import yaml
from .config import load_config, validate_config
from .data import load_condition
from .fit import fit_parameters
from .model import WiebeModel

def create_run_directory(root: str, name: str) -> Path:
    """Atomic mkdir; advance timestamp on collision without overwriting prior runs."""
    from datetime import timedelta
    stamp=datetime.now()
    Path(root).mkdir(parents=True,exist_ok=True)
    for i in range(86400):
        path=Path(root)/f'{name}_{(stamp+timedelta(seconds=i)):%Y%m%d_%H%M%S}'
        try:
            path.mkdir()
            return path
        except FileExistsError: continue
    raise RuntimeError('unable to allocate unique run directory')

def main(argv: list[str] | None = None) -> int:
    parser=argparse.ArgumentParser(description='Thermal-model-calibrator V1: Pa / crank degrees')
    sub=parser.add_subparsers(dest='command',required=True)
    for name in ('run','sample-data'):
        p=sub.add_parser(name)
        p.add_argument('--config',required=True,help='YAML/JSON configuration; relative paths resolve against config directory')
        p.add_argument('--calib-csv'); p.add_argument('--val-csv'); p.add_argument('--out-dir')
        p.add_argument('--max-nfev',type=int,default=None,help='override solver.max_nfev (default 200)')
        p.add_argument('--multi-start',type=int,default=None,help='extra sampled starts (default 5); 0 or 1 disables extras')
        p.add_argument('--loss',choices=['linear','soft_l1','huber','cauchy','arctan'],default=None,help='override solver.loss (default linear)')
        p.add_argument('--report-format',choices=['md','html','both'],default=None,help='override output.report_format (default both)')
        p.add_argument('--log-level',choices=['DEBUG','INFO','WARNING','ERROR'],default='INFO')
        p.add_argument('--seed',type=int,default=42)
    args=parser.parse_args(argv)
    logger=logging.getLogger('thermal_calibrator.run')
    logger.setLevel(args.log_level); logger.propagate=False
    handlers=[]
    try:
        if args.seed < 0: raise ValueError('seed must be nonnegative')
        c=load_config(args.config)
        for value,kind in ((args.calib_csv,'calibration'),(args.val_csv,'validation')):
            if value: c['data'][kind]['csv_path']=str(Path(value).resolve())
        if args.out_dir: c['output']['root_dir']=str(Path(args.out_dir).resolve())
        if args.max_nfev is not None: c['solver']['max_nfev']=args.max_nfev
        if args.multi_start is not None: c['solver']['multi_start']=args.multi_start
        if args.loss is not None: c['solver']['loss']=args.loss
        if args.report_format is not None: c['output']['report_format']=args.report_format
        c=validate_config(c)
        cp=Path(c['data']['calibration']['csv_path']); vp=Path(c['data']['validation']['csv_path'])
        if cp==vp: raise ValueError('calibration and validation must use separate CSV files')
        if args.command=='sample-data':
            import pandas as pd
            # Same generator/model, but use the configured independent conditions.
            from .data import Dataset
            import numpy as np
            from .sample import TRUE_PARAMETERS
            rng=np.random.default_rng(args.seed)
            for kind,path in (('calibration',cp),('validation',vp)):
                spec=c['data'][kind]; cols=spec['columns']; b=c['model']['operating_conditions'][kind]
                x=np.linspace(-140,140,281)
                data=Dataset(x,np.ones_like(x),b)
                y=WiebeModel().predict(np.array(TRUE_PARAMETERS),data)+rng.normal(0,15000.,len(x))
                values={cols['x']:x,cols['y_obs']:y}
                if cols['cycle_col'] is not None: values[cols['cycle_col']]=cols['cycle_value']
                path.parent.mkdir(parents=True,exist_ok=True)
                pd.DataFrame(values).to_csv(path,index=False)
            import json
            truth=Path(c['output']['root_dir'])/'sample_truth.json'
            truth.parent.mkdir(parents=True,exist_ok=True)
            truth.write_text(json.dumps(dict(wiebe_m=TRUE_PARAMETERS[0],ht_scale=TRUE_PARAMETERS[1],seed=args.seed,noise_std_pa=15000.),indent=2))
            print(f'Generated: {cp}\nGenerated: {vp}\nTruth: {truth}')
            return 0
        out=create_run_directory(c['output']['root_dir'],c['run_name'])
        for h in (logging.FileHandler(out/'run.log',encoding='utf-8'),logging.StreamHandler(sys.stderr)):
            h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
            logger.addHandler(h); handlers.append(h)
        snapshot=c
        (out/'config_snapshot.yaml').write_text(yaml.safe_dump(snapshot,sort_keys=False,allow_unicode=True),encoding='utf-8')
        logger.info('Started run directory=%s; seed=%s',out,args.seed)
        logger.debug('Effective solver settings: %s',c['solver'])
        conditions=c['model']['operating_conditions']
        calibration=load_condition(cp,c['data']['calibration']['columns'],conditions['calibration'])
        validation=load_condition(vp,c['data']['validation']['columns'],conditions['validation'])
        if calibration.boundary==validation.boundary:
            raise ValueError('independent validation requires a different operating condition')
        logger.info('Loaded calibration=%d rows, validation=%d rows',len(calibration.angle),len(validation.angle))
        pars=c['parameters']; model=WiebeModel()
        fit=fit_parameters(model,calibration,*[[p[k] for p in pars] for k in ('initial','lower_bound','upper_bound')],solver=c['solver'],seed=args.seed)
        for note in fit.diagnostics: logger.warning(note)
        from .report import export_report
        summary=export_report(out,model,fit,calibration,validation,config=c)
        logger.info('Fit wiebe_m=%.8g ht_scale=%.8g; nfev=%d',*fit.parameters,fit.nfev)
        logger.info('Fixed-parameter validation RMSE=%.6g Pa',summary['metrics']['validation']['rmse_pa'])
        logger.info('Completed successfully')
        print(f'Run directory: {out}')
        return 0
    except (ValueError,OSError,RuntimeError,TypeError,yaml.YAMLError) as exc:
        if handlers: logger.error('Run failed: %s',exc)
        print(f'ERROR: {exc}',file=sys.stderr)
        return 2
    finally:
        for h in handlers: logger.removeHandler(h); h.close()
