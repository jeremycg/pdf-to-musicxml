import fitz, collections, math, json
import argparse
p=argparse.ArgumentParser();p.add_argument('pdf');p.add_argument('events_json');args=p.parse_args()
D=fitz.open(args.pdf)
M=[]
for pn,p in enumerate(D):
 chars=[(chr(c[0]),*c[2],s['font']) for s in p.get_texttrace() if 'Helsinki' in s['font'] for c in s['chars']]
 ds=p.get_drawings(); lines=[(d['rect'],d) for d in ds if len(d['items'])==1 and d['items'][0][0]=='l'];
 systems=sorted([ (y,x) for ch,x,y,f in chars if ch=='&'])
 for sy,(clefy,clefx) in enumerate(systems):
  by=min([y for ch,x,y,f in chars if ch=='?' and y>clefy]); # treble clef baseline G4, bass F3
  top=clefy-14.4564; bottom=by+14.4564
  bars=sorted(set(round(r.x0,2) for r,d in lines if r.width<.1 and abs(r.y0-top)<.4 and abs(r.y1-bottom)<.4))
  # close double bars merged; select rightmost
  bb=[]
  for b in bars:
   if bb and b-bb[-1]<8:bb[-1]=b
   else:bb.append(b)
  bars=bb
  if len(bars)!=4 and not (pn==10 and sy==3): print('BARS',pn+1,sy,bars)
  for a,b in zip(bars,bars[1:]):
   mm={'n':len(M)+1,'page':pn+1,'sys':sy,'a':a,'b':b,'hands':[],'clefs':[clefy,by]}
   for hi,cy in enumerate([clefy,by]):
    low=top-32 if hi==0 else (clefy+by)/2; high=(clefy+by)/2 if hi==0 else bottom+32
    cs=[(ch,x,y,f) for ch,x,y,f in chars if a<x<b and low<y<high]
    stems=[r for r,d in lines if r.width<.1 and 9<r.height<45 and a<r.x0<b and low-5<r.y0<high and low<r.y1<high+5]
    beams=[d for d in ds if d['type']=='f' and len(d['items'])==4 and all(z[0]=='l' for z in d['items']) and d['rect'].width>3 and a-1<d['rect'].x0<b and low-10<d['rect'].y0<high+10]
    events={}
    for ch,x,y,f in cs:
     if ch not in 'œ˙‰≈Œ∑':continue
     if ch in 'œ˙':
      # stem closest, including chords displaced by seconds. stem touches note or passes chord
      opts=[]
      for r in stems:
       dx=min(abs(r.x0-x-.31),abs(r.x0-x-5.89))
       if dx<1.0 and r.y0-2<y<r.y1+2:opts.append((dx,r))
      r=min(opts,key=lambda z:z[0])[1] if opts else None
      key=('s',round(r.x0,2)) if r else ('x',round(x,1))
     else:r=None;key=('r',round(x,1))
     e=events.setdefault(key,{'x':x,'notes':[],'stem':list(r) if r else None,'glyph':ch})
     e['notes'].append([x,y,round((cy-y)/2.4094)]);e['x']=min(x,e['x'])
    ev=sorted(events.values(),key=lambda z:z['x'])
    for e in ev:
     x=e['x']; ns=e['notes']; r=e['stem'];ch=e['glyph'];
     if ch in 'œ˙':
      e['dots']=int(any(c=='™' and any(7<xx-nx<15 and abs(yy-ny)<4 for nx,ny,_ in ns) for c,xx,yy,f in cs))
      nbeam=0;flag=0
      if r:
       sx,y0,_,y1=r
       up=abs(sx-(x+5.89))<1 or (abs(sx-x-.31)>1 and abs(y0-min(n[1] for n in ns))>abs(y1-max(n[1] for n in ns)))
       end=y0 if up else y1
       for bd in beams:
        rr=bd['rect'];
        if rr.x0-.5<=sx<=rr.x1+.5:
         pts=[v[1] for v in bd['items']]; left=[v.y for v in pts if abs(v.x-rr.x0)<.3];right=[v.y for v in pts if abs(v.x-rr.x1)<.3]
         if left and right:
          yy=(sum(left)/len(left))+(sum(right)/len(right)-sum(left)/len(left))*(sx-rr.x0)/rr.width
          if abs(yy-end)<9 and ((up and yy>=end-2) or (not up and yy<=end+2)):nbeam+=1
       for c,xx,yy,f in cs:
        if c in 'jJr' and abs(xx-sx)<1 and abs(yy-end)<8:flag=max(flag,2 if c=='r' else 1)
      e['beam']=nbeam;e['flag']=flag
      dur=8 if ch=='˙' else 4/(2**max(nbeam,flag));e['dur']=dur*(1.5 if e['dots'] else 1)
     else:e['dur']={'‰':2,'≈':1,'Œ':4,'∑':12}[ch]; e['dots']=int(ch=='Œ' and any(c=='™' and abs(xx-x)<15 and abs(yy-ns[0][1])<6 for c,xx,yy,f in cs));e['dur']*=1.5 if e['dots'] else 1
    # tuplets find closest pair to numeral center, using avg x positions; nominal eighths -> 3 sixteenth units
    for c,x,y,f in cs:
     if c!='2' or 'Text' not in f:continue
     opts=[(abs((e['x']+ee['x'])/2+2-x),i) for i,(e,ee) in enumerate(zip(ev,ev[1:])) if e['dur']==2 and ee['dur']==2]
     if opts:
      dist,i=min(opts)
      if dist<20:ev[i]['tuplet']='start';ev[i+1]['tuplet']='stop';ev[i]['dur']=ev[i+1]['dur']=3
    mm['hands'].append(ev)
   M.append(mm)
for m in M:
 sums=[sum(e['dur'] for e in h) for h in m['hands']]
 if sums!=[12,12]:
  print(m['n'],m['page'],sums, ' / '.join(' '.join(str(e['dur'])+('t' if 'tuplet' in e else '')+e['glyph']+'('+','.join(str(n[2]) for n in e['notes'])+')' for e in h) for h in m['hands']))
print('measures',len(M))
json.dump(M,open(args.events_json,'w'))
