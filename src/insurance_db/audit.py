"""Import actual Phase 2 live JSONL evidence, never invent pipeline events."""
import hashlib
import json
from datetime import datetime, timezone
from uuid import UUID
from sqlalchemy import text
from .platform import PlatformError

EVENTS={'PIPELINE_STARTED','PIPELINE_SUCCEEDED','PIPELINE_FAILED','ACTIVITY_STARTED','ACTIVITY_SUCCEEDED','ACTIVITY_FAILED','ACTIVITY_SKIPPED'}
MASTER='PL_INSURANCE_MASTER'


def parse_log(path):
    raw=path.read_bytes()
    try:
        records=[json.loads(line) for line in raw.splitlines() if line.strip()]
        first,last=records[0],records[-1]
        run_id=str(UUID(first['run_id']))
        if first['event']!='PIPELINE_STARTED' or first['pipeline']!=MASTER or first.get('activity') is not None:
            raise ValueError
        events=[]
        for no,r in enumerate(records,1):
            if r['run_id']!=run_id or r['mode']!='live' or r['event'] not in EVENTS:
                raise ValueError
            stamp=datetime.fromisoformat(r['timestamp'])
            if stamp.tzinfo is None: raise ValueError
            stamp=stamp.astimezone(timezone.utc).replace(tzinfo=None)
            name,activity=r['pipeline'],r.get('activity')
            if not isinstance(name,str) or not name or len(name)>128 or (activity is not None and (not isinstance(activity,str) or len(activity)>128)):
                raise ValueError
            count=r.get('rows_copied')
            if count is not None and (type(count) is not int or count<0 or r['event']!='ACTIVITY_SUCCEEDED'):
                raise ValueError
            events.append(dict(run_id=run_id,event_no=no,event_at=stamp,event_type=r['event'],pipeline_name=name,activity_name=activity,rows_copied=count))
        if any(b['event_at']<a['event_at'] for a,b in zip(events,events[1:])):
            raise ValueError
        status='INCOMPLETE'
        if last['pipeline']==MASTER and last.get('activity') is None and last['event'] in ('PIPELINE_SUCCEEDED','PIPELINE_FAILED'):
            status=last['event'].removeprefix('PIPELINE_')
        header=dict(run_id=run_id,pipeline_name=MASTER,status=status,started_at=events[0]['event_at'],ended_at=events[-1]['event_at'],log_sha256=hashlib.sha256(raw).hexdigest(),event_count=len(events))
        return header,events
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError):
        raise PlatformError('Invalid audit log: expected a Phase 2 live master run with consistent IDs, UTC timestamps and event fields.') from None


def import_log(conn,path):
    header,events=parse_log(path)
    existing=conn.execute(text('SELECT log_sha256 FROM audit.pipeline_runs WHERE run_id=:run_id'),{'run_id':header['run_id']}).scalar_one_or_none()
    if existing is not None:
        if existing.strip()!=header['log_sha256']:
            raise PlatformError('Run ID already imported with different log content.')
        return header['status']
    conn.execute(text('INSERT INTO audit.pipeline_runs(run_id,pipeline_name,status,started_at,ended_at,log_sha256,event_count) VALUES (:run_id,:pipeline_name,:status,:started_at,:ended_at,:log_sha256,:event_count)'),header)
    conn.execute(text('INSERT INTO audit.pipeline_events(run_id,event_no,event_at,event_type,pipeline_name,activity_name,rows_copied) VALUES (:run_id,:event_no,:event_at,:event_type,:pipeline_name,:activity_name,:rows_copied)'),events)
    print(f"Audit imported: {header['run_id']} ({header['status']}, {len(events)} events)")
    return header['status']
