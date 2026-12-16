#!/usr/bin/env python3
"""Inspect embedded fonts and graphical objects; no OCR or network calls."""
import argparse, collections, json
import fitz
p=argparse.ArgumentParser();p.add_argument('pdf');a=p.parse_args()
with fitz.open(a.pdf) as doc:
 for i,page in enumerate(doc,1):
  traces=page.get_texttrace(); fonts=collections.Counter(); glyphs=collections.defaultdict(collections.Counter)
  for span in traces:
   font=span['font']; fonts[font]+=len(span['chars'])
   for c in span['chars']:glyphs[font][chr(c[0])]+=1
  print(json.dumps({'page':i,'fonts':fonts,'glyphs':{f:dict(g.most_common(45)) for f,g in glyphs.items()},'drawings':len(page.get_drawings()),'images':len(page.get_images())},ensure_ascii=False))
