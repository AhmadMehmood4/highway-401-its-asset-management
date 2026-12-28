"""Presentation pass for the Highway 401 workbook. Preserve native Excel XML extensions."""
from pathlib import Path
import os, io, tempfile, warnings, math
from zipfile import ZipFile, ZIP_DEFLATED
from xml.dom.minidom import parseString
from datetime import datetime
import openpyxl, xlsxwriter
from openpyxl.utils.datetime import to_excel
from openpyxl.utils import get_column_letter as col

intro={
'Home':'Highway 401  |  Highway 400 to Highway 404 / Don Valley Parkway  |  Toronto, Ontario  |  15.951 km',
'Dashboard':'Corridor performance and asset planning  |  Full collection period  |  See Windows for uninterrupted periods.',
'Corridor':'Nine highway sections link MTO traffic volumes to Ontario 511 event listings and camera locations.',
'Assets':'Ontario 511 camera locations and published view status. The Assumptions sheet defines the scoring thresholds and inspection intervals.',
'Risk':'The criticality score estimates the impact of losing coverage. Failure likelihood requires inspection or fault history.',
'Maintenance':'Proposed 24-month inspection plan. Each camera receives a baseline visit in month 1 and subsequent visits based on criticality.',
'Events':'Each Ontario 511 identifier appears once. All times are local to Toronto. Duration measures how long a listing remained visible.',
'Roadwork':'A value of 1 indicates that the work intersects the section. Check the schedule status before interpreting a listing as active work.',
'Road Conditions':'Latest available Ontario 511 road conditions for Highway 401. Reporting areas may extend beyond the study corridor.',
'Data Quality':'Collection coverage, data completeness and classification checks. Review flagged records before interpreting corridor results.',
'Technology':'Weighted comparison on a scale from 1 (least favourable) to 5 (most favourable). Blue indicates source evidence and orange indicates engineering judgement.',
'Tech Evidence':'Bracketed IDs refer to the Sources sheet. The Technology sheet compares the baseline ranking with a second set of criterion weights.',
'Schedule':'Conceptual implementation schedule. Start and finish dates use the planned start date, task dependencies and working-day calendar.',
'Conceptual':'Planning scenario only. Technology selections follow the weighted rankings. Detector spacing determines the estimated station count.',
'Assumptions':'Named parameters and study assumptions. Blue text on a yellow background identifies editable inputs.',
'Dictionary':'Table fields, units, data classifications and definitions for this workbook.',
'Sources':'Source register  |  S identifies project references. T identifies technology references. Review period: December 2026.',
'Data Cameras':'Highway 401 camera inventory from the latest Ontario 511 snapshot. The Assets sheet covers cameras within the study corridor.',
'Data Polls':'Request log by feed. Unchanged responses confirm the previous data. Interruptions can also occur when no request is recorded.',
'Data Active':'Incident and roadwork listings at each successful event poll. Scheduled work may appear before its start date.',
'Windows':'Each row represents a continuous sequence of successful polls in Toronto local time. Green highlights the latest sequence.'}

