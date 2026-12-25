# Trämli, ESP32 4 MB. No network. Only read flash using Arduino's local esptool.
use strict;
use warnings;
use File::Temp qw(tempdir);
use Digest::SHA qw(sha256_hex);
use Digest::MD5 qw(md5);
use File::Glob qw(bsd_glob);
use Cwd qw(getcwd);
umask 0077;

sub finish { print $_[0], "\n"; exit 0 }
sub read_board {
    my ($tool,$port,$address,$size,$tag)=@_;
    die "range" unless ($address==0x8000 && $size==0xc00) ||
                       ($address==0xe000 && $size==0x2120);
    my $path="$tag.bin";
    my $cmd=($tool =~ m{/esptool_py/4[.]} ? 'read_flash' : 'read-flash');
    my $pid=fork();
    finish('USB-PROCESS') unless defined $pid;
    if (!$pid) {
        open STDOUT, '>', '/dev/null' or exit 1;
        open STDERR, '>&', \*STDOUT or exit 1;
        exec {$tool} $tool,'--chip','esp32','--port',$port,'--baud','115200',
             $cmd,sprintf('0x%x',$address),sprintf('0x%x',$size),$path;
        exit 1;
    }
    my $done=0;
    for (1..750) {
        my $w=waitpid($pid,1);
        if($w==$pid) { $done=1; last }
        finish("USB-$tag") if $w<0;
        select undef,undef,undef,0.1;
    }
    if (!$done) { kill 'TERM',$pid; waitpid($pid,0); finish("TIMEOUT-$tag") }
    finish("USB-$tag") if $? != 0 || !-f $path || -s $path != $size;
    open my $fh,'<:raw',$path or finish('TMP');
    my $data=do {local $/; <$fh>};
    close $fh;
    unlink $path;
    finish("SHORT-$tag") unless length($data)==$size;
    return $data;
}

sub layout_ok {
    my ($t)=@_;
    return 0 unless length($t)==3072;
    my @need=([1,2,0x9000,0x5000,'nvs'],[1,0,0xe000,0x2000,'otadata'],
              [0,16,0x10000,0x1e0000,'app0'],[0,17,0x1f0000,0x1e0000,'app1'],
              [1,130,0x3d0000,0x20000,'spiffs'],[1,3,0x3f0000,0x10000,'coredump']);
    my $data=join '',map {pack('vCCVVa16V',0x50aa,@$_,0)} @need;
    return 0 unless substr($t,0,length($data)) eq $data;
    my $tail=substr($t,length($data));
    if(substr($tail,0,2) eq "\xeb\xeb"){
        return 0 unless substr($tail,0,32) eq "\xeb\xeb".("\xff"x14).md5($data);
        $tail=substr($tail,32);
    }
    return $tail eq ("\xff" x length($tail));
}

# ESP-IDF esp_rom_crc32_le(UINT32_MAX, sequence, 4).
sub ota_crc {
    my $n=shift;
    my $c=0;
    for my $byte (unpack('C*',pack('V',$n))){
        $c ^= $byte;
        for(1..8) { $c=($c>>1) ^ (($c&1) ? 0xedb88320 : 0) }
    }
    return $c ^ 0xffffffff;
}
sub record {
    my ($bank,$d)=@_;
    my ($seq,$state,$crc)=unpack('Vx20VV',$d);
    return "S$bank=EMPTY" if $d eq ("\xff"x32);
    return "S$bank=UNUSED" if !$seq && substr($d,4) eq ("\xff"x28);
    return "S$bank=BAD-SEQ" if !$seq || $seq==0xffffffff;
    return "S$bank=BAD-CRC" if ota_crc($seq)!=$crc;
    my %states=(0=>'NEW',1=>'PENDING',2=>'VALID',3=>'INVALID',4=>'ABORTED',
                4294967295=>'UNDEFINED');
    my $slot=($seq-1)%2;
    my $s=$states{$state} // 'UNKNOWN';
    return "app$slot=$s#$seq";
}
sub describe {
    my ($block)=@_;
    return "SHORT" unless length($block)==0x2120;
    my $app=substr($block,8192);
    my $header=sha256_hex(substr($app,32,256));
    my $id=($app eq ("\xff"x288)) ? 'EMPTY' :
        (substr($app,0,1) ne "\xe9" || substr($app,32,4) ne "\x32\x54\xcd\xab") ? 'BAD-HEADER' :
        $header eq '48a0e43db03938b297634b423974c26120f6eb4ce742666b950253cbd9b6f767' ? 'RC37-1' :
        $header eq '0fc3412ad3e4c505089d8373af0aea57bb8090d68fc6f917fca57cbf149d6a31' ? 'RC35' : 'OTHER';
    return join(' | ',"Tramli USB 1 / app0-HDR=$id",
      record(0,substr($block,0,32)),record(1,substr($block,4096,32)));
}
sub run {
    my $home=$ENV{HOME};
    my $root="$home/Library/Arduino15/packages/esp32/tools/esptool_py";
    my @tools=grep {-x $_ && -f $_} (
       reverse(sort(bsd_glob("$root/5.*/esptool"))),
       reverse(sort(bsd_glob("$root/4.*/esptool"))));
    finish('NO-ESPTOOL') unless @tools;
    my @ports=grep { -c $_ && m{^/dev/cu[.](?:usbserial|usbmodem|wchusbserial|SLAB_USBtoUART|wchusbmodem|USBtoUART|cuusbserial)[-A-Za-z0-9._]*$}i } glob('/dev/cu.*');
    finish('NO-USB') unless @ports;
    finish('MULTIPLE-USB') unless @ports==1;
    my $tmp=tempdir('tramli-XXXXXXXX',TMPDIR=>1,CLEANUP=>1);
    my $cwd=getcwd();
    chdir $tmp or finish('TMP');
    END { chdir '/' }
    my $layout=read_board($tools[0],$ports[0],0x8000,0xc00,'TABLE');
    finish('LAYOUT') unless layout_ok($layout);
    select undef,undef,undef,2.5;
    my $record=read_board($tools[0],$ports[0],0xe000,0x2120,'OTA');
    chdir $cwd or chdir '/';
    finish(describe($record));
}
run();
