"""Cross-engine data verification without trusting row counts alone."""
from collections import defaultdict
from sqlalchemy import Table, MetaData, select, text
from .platform import CONTRACT, PlatformError, check_contract


def dataset_rows(conn,d):
    t=Table(d['table'],MetaData(),schema=d['schema'],autoload_with=conn)
    return [tuple(r) for r in conn.execute(select(*(t.c[c] for c in d['columns'])))]


def keymap(rows,label):
    out={}
    for row in rows:
        if row[0] is None or row[0] in out:
            raise PlatformError(f'{label}: missing or duplicate key')
        out[row[0]]=tuple(row)
    return out


def compare_entity(source,stage,core,label):
    a,b,c=(keymap(x,label) for x in (source,stage,core))
    if a!=b:
        raise PlatformError(f'{label}: source and staging rows differ')
    if any(c.get(k)!=v for k,v in b.items()):
        raise PlatformError(f'{label}: staging rows missing or different in core')
    return len(a),len(c),len(c.keys()-a.keys())


def expected_summary(core):
    policy_customer={p[0]:p[1] for p in core['policies']}
    totals={c[0]:[0,0,0] for c in core['customers']}
    try:
        for p in core['policies']: totals[p[1]][0]+=1
        for cl in core['claims']: totals[policy_customer[cl[1]]][1]+=cl[2]
        for pm in core['payments']: totals[policy_customer[pm[1]]][2]+=pm[2]
    except KeyError:
        raise PlatformError('Broken core customer/policy reference') from None
    return sorted((k,*v) for k,v in totals.items())


def verify(engines, expect_fixture=False):
    data={}
    for dialect,e in engines.items():
        with e.connect() as conn:
            check_contract(conn,dialect)
            for name,d in CONTRACT['datasets'].items():
                if d['engine']==dialect: data[name]=dataset_rows(conn,d)
    for dialect, views in {'mysql':('v_customer_directory','v_payment_by_policy'),'postgresql':('public.v_policy_directory','public.v_claim_by_policy')}.items():
        with engines[dialect].connect() as conn:
            for view in views:
                n=conn.execute(text(f'SELECT COUNT(*) FROM {view}')).scalar_one()
                print(f'{dialect}.{view}: {n} rows')
    core={}
    for entity,names in CONTRACT['entities'].items():
        source,stage,target=[data[names[k]] for k in ('source','stage','core')]
        n,total,retained=compare_entity(source,stage,target,entity)
        core[entity]=target
        print(f'{entity}: {n} source/stage rows verified; {total} core; {retained} retained historical keys')
    summary=expected_summary(core)
    if sorted(data['DS_MART_CUSTOMER_SUMMARY'])!=summary:
        raise PlatformError('Customer mart does not equal independently computed core totals.')
    with engines['sqlserver'].connect() as conn:
        holders=conn.execute(text('SELECT policy_id,customer_id,holder_role FROM dbo.policy_holders')).all()
        transactions=conn.execute(text('SELECT transaction_id,payment_id,transaction_type,amount_cents FROM dbo.transactions')).all()
        if sorted(tuple(r) for r in holders)!=sorted((p[0],p[1],'PRIMARY') for p in core['policies']):
            raise PlatformError('Policy holders do not match core policies; run refresh.')
        if sorted(tuple(r) for r in transactions)!=sorted((p[0],p[0],'PAYMENT',p[2]) for p in core['payments']):
            raise PlatformError('Transactions do not match core payments; run refresh.')
        for view in ('mart.v_customer_portfolio','mart.v_policy_financials','audit.v_pipeline_run_summary'):
            n=conn.execute(text(f'SELECT COUNT(*) FROM {view}')).scalar_one()
            print(f'{view}: {n} rows')
        bad_runs=conn.execute(text('SELECT COUNT(*) FROM audit.pipeline_runs r WHERE r.event_count<>(SELECT COUNT(*) FROM audit.pipeline_events e WHERE e.run_id=r.run_id)')).scalar_one()
        if bad_runs:
            raise PlatformError('Audit run/event counts disagree.')
        if expect_fixture:
            addresses=conn.execute(text("SELECT COUNT(*) FROM dbo.customer_addresses WHERE customer_id IN (1,2,3) AND address_type='HOME'")).scalar_one()
            if addresses!=3 or summary!=[(1,2,25000,320000),(2,1,15000,80000),(3,0,0,0)]:
                raise PlatformError('Fixture expectation differs; use verify without --expect-fixture for modified data.')
    for row in summary: print('Customer summary:',row)
    print('LIVE RECONCILIATION PASSED')
