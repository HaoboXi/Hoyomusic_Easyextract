"""Audited pure routines from the successful research pipeline; no import side effects."""
def varint(b,pos):
 v=0
 for i in range(10):
  if pos>=len(b):raise ValueError('truncated varint')
  x=b[pos];pos+=1;v|=(x&127)<<(7*i)
  if x<128:return v,pos
 raise ValueError('varint too long')

def wire(b,base=0,depth=0):
 out=[];pos=0
 while pos<len(b):
  start=pos;key,pos=varint(b,pos);f,w=key>>3,key&7
  if f==0:raise ValueError('zero field')
  r=dict(field=f,wire_type=w,offset=base+start)
  if w==0:r['value'],pos=varint(b,pos)
  elif w in [1,5]:
   n=8 if w==1 else 4
   if pos+n>len(b):raise ValueError('truncated fixed')
   r['hex']=b[pos:pos+n].hex();pos+=n
  elif w==2:
   n,pos=varint(b,pos)
   if pos+n>len(b):raise ValueError('truncated bytes')
   x=b[pos:pos+n];r['length']=n;r['data_offset']=base+pos;r['hex']=x.hex()
   try:
    s=x.decode('utf8')
    if s and all(c.isprintable() for c in s):r['text']=s
   except UnicodeDecodeError:pass
   if depth<8 and x and 'text' not in r:
    try:r['fields']=wire(x,base+pos,depth+1)
    except ValueError:pass
   pos+=n
  else:raise ValueError(f'unsupported wire type {w}')
  r['end_offset']=base+pos;out.append(r)
 return out
