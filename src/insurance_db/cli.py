"""Commands for the local Phase 3 database platform."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
from sqlalchemy import text
from .platform import (ROOT,SPECS,PlatformError,load_urls,engine_for,create_core,
    migrate_sources,migrate_core,verify_sibling,check_contract,execute_file)
from .audit import import_log
from .verify import verify
from .inventory import inventory


def refresh(engine,seed=False):
    with engine.begin() as conn:
        conn.execute(text('EXEC dbo.usp_refresh_insurance_extensions'))
        if seed:
            execute_file(conn,'sqlserver',ROOT/'sql/sqlserver/seed_addresses.sql')
    print('Derived policy holders and transactions refreshed'+('; synthetic addresses seeded' if seed else ''))


def run_phase2(repo,urls,engine,seed):
    verify_sibling(repo)
    with engine.connect() as conn:
        for table in ('audit.pipeline_runs','audit.pipeline_events','dbo.policy_holders','dbo.transactions'):
            conn.execute(text(f'SELECT TOP (0) * FROM {table}'))
    interpreter=repo/'.venv/bin/python'
    if not interpreter.is_file():
        raise PlatformError('Phase 2 .venv/bin/python not found; complete Phase 2 installation first.')
    logs=repo/'runtime/logs'
    before=set(logs.glob('*.jsonl'))
    # Explicitly pass the validated local connection URLs to Phase 2. Never print them.
    env=os.environ.copy()
    for name,url in urls.items(): env[SPECS[name][0]]=url.render_as_string(hide_password=False)
    cmd=[str(interpreter),'-m','lineage_factory','run','PL_INSURANCE_MASTER','--mode','live']
    result=subprocess.run(cmd,cwd=repo,env=env,check=False)
    new=set(logs.glob('*.jsonl'))-before
    if len(new)!=1:
        raise PlatformError('Expected one new Phase 2 master log; check Phase 2 terminal output and runtime/logs. No automatic import.')
    with engine.begin() as conn: status=import_log(conn,new.pop())
    if result.returncode or status!='SUCCEEDED':
        raise PlatformError('Phase 2 live master did not succeed. Audit saved; extensions not refreshed.')
    refresh(engine,seed)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--phase2',type=Path,default=ROOT.parent/'enterprise-data-factory')
    p.add_argument('--env-file',type=Path,help='Defaults to Phase 2 .env')
    sub=p.add_subparsers(dest='cmd',required=True)
    for name in ('preflight','create-core','migrate','run','refresh','verify','inventory','import-log'):
        s=sub.add_parser(name)
        if name in ('run','refresh'): s.add_argument('--seed-demo-addresses',action='store_true')
        if name in ('run','verify'): s.add_argument('--expect-fixture',action='store_true')
        if name=='import-log': s.add_argument('path',type=Path)
    a=p.parse_args(argv); engines={}; repo=a.phase2.resolve(); step=a.cmd
    try:
        urls=load_urls((a.env_file or repo/'.env').resolve())
        if a.cmd=='create-core': create_core(urls['sqlserver']); return 0
        if a.cmd in ('migrate','run'): verify_sibling(repo)
        for name,url in urls.items(): engines[name]=engine_for(url)
        if a.cmd=='preflight':
            for name,engine in engines.items():
                step=f'{name} connectivity'
                with engine.connect() as conn:
                    conn.execute(text('SELECT 1')).scalar_one()
                    print(f'{name}: connected to {url_db(urls[name])}')
                    try: check_contract(conn,name); print('  Phase 2 table contract matches')
                    except PlatformError as exc: print(f'  Baseline not yet ready: {exc}')
            print('PREFLIGHT CONNECTIVITY PASSED (table readiness reported separately)')
        elif a.cmd=='migrate':
            # Check all connectivity first; avoid mutating sources if SQL is unreachable.
            for name,e in engines.items():
                step=f'{name} connectivity'
                with e.connect() as conn: conn.execute(text('SELECT 1')).scalar_one()
            step='SQL migration'; migrate_core(engines['sqlserver'])
            for name in ('mysql','postgresql'):
                step=f'{name} migration'; migrate_sources(engines[name],name)
        elif a.cmd=='run':
            step='Phase 2 live integration'
            run_phase2(repo,urls,engines['sqlserver'],a.seed_demo_addresses)
            step='live verification'; verify(engines,a.expect_fixture)
        elif a.cmd=='refresh': refresh(engines['sqlserver'],a.seed_demo_addresses)
        elif a.cmd=='verify': verify(engines,a.expect_fixture)
        elif a.cmd=='inventory': inventory(engines)
        elif a.cmd=='import-log':
            with engines['sqlserver'].begin() as conn: import_log(conn,a.path)
        return 0
    except PlatformError as exc:
        print(f'ERROR: {exc}',file=sys.stderr); return 1
    except Exception as exc:
        print(f'ERROR during {step}: {type(exc).__name__}. Check local connectivity, database logs and configured credentials (do not share .env).',file=sys.stderr); return 1
    finally:
        for e in engines.values(): e.dispose()


def url_db(url): return url.database