def timeline(s):
    runs=[]
    for i in range(7,s.max_row+1):
        dt=s.cell(i,2).value
        if not isinstance(dt,datetime):continue
        x=to_excel(dt)
        if not runs or x-runs[-1][-1][1]>7.50001/1440:runs.append([])
        runs[-1].append((i,x,s.cell(i,3).value,s.cell(i,4).value))
    if not runs:return None
    buf=io.BytesIO()
    with xlsxwriter.Workbook(buf,{'in_memory':True}) as b:
        sh=b.add_worksheet('Data Active')
        ch=b.add_chart({'type':'scatter','subtype':'straight'})
        # Use separate series per run so no segment bridges an outage.
        for k,run in enumerate(runs):
            for j,name,color in [(3,'Roadwork','#285496'),(2,'Incidents','#B6332A')]:
                a,z=run[0][0],run[-1][0]
                ch.add_series(dict(name=name,categories=['Data Active',a-1,1,z-1,1],values=['Data Active',a-1,j,z-1,j],
                    categories_data=[r[1] for r in run],values_data=[r[j] for r in run],
                    line={'color':color,'width':1.6},marker={'type':'none'} if len(run)>1 else {'type':'circle','size':4,'fill':{'color':color}}))
        left,right=runs[0][0][1],runs[-1][-1][1]
        step=next((x/24 for x in [1,2,3,4,6,8,12,24,48,72,96,168,336] if x/24>=(right-left)/5),max(1,math.ceil((right-left)/5)))
        ch.set_title({'name':'Ontario 511 listings by poll','name_font':{'color':'#17365D','size':11}})
        ch.set_x_axis({'min':math.floor(left/step)*step,'max':max(math.ceil(right/step)*step,left+step),'major_unit':step,'num_format':'dd mmm hh:mm','num_font':{'size':7,'rotation':-40},'major_gridlines':{'visible':False},'label_position':'low','crossing':'min'})
        ch.set_y_axis({'min':0,'name':'Listings','name_font':{'size':8},'num_font':{'size':8},'major_gridlines':{'visible':True,'line':{'color':'#DAE2EB'}}})
        ch.set_legend({'position':'bottom','delete_series':list(range(2,2*len(runs))),'font':{'size':8}})
        ch.set_chartarea({'border':{'none':True}})
        sh.insert_chart('A1',ch)
    with ZipFile(buf) as zz:return zz.read('xl/charts/chart1.xml')

