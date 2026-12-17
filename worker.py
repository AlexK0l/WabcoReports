"""One resource-limited process per authenticated request. No disk spool."""
import sys
import resource
import re
import json
import base64

def main():
    resource.setrlimit(resource.RLIMIT_AS,(345*1024**2,345*1024**2))
    resource.setrlimit(resource.RLIMIT_CPU,(36,39))
    resource.setrlimit(resource.RLIMIT_FSIZE,(1_000_000,1_000_000))
    from odr import readpdf,InputError,fmt,tons
    import policy
    try:
        header=json.loads(sys.stdin.buffer.readline(16384))
        if header['task']=='preview':
            result=policy.preview(sys.stdin.buffer.read(),header['filename'])
            print(json.dumps(result))
            return
        from report import generate
        current=header['policy']
        r=readpdf(sys.stdin.buffer.read())
        filename=re.sub(r'[^\w.() -]','_',header['filename'])[:100] or 'WABCO.pdf'
        files=r.attachments()
        pdf=generate(r,filename,current,files)
        date='-'.join(reversed(r.date.split('.')))
        name=re.sub(r'[^a-zA-Z0-9_-]','_',f'{r.model or "WABCO"}_ODR_{r.vin}_{date}').strip('_')
        print(json.dumps(dict(name=name,model=r.model,vin=r.vin,date=r.date,
            km=fmt(r.odo),count=len(r.rows),limit=tons(r.limit),base=tons(r.base),
            over=len(r.over) if r.valid else None,steady=len(r.steady) if r.valid else None,
            warnings=r.warnings,raw=r.counter,policy_date=policy.human_date(current),policy_id=current['id'],
            pdf=base64.b64encode(pdf).decode(),csv=base64.b64encode(files['trips.csv']).decode(),
            events=base64.b64encode(files['events.csv']).decode(),
            diagnostics=base64.b64encode(files['diagnostics.csv']).decode())))
    except InputError as exc:
        print(json.dumps({'error':str(exc)}))
    except ValueError as exc:
        if 'layout overflow' not in str(exc):raise
        print(json.dumps({'error':'Слишком много строк для пяти страниц. Выберите более короткий период в ODR.'}))

if __name__=='__main__': main()
