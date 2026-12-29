import json
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, text
from insurance_db import platform as p
from insurance_db.audit import parse_log, import_log
from insurance_db.verify import compare_entity, expected_summary


def test_contract_coverage():
    assert len(p.CONTRACT['datasets'])==13
    assert len(p.PROCEDURES)==7
    assert {k:len(p.expected_tables(k)) for k in p.SPECS}=={'mysql':2,'postgresql':2,'sqlserver':9}
    for d in p.CONTRACT['datasets'].values(): assert d['columns'][0]==d['key']


def test_sql_batches_preserve_procedure_body():
    batches=p.split_batches((p.ROOT/'sql/sqlserver/001_baseline.sql').read_text(),'sqlserver')
    procs=[x for x in batches if x.startswith('CREATE OR ALTER PROCEDURE')]
    assert len(procs)==7 and all('BEGIN TRANSACTION;' in x and 'COMMIT TRANSACTION;' in x for x in procs)
    assert len(p.split_batches((p.ROOT/'sql/mysql/001_baseline.sql').read_text(),'mysql'))==4
    assert len(p.split_batches((p.ROOT/'sql/postgresql/001_baseline.sql').read_text(),'postgresql'))==4


def test_additive_schema_contract():
    sql=(p.ROOT/'sql/sqlserver/002_enterprise.sql').read_text()
    for name in ('dbo.customer_addresses','dbo.policy_holders','dbo.transactions','audit.pipeline_runs','audit.pipeline_events'):
        assert 'CREATE TABLE '+name in sql
    assert 'DROP TABLE' not in sql.upper() and 'TRUNCATE TABLE' not in sql.upper()
    assert sql.count('CREATE OR ALTER PROCEDURE')==1
    assert sql.count('CREATE OR ALTER VIEW')==3


def test_phase2_contract_mismatch(tmp_path):
    (tmp_path/'contracts').mkdir()
    for name,data in [('tables',p.CONTRACT),('procedures',p.PROCEDURES)]:
        (tmp_path/'contracts'/f'{name}.json').write_text(json.dumps(data))
    p.verify_sibling(tmp_path)
    (tmp_path/'contracts/tables.json').write_text('{}')
    with pytest.raises(p.PlatformError): p.verify_sibling(tmp_path)


def config_file(tmp_path):
    f=tmp_path/'.env'
    f.write_text('MYSQL_URL=mysql+pymysql://lineage:unit_test_fake@127.0.0.1:3306/insurance_source\nPOSTGRES_URL=postgresql+psycopg://lineage:unit_test_fake@127.0.0.1:5432/insurance_partner\nSQLSERVER_URL=mssql+pyodbc://sa:unit_test_fake@127.0.0.1:1433/insurance_core?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes\n')
    return f


def test_loopback_config(tmp_path):
    urls=p.load_urls(config_file(tmp_path))
    assert urls['sqlserver'].query['driver']=='ODBC Driver 18 for SQL Server'
    assert urls['mysql'].database=='insurance_source'


@pytest.mark.parametrize('old,new',[('127.0.0.1','remote.example.invalid'),('insurance_core','master'),('unit_test_fake','REPLACE_ME'),('Encrypt=yes','odbc_connect=unsafe'),('insurance_partner\n','insurance_partner?host=remote.example.invalid\n'),('Encrypt=yes','Encrypt=unexpected')])
def test_reject_invalid_config(tmp_path,old,new):
    f=config_file(tmp_path); f.write_text(f.read_text().replace(old,new))
    with pytest.raises(p.PlatformError) as exc: p.load_urls(f)
    assert 'unit_test_fake' not in str(exc.value)


def test_baseline_state_guard(monkeypatch):
    monkeypatch.setattr(p,'existing_keys',lambda *x:set())
    assert p.baseline_state(None,'mysql')=='applied'
    monkeypatch.setattr(p,'existing_keys',lambda *x:{('insurance_source','customer_source')})
    with pytest.raises(p.PlatformError): p.baseline_state(None,'mysql')
    monkeypatch.setattr(p,'existing_keys',lambda *x:{('insurance_source','customer_source'),('insurance_source','payment_source')})
    monkeypatch.setattr(p,'check_contract',lambda *x:None)
    assert p.baseline_state(None,'mysql')=='adopted'


