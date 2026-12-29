"""Local-only connections, schema compatibility and versioned migrations."""
from pathlib import Path
import hashlib
import json
import re
from dotenv import dotenv_values
from sqlalchemy import create_engine, inspect, text, Integer, String
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
SPECS = {
    'mysql': ('MYSQL_URL','mysql+pymysql','insurance_source',3306),
    'postgresql': ('POSTGRES_URL','postgresql+psycopg','insurance_partner',5432),
    'sqlserver': ('SQLSERVER_URL','mssql+pyodbc','insurance_core',1433),
}
CONTRACT = json.loads((ROOT/'contracts/phase2-tables.json').read_text())
PROCEDURES = json.loads((ROOT/'contracts/phase2-procedures.json').read_text())

class PlatformError(Exception):
    """Safe error messages, with no credentials or query parameter values."""


def load_urls(env_file):
    if not env_file.is_file():
        raise PlatformError('Configuration file not found. Configure Phase 2 .env first.')
    values = dotenv_values(env_file, interpolate=False)
    urls = {}
    for name,(key,driver,database,port) in SPECS.items():
        try:
            url = make_url(values.get(key) or '')
            if (url.drivername != driver or url.database != database or
                url.host not in ('localhost','127.0.0.1','::1') or
                url.port != port or not url.username or not url.password or
                url.password == 'REPLACE_ME' or url.password.startswith('YOUR_')):
                raise ValueError
            # Disallow driver-level host/DSN overrides: the loopback check must be meaningful.
            if name != 'sqlserver' and url.query:
                raise ValueError
            if name == 'sqlserver' and (set(url.query)-{'driver','Encrypt','TrustServerCertificate','encrypt','trustservercertificate'} or
                url.query.get('driver') != 'ODBC Driver 18 for SQL Server' or
                any(not isinstance(v,str) or v.lower() not in ('yes','no','true','false') for k,v in url.query.items() if k!='driver')):
                raise ValueError
            urls[name] = url
        except Exception:
            raise PlatformError(f'{key}: expected {driver}, loopback port {port}, database {database}, configured credentials and approved driver settings.') from None
    return urls


def engine_for(url):
    kwargs = {'timeout': 5} if url.drivername == 'mssql+pyodbc' else {'connect_timeout':5}
    return create_engine(url, hide_parameters=True, pool_pre_ping=True, connect_args=kwargs)


def split_batches(sql, dialect):
    # Controlled repository files only. Source SQL contains no semicolons in string literals.
    if dialect == 'sqlserver':
        chunks = re.split(r'^\s*GO[ \t]*$', sql, flags=re.I|re.M)
    else:
        chunks = sql.split(';')
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def execute_file(conn, dialect, path):
    for i, batch in enumerate(split_batches(path.read_text(),dialect),1):
        try:
            conn.exec_driver_sql(batch)
        except Exception as exc:
            raise PlatformError(f'{dialect}/{path.name}, batch {i} failed ({type(exc).__name__}). Check schema/data and local DB logs; do not delete databases.') from None


def expected_tables(dialect):
    return [d for d in CONTRACT['datasets'].values() if d['engine']==dialect]


def existing_keys(conn, dialect):
    inspector = inspect(conn)
    schemas = {d['schema'] for d in expected_tables(dialect)}
    # Use inspector's schema names to avoid requesting non-existent SQL schemas.
    found = set(inspector.get_schema_names())
    return {(s,t) for s in schemas & found for t in inspector.get_table_names(schema=s)}


def check_contract(conn, dialect):
    inspector = inspect(conn)
    found = existing_keys(conn,dialect)
    for d in expected_tables(dialect):
        schema, table = d['schema'], d['table']
        if (schema,table) not in found:
            raise PlatformError(f'{dialect}: missing table {schema}.{table}.')
        cols = {c['name']:c for c in inspector.get_columns(table,schema=schema)}
        for col in d['columns']:
            expected = Integer if d['types'][col]=='int' else String
            if col not in cols or not isinstance(cols[col]['type'],expected):
                raise PlatformError(f'{dialect}: incompatible column {schema}.{table}.{col}.')
        # Copy/merge SQL assumes non-null keys in sources and core, not staging.
        if schema != 'stg':
            keys = inspector.get_pk_constraint(table,schema=schema).get('constrained_columns') or []
            if keys != [d['key']]:
                raise PlatformError(f'{dialect}: unexpected primary key on {schema}.{table}.')
            if any(cols[c]['nullable'] for c in d['columns']):
                raise PlatformError(f'{dialect}: unexpected nullable contract column in {schema}.{table}.')


