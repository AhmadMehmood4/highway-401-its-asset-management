"""Independent continuous-window metrics for each run of successful event polls."""
from datetime import datetime, timedelta
from statistics import median
from src.analysis.observed import INCIDENT, INTERVAL_MIN, t
from src.synthetic import TORONTO

def locations(db):
    return {(str(feed), str(key)): sec for feed,key,sec in db.execute(
        "SELECT source_feed,external_event_id,section_id FROM traffic_events")}

def compare(old,new):
    return [dict(feed=k[0],event_id=k[1],before=old.get(k) or 'outside',after=new.get(k) or 'outside')
            for k in sorted(set(old)|set(new)) if old.get(k)!=new.get(k)]

def windows(db, events):
    times=[t(x[0]) for x in db.execute("SELECT DISTINCT poll_time_utc FROM ingestion_logs WHERE endpoint='events' AND status IN ('saved','unchanged') ORDER BY poll_time_utc")]
    runs=[]
    for stamp in times:
        if not runs or stamp-runs[-1][-1]>timedelta(minutes=1.5*INTERVAL_MIN):
            runs.append([])
        runs[-1].append(stamp)
    result=[]
    for run in runs:
        a,b=run[0],run[-1]
        selected=[e for e in events if e['event_type']==INCIDENT and e['feed']=='events'
                  and a<t(e['first_seen_utc'])<=b and (not e['start_utc'] or a<t(e['start_utc'])<=b)]
        durations=[e['observed_min'] for e in selected if e['status']=='ended'
                   and e.get('first_missing_utc') and t(e['first_missing_utc'])<=b]
        result.append(dict(start=a.astimezone(TORONTO).isoformat(),end=b.astimezone(TORONTO).isoformat(),
                           hours=round((b-a).total_seconds()/3600,3),polls=len(run),incidents=len(selected),
                           completed=len(durations),median_min=median(durations) if durations else None,
                           ids=', '.join(str(e['event_id']) for e in selected)))
    return result

def sheet(book,data):
    ws=book.sheet('Windows','Continuous observation windows','Toronto local time. Each row is a separate run of event polls. The final row is the current analysis window.', 'd',
                  {1:29,2:29,3:11,4:17,5:14,6:14,7:17,8:38})
    head=book.fmt(bg_color='#17365D',font_color='white',bold=True)
    body=book.fmt(bg_color='#EDF4FA',text_wrap=True,valign='vcenter')
    highlight=book.fmt(bg_color='#DCF2DE',text_wrap=True,valign='vcenter',bold=True)
    ws.write_row(5,1,['Start','End','Hours','Unique times','Incidents','Complete','Median (min)','Included IDs'],head)
    runs=data['summary'].get('continuous_windows',[])
    for i,item in enumerate(runs,6):
        vals=[item[k] for k in ('start','end','hours','polls','incidents','completed','median_min','ids')]
        vals[:2]=[datetime.fromisoformat(v).strftime('%Y-%m-%d %H:%M:%S') for v in vals[:2]]
        if vals[5]<10: vals[6]='Withheld'
        ws.write_row(i,1,vals,highlight if i==len(runs)+5 else body)
        ws.set_row(i,min(390,20+16*(len(vals[-1])//30)))
    for i,line in enumerate([
        'A gap over 7.5 minutes starts a new run. Dashboard totals still cover the entire archive.',
        'Counts exclude first-poll listings and starts outside the run. Missing start times use first appearance.',
        'Complete means the first missing poll also falls within the run. Median listing time is withheld below 10 completed records.',
        'These are 511 classifications. Listing duration does not measure clearance time. See Events for maintenance flags.',
        'Refresh with refresh_all.bat to update this snapshot. See outputs/analysis/location_changes.csv for extent changes.'],8+len(runs)):
        ws.merge_range(i,1,i,8,line,body)
        ws.set_row(i,26)
    ws.freeze_panes(6,1)