def log_file(tmp_path,status='PIPELINE_SUCCEEDED',mode='live'):
    f=tmp_path/'run.jsonl'; uid=str(uuid4()); stamp=datetime.now(timezone.utc).isoformat()
    rows=[dict(timestamp=stamp,run_id=uid,mode=mode,event='PIPELINE_STARTED',pipeline='PL_INSURANCE_MASTER',activity=None),dict(timestamp=stamp,run_id=uid,mode=mode,event='ACTIVITY_SUCCEEDED',pipeline='PL_CUSTOMERS_INGESTION',activity='CopySnapshot',rows_copied=3),dict(timestamp=stamp,run_id=uid,mode=mode,event=status,pipeline='PL_INSURANCE_MASTER',activity=None)]
    f.write_text(''.join(json.dumps(r)+'\n' for r in rows));return f


@pytest.mark.parametrize('end,status',[('PIPELINE_SUCCEEDED','SUCCEEDED'),('PIPELINE_FAILED','FAILED'),('ACTIVITY_STARTED','INCOMPLETE')])
def test_parse_log(tmp_path,end,status):
    h,events=parse_log(log_file(tmp_path,end))
    assert h['status']==status and h['event_count']==3 and len(h['log_sha256'])==64
    assert events[1]['rows_copied']==3 and events[1]['event_no']==2


def test_reject_demo_log(tmp_path):
    with pytest.raises(p.PlatformError): parse_log(log_file(tmp_path,mode='demo'))


def test_audit_idempotence_sqlite(tmp_path):
    # Exercise parameterized audit inserts and replay behavior on SQLite, not SQL Server.
    engine=create_engine('sqlite://')
    f=log_file(tmp_path)
    with engine.begin() as conn:
        conn.exec_driver_sql("ATTACH DATABASE ':memory:' AS audit")
        conn.exec_driver_sql('CREATE TABLE audit.pipeline_runs(run_id TEXT PRIMARY KEY,pipeline_name TEXT,status TEXT,started_at TEXT,ended_at TEXT,log_sha256 TEXT,event_count INT)')
        conn.exec_driver_sql('CREATE TABLE audit.pipeline_events(run_id TEXT,event_no INT,event_at TEXT,event_type TEXT,pipeline_name TEXT,activity_name TEXT,rows_copied INT,PRIMARY KEY(run_id,event_no))')
        assert import_log(conn,f)=='SUCCEEDED'
        assert import_log(conn,f)=='SUCCEEDED'
        assert conn.execute(text('SELECT COUNT(*) FROM audit.pipeline_runs')).scalar_one()==1
        assert conn.execute(text('SELECT COUNT(*) FROM audit.pipeline_events')).scalar_one()==3
        f.write_text(f.read_text()+'\n')
        with pytest.raises(p.PlatformError): import_log(conn,f)
    engine.dispose()


def test_reconciliation_retains_old_keys():
    assert compare_entity([(1,'a')],[(1,'a')],[(1,'a'),(2,'b')],'customers')==(1,2,1)


@pytest.mark.parametrize('source,stage,core',[([(1,'a')],[(1,'b')],[(1,'a')]), ([(1,'a')],[(1,'a')],[(1,'b')]), ([(1,'a'),(1,'a')],[(1,'a')],[(1,'a')])])
def test_reconciliation_detects_errors(source,stage,core):
    with pytest.raises(p.PlatformError): compare_entity(source,stage,core,'customers')


def test_summary_no_join_multiplication():
    core={'customers':[(1,'A','e'),(2,'B','f')],'policies':[(101,1,'H',100)],'claims':[(1,101,25,'APPROVED'),(2,101,15,'PENDING')],'payments':[(3,101,100),(4,101,200)]}
    assert expected_summary(core)==[(1,1,40,300),(2,0,0,0)]


def test_stable_inventory_identifier():
    from insurance_db.inventory import asset_id
    assert asset_id('table','mysql','insurance_source','customer_source')=='table:mysql:insurance_source:insurance_source:customer_source'
    assert asset_id('procedure','sqlserver','dbo','usp_merge_customers')=='procedure:sqlserver:insurance_core:dbo:usp_merge_customers'
