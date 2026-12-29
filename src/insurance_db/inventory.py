"""Extract actual catalog metadata; never export credentials, rows or defaults."""
import json
from datetime import datetime, timezone
from sqlalchemy import inspect, text
from .platform import ROOT, SPECS

SCHEMAS={'mysql':('insurance_source',),'postgresql':('public',),'sqlserver':('dbo','stg','mart','audit')}


def asset_id(kind,dialect,schema,name):
    return f'{kind}:{dialect}:{SPECS[dialect][2]}:{schema}:{name}'


def inventory(engines, output=None):
    assets=[]
    for dialect,engine in engines.items():
        with engine.connect() as conn:
            i=inspect(conn)
            for schema in SCHEMAS[dialect]:
                if schema not in i.get_schema_names(): continue
                for name in sorted(i.get_table_names(schema=schema)):
                    keys=i.get_pk_constraint(name,schema=schema).get('constrained_columns') or []
                    columns=[{'name':c['name'],'type':str(c['type']),'nullable':c['nullable'],'primary_key':c['name'] in keys} for c in i.get_columns(name,schema=schema)]
                    fks=[]
                    for f in i.get_foreign_keys(name,schema=schema):
                        fks.append({'name':f.get('name'),'columns':f['constrained_columns'],'target_id':asset_id('table',dialect,f.get('referred_schema') or schema,f['referred_table']),'target_columns':f['referred_columns']})
                    assets.append({'id':asset_id('table',dialect,schema,name),'kind':'Table','engine':dialect,'schema':schema,'name':name,'columns':columns,'foreign_keys':fks})
                for name in sorted(i.get_view_names(schema=schema)):
                    columns=[{'name':c['name'],'type':str(c['type']),'nullable':c['nullable']} for c in i.get_columns(name,schema=schema)]
                    assets.append({'id':asset_id('view',dialect,schema,name),'kind':'View','engine':dialect,'schema':schema,'name':name,'columns':columns})
            if dialect=='sqlserver':
                for schema,name in conn.execute(text("SELECT s.name,p.name FROM sys.procedures p JOIN sys.schemas s ON p.schema_id=s.schema_id WHERE s.name='dbo' AND p.name LIKE 'usp[_]%' ORDER BY p.name")):
                    assets.append({'id':asset_id('procedure',dialect,schema,name),'kind':'StoredProcedure','engine':dialect,'schema':schema,'name':name})
    target=output or ROOT/'runtime/schema-inventory.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps({'observed_at':datetime.now(timezone.utc).isoformat(),'evidence_kind':'live_database_catalog','assets':assets},indent=2)+'\n')
    print(f'Catalog exported: {len(assets)} assets to {target}')
    return assets
