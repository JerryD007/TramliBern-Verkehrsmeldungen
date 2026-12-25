from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess as sp,os,sys,re,struct,hashlib,zlib
f=Path('Tramli_Start.applescript')
source=f.read_text()
embed=source.split('    set sourceText to "',1)[1].split('"\n    set oldDelimiter',1)[0]
perl=re.sub(r'\\(["\\])',r'\1',embed)
assert not re.search('write[-_]flash|erase[-_]|https?://|/curl|wget|Ioctl|/dev/tty',perl)
if sys.platform=='darwin':
    with TemporaryDirectory() as wd:
        target=Path(wd)/'script.scpt'
        sp.run(['osacompile','-o',target,str(f)],check=True)
        check=Path(wd)/'extract.applescript'
        check.write_text('on run\nreturn my localReader()\nend run\n'+source[source.index('on localReader()'):])
        res=sp.check_output(['osascript',str(check)]).decode()
        assert res.rstrip('\n')==perl.rstrip('\n')
        print('PASS macOS compiled and executed the embedded text extractor only')
if Path('inspector.pl').exists():assert perl==Path('inspector.pl').read_text()
sp.run(['/usr/bin/perl','-c','-e',perl],check=True)
code=perl[:perl.index('sub serial_devices')] + r"""
my $nn=0;
sub serial_devices {
 my $d={'/dev/cu.usbmodem400'=>'8:2'};
 if ($nn++ && $ENV{CASE} ne 'absent'){$d->{'/dev/cu.usbserial9'}=($ENV{CASE} eq 'swap' && $nn>7)?'9:3':'9:1'}
 if ($nn>1 && $ENV{CASE} eq 'multiple'){$d->{'/dev/cu.usbserial10'}='5:2'}
 return $d;
}
""" + perl[perl.index('my $home='):]
code=code.replace("'/usr/bin/osascript'",'"$ENV{HOME}/dialog"').replace('undef,0.25','undef,0.001').replace('undef,0.7','undef,0.001')
entries=[(1,2,0x9000,0x5000,b'nvs'),(1,0,0xe000,0x2000,b'otadata'),(0,16,0x10000,0x1e0000,b'app0'),(0,17,0x1f0000,0x1e0000,b'app1'),(1,130,0x3d0000,0x20000,b'spiffs'),(1,3,0x3f0000,0x10000,b'coredump')]
layout=b''.join(struct.pack('<HBBII16sI',0x50aa,*v,0) for v in entries)
layout=(layout+b'\xeb\xeb'+14*b'\xff'+hashlib.md5(layout).digest()).ljust(3072,b'\xff')
def bank(n,state):
 x=struct.pack('<I',n)
 return (x+b'\xff'*20+struct.pack('<II',state,zlib.crc32(x,0xffffffff))).ljust(4096,b'\xff')
fixture=r"""#!/usr/bin/env python3
import os, pathlib,sys
h=pathlib.Path(os.environ['HOME'])
a=sys.argv[1:]
case=os.environ['CASE']
cmd=a[9].replace('_','-')
assert a[:5]==['--chip','esp32','--port','/dev/cu.usbserial9','--baud']
assert a[5] in ['115200','460800']
assert a[6]=='--before' and a[8]=='--after'
cmd=a[10].replace('_','-')
with (h/'history').open('a') as f:f.write(' '.join(a)+'\n')
print('MAC: 00:00:00:00:00:00')
if case=='busy':print('Resource busy');sys.exit(1)
if case=='sync' and len((h/'history').read_text().splitlines())==1:print('Failed to connect');sys.exit(1)
if cmd=='flash-id':
 print('Detected flash size: '+('8MB' if case=='wrong' else '4MB'));sys.exit(0)
assert cmd=='read-flash' and len(a)==14
off,sz=int(a[11],0),int(a[12],0)
assert (off,sz) in [(0x8000,0xc00),(0xe000,0x3c2000),(0x3f0000,65536)]
if case=='slow' and off==0xe000 and a[5]=='460800':print('timed out');sys.exit(1)
with (h/'virtual').open('rb') as f:
 f.seek(off);pathlib.Path(a[13]).write_bytes(f.read(sz-1 if case=='short' else sz))
"""
real=Path('../../rc38/final/Tramli1_RC38.ino.bin').exists()
def check(case,expected,version='5.1.0'):
 with TemporaryDirectory() as wd:
    h=Path(wd); tool=h/'Library/Arduino15/packages/esp32/tools/esptool_py'/version/'esptool'
    tool.parent.mkdir(parents=True)
    if case!='missing':tool.write_text(fixture);tool.chmod(0o700)
    (h/'dialog').write_text('#!/bin/sh\nexit '+('1' if case=='cancel' else '0')+'\n')
    (h/'dialog').chmod(0o700)
    b=bytearray(b'\xff'*4194304)
    b[0x8000:0x8c00]=layout
    b[0xe000:0x10000]=bank(3,4)+bank(2,2)
    if real and case in ['real1','real2','old37','bad','valid','other']:
        for pos,img in [(0x10000,Path('/mnt/data/Tramli1.ino.bin') if case=='old37' else Path('../../rc38/final/Tramli'+('2' if case=='real2' else '1')+'_RC38.ino.bin')),(0x1f0000,Path('../../work25/rc35.bin'))]:
            data=img.read_bytes()
            b[pos:pos+len(data)]=data
    if case=='bad':b[0x12000]^=1
    if case=='table':b[0x8000]^=1
    if case=='valid':b[0xe000:0xf000]=bank(3,2)
    if case=='other':b[0x3f0000]=12
    (h/'virtual').write_bytes(b)
    r=sp.run(['/usr/bin/perl','-e',code],env={**os.environ,'HOME':wd,'TMPDIR':wd,'CASE':case},capture_output=True,timeout=20)
    log=(h/'history').read_text() if (h/'history').exists() else ''
    assert r.returncode==0 and not r.stderr,(r.stderr,r.stdout)
    line=r.stdout.decode().strip()
    assert line.startswith(expected),(case,line,expected,log)
    assert (h/'virtual').read_bytes()==b and not list(h.glob('Tramli-*'))
    if case in ('absent','multiple','cancel','missing'):assert not log
    if case in ('real1','real2','valid','other','old37','slow','sync','blank'):
       assert 'hard-reset' in log.splitlines()[-1].replace('_','-')
    if 'real' in case:assert '0x3f0000' in log
    if case=='old37':assert '0x3f0000' not in log
    if version.startswith('4'):assert 'read_flash' in log
    print('PASS',case,version,line)
for c,w in [('missing','NO-ESPTOOL'),('absent','PORT'),('multiple','PORT'),('cancel','CANCEL'),('swap','PRE-PORT'),('wrong','PRE-FLASH'),('busy','USB-BUSY'),('table','TABLE'),('short','PRE-SIZE'),('slow','ERASED'),('sync','ERASED'),('blank','ERASED')]:
 check(c,w)
check('blank','ERASED','4.8')
if real:
 for c,w in [('real1','T1-RC38-ABORTED-BOOT35 / NONE'),('real2','T2-RC38-ABORTED-BOOT35 / NONE'),('old37','T1-RC37-ABORTED-BOOT35 / NA'),('bad','BADHASH'),('valid','T1-RC38-VALID-BOOT38'),('other','T1-RC38-ABORTED-BOOT35')]:
    check(c,w)
