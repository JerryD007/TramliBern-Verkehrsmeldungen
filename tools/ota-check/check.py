import binascii, hashlib, json, os, pathlib, re, subprocess as sp, sys, struct, tempfile, shutil
P=pathlib.Path
src=P(__file__).resolve().parent
script=src/'reader.pl'
reader=script.read_text()
table=b''.join(struct.pack('<HBBII16sI',0x50aa,*v,0) for v in [
 (1,2,0x9000,0x5000,b'nvs'),(1,0,0xe000,0x2000,b'otadata'),
 (0,16,0x10000,0x1e0000,b'app0'),(0,17,0x1f0000,0x1e0000,b'app1'),
 (1,130,0x3d0000,0x20000,b'spiffs'),(1,3,0x3f0000,0x10000,b'coredump')])
valid=(table+b'\xeb\xeb'+14*b'\xff'+hashlib.md5(table).digest()).ljust(3072,b'\xff')
def bank(seq,state):
    seq=struct.pack('<I',seq)
    return (seq+b'\xff'*20+struct.pack('<II',state,binascii.crc32(seq,0xffffffff))).ljust(4096,b'\xff')
fake=b'\xe9'+b'\0'*31+bytes.fromhex('3254cdab')+bytes(252)
with tempfile.TemporaryDirectory() as td:
    temp=P(td).resolve()
    scriptfile=temp/'USB.applescript'
    sp.run([sys.executable,src/'make.py',scriptfile],check=True)
    lines=re.findall(r'^    set sourceText to sourceText & (.*) & linefeed$',scriptfile.read_text(),re.M)
    assert ''.join(json.loads(x)+'\n' for x in lines)==reader
    if sys.platform=='darwin':
        sp.run(['osacompile','-o',temp/'USB.scpt',scriptfile],check=True)
        check=temp/'extract.applescript'
        check.write_text('return my usbSource()\n\non usbSource()'+scriptfile.read_text().split('on usbSource()')[1])
        raw=sp.check_output(['osascript',check]).decode()
        assert raw.rstrip()==reader.rstrip(),repr(raw[:200])
        print('AppleScript compiled on Mac, payload round trip OK')
    assert sp.check_output(['/usr/bin/perl','-e',reader],env={**os.environ,'HOME':td}).strip()==b'NO-ESPTOOL'
    root=temp/'Library/Arduino15/packages/esp32/tools/esptool_py'
    exe=root/'5.1.0/esptool'
    exe.parent.mkdir(parents=True)
    exe.write_text("""#!/bin/sh
set -eu
[ "$1 $2 $3 $4 $5 $6" = "--chip esp32 --port /dev/cu.usbserial1 --baud 115200" ]
[ "$7" = "$METHOD" ]
echo "$8 $9" >> "$HOME/calls"
case "$8 $9" in
  '0x8000 0xc00') cp "$HOME/t" "$10th" ;;
  '0xe000 0x2120') cp "$HOME/d" "$10th" ;;
  *) exit 1 ;;
esac
""".replace('$10th', '$'+'{10}'))
    exe.chmod(0o700)
    port='/dev/cu.usbserial1'
    other='/dev/cu.usbmodem2101'
    first=['0x8000 0xc00']
    calls=first+['0xe000 0x2120']
    def invoke(stages,argv,tab=valid,data=bytes(8480),method='read-flash'):
        # Fake only OS enumeration and character-device stat. Do not open a real USB port.
        mock=r'''my @stages=split /~/,$ENV{PORT_TEST},-1;
sub serial_devices {
    my %nodes;
    my $step= @stages>1 ? shift @stages : $stages[0];
    for my $pair (split /;/,$step) {
        my ($p,$num)=split /=/,$pair;
        $nodes{$p}=$num if valid_path($p);
    }
    return \%nodes;
}
'''
        code=(reader[:reader.index('sub serial_devices')] + mock + reader[reader.index('sub encode_nodes'):]).replace('undef,2.5','undef,0.01').replace('undef,0.25','undef,0.001')
        (temp/'t').write_bytes(tab)
        (temp/'d').write_bytes(data)
        (temp/'calls').write_text('')
        result=sp.run(['/usr/bin/perl','-e',code,'--',*argv],capture_output=True,env={**os.environ,'HOME':td,'TMPDIR':td,'METHOD':method,'PORT_TEST':stages},timeout=15)
        assert not result.returncode and not result.stderr, result
        assert not list(temp.glob('tramli-*')), 'unremoved temp files'
        return result.stdout.decode().strip(),(temp/'calls').read_text().splitlines()
    prev=other+'=30:69'
    new=port+'=42:78'
    both=prev+';'+new
    base='LIST;'+prev
    found='LIST;'+new
    def run(ports,tab,data,method='read-flash'):
        return invoke(both,['read',base,found,ports],tab,data,method)
    assert invoke('/dev/cu.Bluetooth=45:9',['before'])==('LIST',[])
    assert invoke(prev,['before'])==(base,[])
    assert invoke(prev,['find',base])==('NO-NEW-USB',[])
    assert invoke(both,['find',base])==(found+'\n'+port,[])
    assert invoke(prev+'~'+prev+'~'+both,['find',base])==(found+'\n'+port,[])
    assert invoke(new,['find','LIST'])==(found+'\n'+port,[])
    assert invoke(prev+';/dev/cu.SLAB_USBtoUART=30:13',['find',base])==('NO-NEW-USB',[])
    assert invoke(both+';/dev/cu.wchusbserial1=42:7',['find',base])==(found+'\n'+port,[])
    assert invoke(new,['find',base])==('PORT-CHANGED',[])
    multi=both+';/dev/cu.wchusbserial5=43:3'
    two=found+';/dev/cu.wchusbserial5=43:3'
    assert invoke(multi,['find',base])==(two+'\n'+port+'\n/dev/cu.wchusbserial5',[])
    assert invoke(multi,['read',base,two,other])==('PORT-CHANGED',[])
    assert invoke(multi,['read',base,two,port])[1]==calls
    assert invoke(both,['read',base,found,'/dev/cu.Bluetooth'])==('PORT-CHANGED',[])
    assert invoke(both,['read',base,found,other])==('PORT-CHANGED',[])
    assert invoke(both+'~'+prev,['read',base,found,port])==('PORT-CHANGED',[])
    assert invoke(both+'~'+both+'~'+both.replace('42:78','42:79'),['read',base,found,port])==('PORT-CHANGED',first)
    assert invoke(both+'~'+both+'~'+both.replace('42:78','41:78'),['read',base,found,port])==('PORT-CHANGED',first)
    assert invoke(both+'~'+both+'~'+prev,['read',base,found,port])==('PORT-CHANGED',first)
    assert invoke(both+'~'+both+'~'+both,['read',base,found,port])[1]==calls
    print('PASS hotplug, baseline exclusion, aliases, delayed device, choice and reconnect guards')
    assert run(port,bytes(3072),b'')==('LAYOUT',first)
    assert run(port,valid[:210]+bytes(2862),b'')==('LAYOUT',first)
    assert run(port,valid[:50],b'')==('USB-TABLE',first)
    assert run(port,valid,bytes(5))==('USB-OTA',calls)
    def check(d,expected,m='read-flash'):
        s,b=run(port,valid,d,m)
        assert b==calls and s.endswith(expected), (s,b,expected)
        print('PASS',s)
    for i,tag in enumerate(['NEW','PENDING','VALID','INVALID','ABORTED','UNKNOWN']):
        check(bank(3,i)+bank(2,2)+fake,'app0-HDR=OTHER | app0='+tag+'#3 | app1=VALID#2')
    check(bytes(32)+bytes(4064)+bank(2,0xffffffff)+b'\xff'*288,'app0-HDR=EMPTY | S0=BAD-SEQ | app1=UNDEFINED#2')
    check(b'\xff'*4096+bank(2,2)[:28]+bytes(4068)+bytes(288),'app0-HDR=BAD-HEADER | S0=EMPTY | S1=BAD-CRC')
    factory=bytes.fromhex("01000000"+"ff"*24+"9a984347").ljust(4096,b'\xff')+bytes(4)+b'\xff'*4092
    check(factory+fake,'app0-HDR=OTHER | app0=UNDEFINED#1 | S1=UNUSED')
    if len(sys.argv)>1:
        for filename,label in zip(sys.argv[1:],['RC37-1','RC35']):
            check(bank(3,4)+bank(2,2)+P(filename).read_bytes()[:288],'app0-HDR='+label+' | app0=ABORTED#3 | app1=VALID#2')
    fallback=root/'4.8.1/esptool'
    fallback.parent.mkdir()
    exe.rename(fallback)
    check(bank(1,3)+bank(2,2)+fake,'app0-HDR=OTHER | app0=INVALID#1 | app1=VALID#2','read_flash')
    print('PASS port filtering, table, sizes, v4 + v5 CLI simulation, cleanup')