def baseline_state(conn, dialect):
    found = existing_keys(conn,dialect)
    expected = {(d['schema'],d['table']) for d in expected_tables(dialect)}
    present = expected & found
    if present == expected:
        check_contract(conn,dialect)
        return 'adopted'
    if present or found:
        raise PlatformError(f'{dialect}: partial or unexpected schema. Migration stopped; inspect existing tables before proceeding.')
    return 'applied'


def create_core(url):
    engine = engine_for(url.set(database='master'))
    try:
        with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            exists = conn.execute(text("SELECT COUNT(*) FROM sys.databases WHERE name=N'insurance_core'")).scalar_one()
            if not exists:
                conn.exec_driver_sql('CREATE DATABASE insurance_core;')
                print('Created insurance_core')
            else:
                print('insurance_core already exists; unchanged')
    finally:
        engine.dispose()


def migrate_sources(engine, dialect):
    folder = ROOT/'sql'/dialect
    with engine.begin() as conn:
        state = baseline_state(conn,dialect)
        if state == 'applied':
            execute_file(conn,dialect,folder/'001_baseline.sql')
        check_contract(conn,dialect)
        execute_file(conn,dialect,folder/'002_views.sql')
    print(f'{dialect}: baseline {state}; views installed')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize_procedure(sql):
    # Ignore CREATE/ALTER spelling and whitespace outside no literal formatting changes
    # are expected for the exact Phase 2 artifact. Conservative: reject differences.
    sql = re.sub(r'^\s*(?:CREATE\s+OR\s+ALTER|CREATE|ALTER)\s+PROCEDURE', 'CREATE PROCEDURE', sql, flags=re.I)
    return re.sub(r'\s+',' ',sql).strip()


def check_procedures(conn):
    expected = {}
    for batch in split_batches((ROOT/'sql/sqlserver/001_baseline.sql').read_text(),'sqlserver'):
        m = re.match(r'CREATE OR ALTER PROCEDURE\s+(dbo\.usp_\w+)',batch,re.I)
        if m:
            expected[m.group(1)] = normalize_procedure(batch)
    rows = conn.execute(text("SELECT s.name+'.'+p.name AS name,m.definition FROM sys.procedures p JOIN sys.schemas s ON p.schema_id=s.schema_id JOIN sys.sql_modules m ON p.object_id=m.object_id WHERE s.name='dbo'"))
    actual = {r[0]:normalize_procedure(r[1] or '') for r in rows}
    if set(expected)!=set(PROCEDURES) or any(actual.get(k)!=v for k,v in expected.items()):
        raise PlatformError('SQL procedure definitions differ from Phase 2 baseline; inspect before migration (no automatic replacement).')


def migrate_core(engine):
    folder=ROOT/'sql/sqlserver'
    with engine.begin() as conn:
        exists=conn.execute(text("SELECT CASE WHEN OBJECT_ID(N'dbo.schema_migrations',N'U') IS NULL THEN 0 ELSE 1 END")).scalar_one()
        history = dict(conn.execute(text('SELECT version_id,checksum FROM dbo.schema_migrations')).all()) if exists else {}
        paths = [folder/'001_baseline.sql',folder/'002_enterprise.sql']
        if set(history)-{p.stem for p in paths} or (paths[1].stem in history and paths[0].stem not in history):
            raise PlatformError('Unexpected migration history; stopped.')
        for path in paths:
            if path.stem in history and history[path.stem].strip()!=digest(path):
                raise PlatformError(f'Migration checksum mismatch: {path.name}')
        if paths[0].stem not in history:
            state=baseline_state(conn,'sqlserver')
            if state=='applied':
                execute_file(conn,'sqlserver',paths[0])
            check_contract(conn,'sqlserver')
            check_procedures(conn)
            execute_file(conn,'sqlserver',folder/'migration_history.sql')
            conn.execute(text('INSERT INTO dbo.schema_migrations(version_id,checksum,install_mode) VALUES (:v,:c,:m)'),{'v':paths[0].stem,'c':digest(paths[0]),'m':state})
            print(f'SQL baseline {state}')
        else:
            check_contract(conn,'sqlserver')
            check_procedures(conn)
        if paths[1].stem not in history:
            execute_file(conn,'sqlserver',paths[1])
            conn.execute(text('INSERT INTO dbo.schema_migrations(version_id,checksum,install_mode) VALUES (:v,:c,:m)'),{'v':paths[1].stem,'c':digest(paths[1]),'m':'applied'})
            print('SQL enterprise migration applied')
        else:
            print('SQL enterprise migration already applied')
    print('SQL schema ready')


def verify_sibling(repo):
    try:
        for name, data in [('tables',CONTRACT),('procedures',PROCEDURES)]:
            if json.loads((repo/'contracts'/f'{name}.json').read_text()) != data:
                raise ValueError
    except Exception:
        raise PlatformError('Phase 2 sibling contracts do not match the archived v1 baseline. Stop and reconcile versions.') from None
