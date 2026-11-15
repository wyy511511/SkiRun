# Minimal stdlib .xlsx reader: prints every sheet as rows (values; formulas shown if present). Usage: python3 -I read_xlsx.py FILE [out.json]
import zipfile, re, sys, json, xml.etree.ElementTree as ET
NS={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
z=zipfile.ZipFile(sys.argv[1])
ss=[]
if 'xl/sharedStrings.xml' in z.namelist():
    for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si',NS):
        ss.append(''.join(t.text or '' for t in si.iter('{%s}t'%NS['m'])))
wb=ET.fromstring(z.read('xl/workbook.xml'))
rels={r.get('Id'):r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
def col2n(c):
    n=0
    for ch in c: n=n*26+ord(ch)-64
    return n
out={}
for sh in wb.find('m:sheets',NS):
    name=sh.get('name'); target='xl/'+rels[sh.get('{%s}id'%NS['r'])].lstrip('/').replace('xl/','')
    root=ET.fromstring(z.read(target)); rows=[]
    for row in root.iter('{%s}row'%NS['m']):
        vals={}
        for c in row.findall('m:c',NS):
            ref=c.get('r'); col=col2n(re.match(r'[A-Z]+',ref).group()); t=c.get('t')
            v=c.find('m:v',NS); f=c.find('m:f',NS); isv=c.find('m:is',NS)
            if t=='s' and v is not None: val=ss[int(v.text)]
            elif t=='inlineStr' and isv is not None: val=''.join(x.text or '' for x in isv.iter('{%s}t'%NS['m']))
            elif v is not None:
                try: val=float(v.text); val=int(val) if val.is_integer() else val
                except: val=v.text
            else: val=None
            if f is not None: val={'v':val,'f':f.text}
            vals[col]=val
        if vals:
            mx=max(vals); rows.append([vals.get(i) for i in range(1,mx+1)])
    out[name]=rows
    print(f"=== sheet '{name}': {len(rows)} rows ===")
    for r in rows: print(r)
merged=[m.get('ref') for m in root.iter('{%s}mergeCell'%NS['m'])]
if merged: print("merged cells:",merged)
print("docProps/core:", re.sub(r'<[^>]+>',' | ',z.read('docProps/core.xml').decode())[:400])
if len(sys.argv)>2: json.dump(out,open(sys.argv[2],'w'),indent=1,default=str)