def polish(path):
    path=Path(path)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore',UserWarning)
        wb=openpyxl.load_workbook(path,data_only=True)
    with ZipFile(path) as z: data={p:z.read(p) for p in z.namelist()}
    def tags(n,k):return n.getElementsByTagName(k)
    def xml(d):return d.toxml(encoding='UTF-8')
    styles=parseString(data['xl/styles.xml'])
    xfs=tags(styles,'cellXfs')[0]
    lookup={}
    def wrap(c):
        idx=int(c.getAttribute('s') or 0)
        if idx not in lookup:
            xf=tags(xfs,'xf')[idx].cloneNode(True)
            al=tags(xf,'alignment')
            a=al[0] if al else xf.insertBefore(styles.createElement('alignment'),xf.firstChild)
            a.setAttribute('wrapText','1');a.setAttribute('vertical','center')
            if a.hasAttribute('shrinkToFit'):a.removeAttribute('shrinkToFit')
            xf.setAttribute('applyAlignment','1')
            lookup[idx]=len(tags(xfs,'xf'))
            xfs.appendChild(xf);xfs.setAttribute('count',str(lookup[idx]+1))
        c.setAttribute('s',str(lookup[idx]))
    for i,s in enumerate(wb,1):
        n=s.title
        key='xl/worksheets/sheet%d.xml'%i
        d=parseString(data[key])
        rows={int(r.getAttribute('r')):r for r in tags(d,'row')}
        cells={c.getAttribute('r'):c for c in tags(d,'c')}
        def add(node,kind,val):
            el=d.createElement(kind);node.appendChild(el);el.appendChild(d.createTextNode(str(val)));return el
        def put(ref,value,style=None,formula=None):
            c=cells.get(ref)
            if c is None:
                num=int(ref[1:])
                if num not in rows:
                    row=d.createElement('row');row.setAttribute('r',str(num))
                    tags(d,'sheetData')[0].insertBefore(row,rows[min(k for k in rows if k>num)])
                    rows[num]=row
                row=rows[num];c=d.createElement('c');c.setAttribute('r',ref)
                row.insertBefore(c,next((q for q in tags(row,'c') if q.getAttribute('r')[0]>ref[0]),None))
                cells[ref]=c
            if style:c.setAttribute('s',cells[style].getAttribute('s') or '0')
            while c.firstChild:c.removeChild(c.firstChild)
            if formula:
                c.setAttribute('t','str' if isinstance(value,str) else 'n')
                add(c,'f',formula)
                if value is not None:add(c,'v',value)
            else:
                c.setAttribute('t','inlineStr');el=d.createElement('is');c.appendChild(el);add(el,'t',value)
        def height(r,v):
            if r in rows:
                row=rows[r];row.setAttribute('ht',str(max(float(row.getAttribute('ht') or 0),v)));row.setAttribute('customHeight','1')
        def width(k,v):
            for elem in tags(d,'col'):
                if int(elem.getAttribute('min'))==k:elem.setAttribute('width',str(v));elem.setAttribute('customWidth','1')
        put('B3',intro[n]);put('B4','INDEPENDENT ENGINEERING STUDY   |   CONCEPTUAL ONLY   |   NO MTO ENDORSEMENT OR APPROVAL')
        view=tags(d,'sheetView')[0]
        view.setAttribute('zoomScale','85' if n in ['Dashboard','Assets','Schedule','Events','Data Quality','Corridor','Maintenance'] else '95')
        ps=tags(d,'pageSetup')[0]
        ps.setAttribute('paperSize','8' if n in ['Schedule','Assets','Maintenance','Corridor','Events','Roadwork','Data Quality','Data Cameras'] else '9')
        ps.setAttribute('fitToWidth','1');ps.setAttribute('fitToHeight','1' if n in ['Home','Dashboard','Risk','Technology','Schedule','Conceptual','Maintenance','Corridor'] else '0')
        for ft in tags(d,'oddFooter'):
            if ft.firstChild:ft.firstChild.nodeValue='&L&8Highway 401  |  ITS study    Ahmad Mehmood&C&8&A&R&8&P / &N'
        if n=='Home':
            put('B6','This study evaluates camera coverage, inspection priorities and proposed field devices along Highway 401 in Toronto. It combines Ontario 511 listings with MTO traffic volumes and technical references. Start with Dashboard for corridor results, Windows for continuous observations and Data Quality for limitations.')
            height(6,55)
            put('C24','Camera criticality, risk inputs and outage scenarios')
            put('C31','Detection and communication options under alternative weights')
            put('B8','Collection period');put('B9','Workbook build')
            put('B45','1. Save your inputs and close Excel. The collector can continue running.')
            put('B46',r'2. In PowerShell, open the project folder and run .\refresh_all.bat')
            put('B47','3. The refresh rebuilds this workbook from a snapshot and carries forward supported inputs. Keep a separate copy of manual edits.')
            put('B48','4. Reopen the workbook and check the collection period, continuous windows and data quality flags.')
        if n=='Dashboard':
            put('B29','The timeline leaves gaps where polling stopped. Section totals can include the same listing more than once. Camera criticality estimates the impact of lost coverage. See Windows and Data Quality for limits.')
            height(29,79)
            put('K7','Roadwork within dates');put('K9','Schedule overlaps period')
            put('N11','Top-ranked detection');put('Q11','Top-ranked communications')
            put('N13','Weighted comparison');put('Q13','Weighted comparison')
        if n=='Data Quality':
            put('F33','Events can start and end between successful requests.')
            put('F38','Confirm camera status before scheduling field work.')
            put('F39','Where direction is unknown, coverage combines both carriageways.')
            put('F42','A reference point may omit sections crossed by the event.')
            put('D53','Assign boundary cameras to the section ending at the interchange under rule A28.')
            put('D54','Apply rule A29 to each published event line and count each qualifying section once.')
            put('D55','Exclude the record under the extent rule. The line overlaps only 0.21 km of the corridor.')
            put('D56','Retain the published record and flag the date conflict.')
            put('D57','Keep the published classification and flag the description.')
            put('D58','Compare the planned dates with the collection period under rule A30.')
            put('B15','Study target (hours)');put('B16','Elapsed share of 7-day target')
            end=6+sum(isinstance(r[3],(int,float)) for r in list(wb['Windows'].values)[6:])
            if end>6:
                hrs=wb['Windows']['D%d'%end].value
                for r,label,val,expr,sty in [(17,'Latest continuous run (hours)',hrs,"'Windows'!D%d"%end,'C10'),(18,'Continuous share of 7-day target',min(1,hrs/168),'MIN(1,C17/Target_Hours)','C16')]:
                    put('B'+str(r),label,'B10');put('C'+str(r),val,sty,expr);height(r,19)
            put('B36','Elapsed hours');put('D36','At least 168 hours');put('F36','Gaps and holiday travel limit comparisons across weekdays and weekends.')
            put('B38','Cameras with no enabled views');put('B40','Estimated corridor length (km)')
            put('F34','Missed polls may leave some events unobserved.')
            put('B46','Incident sample size');put('F46','Rates also require an uninterrupted observation period.')
            put('B49','Validation log  |  Selected cases')
            put('F41','Straight segments between reference points can underestimate road length.')
            put('F43','An advance notice may precede the scheduled work.')
            put('F44','Check for an extension or a reporting delay.')
            put('F45','The analysis retains the published Ontario 511 classification.')
            put('B19','Distinct event poll times','B10')
            put('B20','Coverage by distinct timestamp','B10')
            unique=len(set(r[1] for r in list(wb['Data Polls'].values)[6:] if r[2]=='events' and r[3] in ('saved','unchanged')))
            put('C19',unique,'C12',"SUM('Windows'!E7:E%d)"%max(7,end))
            exp=s['C11'].value
            put('C20',min(1,unique/exp) if exp else None,'C13','IFERROR(MIN(1,C19/C11),0)')
            height(19,19);height(20,19)
            put('B50','These examples document earlier checks. Use the table above for current counts and the Events sheet for individual flags.')
            put('B57','Maintenance description in an incident record')
            flags=[str(r[1]) for r in list(wb['Events'].values)[25:] if r[20]]
            put('F57','Flagged Ontario 511 IDs in this snapshot: '+(', '.join(flags[:8]) if flags else 'none')+'. Filter Type check on Events for the full list.')
            put('B57','Incident descriptions mentioning maintenance')
            put('F58','Some closures appeared before the scheduled start. Use the schedule status on Events to distinguish advance notices from work within the observation period.')
            for r in range(33,47):
                for k in 'BDF':wrap(cells[k+str(r)])
                height(r,33)
            for r in range(53,59):height(r,87)
        if n=='Windows':
            put('G6','Completed');width(9,47)
            for ref,c in cells.items():
                if ref.startswith('B') and str(s[ref].value).startswith('Complete means'):
                    put(ref,'Completed listings disappeared within the same run. The median requires at least 10 completed listings in that run.')
        if n=='Assets':
            for elem in tags(d,'col'):
                if elem.getAttribute('min')=='37' and elem.getAttribute('max')=='39':elem.setAttribute('hidden','1')
            put('B6','Ontario 511 supplies location and view status. Section assignment, spacing, criticality and risk are study estimates. Use the outage input to test coverage loss. Physical condition requires inspection.')
        if n=='Events':
            put('B6','Corridor event counts')
            put('G12','Duration sample');put('G11','Mean listing duration (min)')
            put('G14','Listing duration runs from first appearance to the midpoint between the last listing and the first confirmed absence. It cannot establish roadway clearance time.')
            put('G16','Filter Type check to review maintenance descriptions. Counts retain Ontario 511 classifications. Duration summaries exclude listings affected by gaps.')
            for r in [14,16]:height(r,64)
            a=s['L8'].value or 0;limit=wb['Assumptions']['D40'].value or 10
            orig=tags(cells['L11'],'f')[0].firstChild.nodeValue
            put('L11',s['L11'].value if a>=limit else 'Withheld',formula='IF(L8<Min_Durations,"Withheld",'+orig+')')
            put('L12','Eligible' if a>=limit else 'Limited',formula='IF(L8<Min_Durations,"Limited","Eligible")')
            width(4,23)
        if n=='Risk':
            put('B35','Matrix colours use thresholds of 8 and 15. The Assets sheet applies the adjustable thresholds in Assumptions.')
            put('B26','Criticality sets the consequence band. A likelihood score of 3 is a placeholder where fault history is unavailable.')
            put('B36','The matrix reflects the likelihood inputs on Assets. Review those inputs when inspection records become available.')
        if n=='Assumptions':
            put('C71','Listing duration uses the midpoint between last appearance and first absence for completed events. It does not establish clearance time.')
            put('C59','The study uses 2024 winter average daily traffic as a proxy for exposure. Actual holiday volumes may differ.')
            put('C40','Minimum sample for the mean listing duration on Events')
        if n=='Conceptual':put('B6','The available unit costs (T05–T08) refer to the United States in 2020. A local estimate would require current Ontario prices and site-specific quantities.')
        if n=='Maintenance':
            put('B6','The inspection scope follows FHWA guidance (S17). Intervals are planning assumptions. The study excludes labour and cost estimates because local unit rates were unavailable.')
        if n=='Schedule':
            put('BL22','Enter applicable holidays to update working dates.')
            put('D49','Red = critical path   |   Blue = available float   |   Grey = phase   |   Black = milestone. Rebuild the schedule after changing task durations or dependencies.')
        for r in range(6,s.max_row+1):
            v=str(s['B'+str(r)].value)
            if n=='Road Conditions' and v.startswith('A single snapshot'):put('B'+str(r),'Conditions describe the most recent report only. Assessing winter trends requires observations from multiple dates and locations.')
            if n=='Roadwork' and 'Nightly Moving' in v:put('B'+str(r),'Linear work zones may extend into the corridor even when the reference point lies outside it. Each intersected section counts the listing once.')
            if n=='Corridor' and v.startswith('How to read'):put('B'+str(r),'A listing can span several sections. Use Dashboard for the unique corridor total. Exposure rates require the minimum incident count and an uninterrupted record. MTO section lengths and camera-based distances use different geometry.')
        for table in s.tables.values():
            from openpyxl.utils.cell import range_boundaries
            l,h,u,e=range_boundaries(table.ref)
            if n in ('Data Polls','Data Active','Data Cameras'):continue
            for r in range(h,e+1):
                for j in range(l,u+1):
                    cell=s.cell(r,j);v=cell.value
                    if cell.coordinate not in cells or not isinstance(v,str) or len(v)<5:continue
                    space=next((q.width for q in s.column_dimensions.values() if q.min<=j<=q.max),10)
                    if len(v)>space*.87:
                        wrap(cells[cell.coordinate])
                        height(r,min(285,15*math.ceil(len(v)/max(5,space*.8))+6))
        data[key]=xml(d)
    data['xl/styles.xml']=xml(styles)
    for key,raw in list(data.items()):
        if key.startswith('xl/charts/chart') and key.endswith('.xml'):
            if b'Events listed in each poll' in raw:
                data[key]=timeline(wb['Data Active']) or raw
            elif b'Camera criticality along' in raw:
                data[key]=raw.replace(b'Camera criticality along the corridor (west to east)',b'Camera criticality by location').replace(b'<c:plotVisOnly val="1"/>',b'<c:plotVisOnly val="0"/>')
    data['docProps/core.xml']=data['docProps/core.xml'].replace(b'Ahmad (student)',b'Ahmad Mehmood').replace(b' (student portfolio project)',b'')
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        out=Path(tmp)/path.name
        with ZipFile(out,'w',ZIP_DEFLATED) as z:
            for key,value in data.items():z.writestr(key,value)
        with ZipFile(out) as z:assert z.testzip() is None
        os.replace(out,path)
