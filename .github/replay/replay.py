"""Run only on virtual hardware with mock configuration. No board or user data."""
import sys,os,json,struct,subprocess,binascii,hashlib,functools,operator,ipaddress
from pathlib import Path
qemu=sys.argv[1]
boot=Path("stage2.bin").read_bytes()
part=Path('candidate/partitions.bin').read_bytes()
old=Path('base/TramliBern_RC35.ino.bin').read_bytes()
new=bytearray(Path('candidate/UNPROVISIONED.dat').read_bytes())
assert hashlib.sha256(old).hexdigest()=='664c364fc8be20fe4d70b9e066f888fbcb9748c446a3c59b5796445096e5d036'
assert new[288:].startswith(b"JARO_TRAMLI_RC38_UNPROVISIONED")
assert 0<len(boot)<=0x7000 and len(part)<=0x1000 and len(new)<=0x1e0000
record=bytearray(1024)
struct.pack_into('<8s4sHH',record,0,b'TRAMLI38',ipaddress.IPv4Address('192.0.2.7').packed,451,121)
for i,item in [(16,b'https://example.invalid'),(112,b'{"service":"test"}'),(240,b'0'),(752,b'0')]:
    record[i:i+len(item)]=item
new[288:288+1024]=record
off,cs=24,0xef
for i in range(new[1]):
    size=struct.unpack_from('<I',new,off+4)[0];off+=8
    cs=functools.reduce(operator.xor,new[off:off+size],cs);off+=size
assert (off//16+1)*16==len(new)-32
new[-33]=cs
new[-32:]=hashlib.sha256(new[:-32]).digest()
def select(seq,state):
    num=struct.pack('<I',seq)
    return num+b'\xff'*20+struct.pack('<II',state,binascii.crc32(num,0xffffffff))
def run(case,app0,slot):
    flash=bytearray(b'\xff'*0x400000)
    for offset,item in [(0x1000,boot),(0x8000,part),(0xe000,select(3,0) if not slot else b''),(0xf000,select(2,2)),(0x10000,app0),(0x1f0000,old)]:
        flash[offset:offset+len(item)]=item
    p=Path('virtual-'+case+'.bin');p.write_bytes(flash)
    cmd=[qemu,'-nographic','-machine','esp32','-drive','file='+str(p)+',if=mtd,format=raw','-no-reboot','-monitor','none','-serial','stdio','-nic','none']
    r=subprocess.run(['timeout','-k','3','10']+cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    content=p.read_bytes()
    log=r.stdout.decode('utf-8','replace')
    print('CASE',case, 'exit',r.returncode,'slot states',*[struct.unpack_from('<I',content,loc+24)[0] for loc in [0xe000,0xf000]])
    print(log[:1850],log[-1000:] if len(log)>1850 else '')
    Path(case+'.txt').write_text(log[:16000])
    if r.returncode==1:sys.exit(1)
run('reference',old,True)
run('transition35',old,False)
run('transition38',new,False)
