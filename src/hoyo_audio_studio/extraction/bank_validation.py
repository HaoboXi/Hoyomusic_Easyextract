"""Audited pure routines from the successful research pipeline; no import side effects."""
import struct
def audit_bank(b):
 assert b[:4]==b'BKHD';parts={};pos=0
 while pos<len(b):
  assert pos+8<=len(b);tag=b[pos:pos+4];n=struct.unpack_from('<I',b,pos+4)[0];assert pos+8+n<=len(b);parts[tag]=(pos+8,b[pos+8:pos+8+n]);pos+=8+n
 assert pos==len(b);hdr=parts[b'BKHD'][1];version,bid,lid=struct.unpack_from('<III',hdr);objs=[];media=[]
 if b'HIRC' in parts:
  h=parts[b'HIRC'][1];count=struct.unpack_from('<I',h)[0];pos=4
  for _ in range(count):
   assert pos+9<=len(h);typ=h[pos];n=struct.unpack_from('<I',h,pos+1)[0];assert n>=4 and pos+5+n<=len(h);oid=struct.unpack_from('<I',h,pos+5)[0];objs.append([oid,typ]);pos+=5+n
  assert pos==len(h)
 if b'DIDX' in parts:
  idx=parts[b'DIDX'][1];base,data=parts[b'DATA'];assert len(idx)%12==0
  for at in range(0,len(idx),12):
   mid,off,n=struct.unpack_from('<III',idx,at);assert off+n<=len(data);media.append((mid,base+off,n))
 return bid,lid,version,objs,media
