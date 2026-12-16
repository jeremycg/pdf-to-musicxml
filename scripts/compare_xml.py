#!/usr/bin/env python3
"""Compare partwise MusicXML/MXL with exact rational time; report, never merge."""
import argparse, collections, json, zipfile, xml.etree.ElementTree as ET
from fractions import Fraction as F
from pathlib import Path

def load(path):
 if zipfile.is_zipfile(path):
  with zipfile.ZipFile(path) as z:
   c=ET.fromstring(z.read('META-INF/container.xml'))
   r=next(e for e in c.iter() if e.tag.rsplit('}',1)[-1]=='rootfile')
   root=ET.fromstring(z.read(r.attrib['full-path']))
 else:root=ET.parse(path).getroot()
 for e in root.iter():e.tag=e.tag.rsplit('}',1)[-1]
 if root.tag!='score-partwise':raise ValueError('Only score-partwise MusicXML supported')
 return root

def read(root, *, include_grace=False):
 bars={};issues=[];warnings=[]
 for pi,part in enumerate(root.findall('part'),1):
  div=1;meter={};staves=1
  for mi,m in enumerate(part.findall('measure'),1):
   k=(pi,mi);num=m.get('number',str(mi)); pos=F(0);last=None; events=[]; coverage=collections.defaultdict(list)
   for e in m:
    if e.tag=='attributes':
     div=int(e.findtext('divisions',str(div)));staves=int(e.findtext('staves',str(staves)))
     for t in e.findall('time'):
      if t.find('senza-misura') is not None: expected=None
      else:expected=sum((F(sum(map(int,b.text.split('+')))*4,int(bt.text)) for b,bt in zip(t.findall('beats'),t.findall('beat-type'))),F(0)) or None
      meter[t.get('number','all')]=expected
    if e.tag in ('backup','forward'):
     d=F(e.findtext('duration','0'))/div
     if e.tag=='forward' and e.find('staff') is not None:coverage[e.findtext('staff')].append((pos,pos+d))
     pos+=d if e.tag=='forward' else -d
     last=None
     if pos<0:issues.append([pi,num,'negative cursor',str(pos)])
    if e.tag!='note':continue
    grace=e.find('grace') is not None
    if grace and not include_grace:continue
    staff=e.findtext('staff','1');voice=e.findtext('voice','1');d=F(e.findtext('duration','0'))/div;chord=e.find('chord') is not None
    if chord and last is None:issues.append([pi,num,'orphan chord']);t=pos
    else:t=last if chord else pos
    if not chord:last=t;pos+=d
    pitch=e.find('pitch');p=None if pitch is None else (pitch.findtext('step'),str(F(pitch.findtext('alter','0'))),pitch.findtext('octave'))
    if grace:
     events.append((staff,t,F(0),p,e))
     continue
    if d<=0:issues.append([pi,num,'nonpositive duration',staff,voice])
    coverage[staff].append((t,t+d));events.append((staff,t,d,p,e))
   for s in map(str,range(1,staves+1)):
    exp=meter.get(s,meter.get('all')); seg=sorted(coverage[s]);end=max((b for a,b in seg),default=F(0)); cursor=F(0); gaps=[]
    for a,b in seg:
     if a>cursor:gaps.append((str(cursor),str(a)))
     cursor=max(cursor,b)
    # Pickup or implicit measures can legitimately be short; report separately.
    if exp is not None and end!=exp:
     target=warnings if m.get('implicit')=='yes' or (mi==1 and end<exp) else issues
     target.append([pi,num,'staff duration',s,str(end),str(exp)])
    if gaps:warnings.append([pi,num,'staff gaps (check explicit/implicit rests)',s,gaps])
   bars[k]=(num,events)
 return bars,issues,warnings

def counter(events,fields):return collections.Counter(tuple(e[i] for i in fields) for e in events if e[3] is not None)
def stats(root,bars,issues,warnings):
 return {'parts':len(root.findall('part')),'measures':len(bars),'pitched_notes':sum(e[3] is not None for _,v in bars.values() for e in v),'marks':{k:len(root.findall('.//'+k)) for k in ('tie','slur','tuplet','time-modification','wedge','fermata','repeat','dynamics','accent','tenuto','staccato','metronome','words','beam')},'duration_issues':issues,'warnings':warnings}
def compare(a,b):
 report={};common=a.keys()&b.keys()
 for name,fields in [('pitch',(0,3)),('onset_pitch',(0,1,3)),('onset_duration_pitch',(0,1,2,3))]:
  diff=[];match=0;na=nb=0
  for k in sorted(common):
   u=counter(a[k][1],fields);v=counter(b[k][1],fields);na+=sum(u.values());nb+=sum(v.values());match+=sum((u&v).values())
   if u!=v:diff.append({'part':k[0],'ordinal':k[1],'measure_a':a[k][0],'measure_b':b[k][0],'a_only':[(str(x),n) for x,n in (u-v).items()],'b_only':[(str(x),n) for x,n in (v-u).items()]})
  report[name]={'equal_measures':len(common)-len(diff),'common_note_events':match,'a_events':na,'b_events':nb,'differences':diff}
 report['unmatched_measures']={'a':sorted(a.keys()-b.keys()),'b':sorted(b.keys()-a.keys())};return report
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('primary');p.add_argument('secondary',nargs='?');p.add_argument('--out');args=p.parse_args();A=load(args.primary);a,ai,aw=read(A);r={'primary':stats(A,a,ai,aw)}
 if args.secondary:
  B=load(args.secondary);b,bi,bw=read(B);r.update(secondary=stats(B,b,bi,bw),comparison=compare(a,b))
 s=json.dumps(r,indent=2);Path(args.out).write_text(s,encoding='utf-8') if args.out else print(s)
