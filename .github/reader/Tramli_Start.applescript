-- Trämli • Záznam posledního startu. Jen čtení. Žádná instalace, síť ani zápis do flash.
-- Spusť s odpojeným Trämli. Připoj ho až na výzvu. Kód v dialogu lze zkopírovat.
on run
    set helperText to my localReader()
    try
        with timeout of 1800 seconds
            set answerText to do shell script ("/usr/bin/caffeinate -i /usr/bin/perl -e " & quoted form of helperText)
        end timeout
        set resultCode to last paragraph of answerText
    on error errMsg number errNo
        set resultCode to "MAC-" & (errNo as text)
    end try
    if resultCode is "CANCEL" then return
    set userHint to my resultHint(resultCode)
    set myText to userHint & return & return & resultCode & return & return & "Do chatu stačí vložit tento krátký kód. Soubory z desky zůstávají soukromé."
    set choiceBox to display dialog myText buttons {"Zavřít", "Kopírovat kód"} default button "Kopírovat kód" with title "Trämli • Výsledek bez zápisu"
    if (button returned of choiceBox) is "Kopírovat kód" then set the clipboard to resultCode
    return resultCode
end run

on resultHint(msg)
    if msg starts with "T1-RC38-" or msg starts with "T2-RC38-" then
        if msg contains "-S1-" then return "RC38 je v prvním oddílu. Obsah druhého oddílu se liší od očekávané RC35. Nic nenahrávej."
        if msg contains "-ABORTED-" then return "Na desce je celá RC38. Záznam pro její oddíl označuje nepotvrzený start. Opakované nahrání teď nepomůže."
        if msg contains "-INVALID-" then return "Na desce je celá RC38. Oddíl je označený jako neplatný. Znovu nenahrávej."
        if msg contains "-VALID-BOOT38" then return "RC38 je uložená a označená jako platná pro start. Nový přenos není potřeba."
        return "RC38 je na desce kompletní. Záznam o volbě startu je v kódu níže."
    end if
    if msg starts with "T1-RC37-" or msg starts with "T2-RC37-" then return "V prvním oddílu je stále RC37. RC38 v tomto oddílu nezůstala uložená."
    if msg starts with "BADHASH-" or msg starts with "NOHEADER-" or msg starts with "ERASED-" then return "V prvním oddílu není platný úplný obraz. Spuštěnou verzi nemaž."
    if msg is "NO-ESPTOOL" then return "Na tomto Macu chybí esptool pro ESP32 z Arduino IDE."
    if msg is "PORT" then return "Nepodařilo se jednoznačně určit nově připojený USB port. Žádný port jsem neotevřel."
    if msg is "TABLE" then return "Rozložení paměti se liší od Trämli. Další čtení jsem zastavil."
    if msg starts with "USB-" or msg starts with "PRE-" or msg starts with "MAC-" then return "Čtení skončilo chybou. Jestli displej zůstal tmavý, po ukončení čtení ho odpoj a znovu zapni."
    return "Kód shrnuje obsah oddílů a volbu startu. Do flash se nezapisovalo."
end resultHint

on localReader()
    set sourceText to "use strict;
use warnings;
use File::Temp qw(tempdir);
use File::Glob qw(bsd_glob);
use Digest::SHA qw(sha256_hex);
use Digest::MD5 qw(md5);
umask 0077;
sub finish {print \"$_[0]\\n\";exit 0}
sub layout_ok {
    my ($t)=@_;
    return 0 unless length($t)==3072;
    my @need=([1,2,0x9000,0x5000,'nvs'],[1,0,0xe000,0x2000,'otadata'],
              [0,16,0x10000,0x1e0000,'app0'],[0,17,0x1f0000,0x1e0000,'app1'],
              [1,130,0x3d0000,0x20000,'spiffs'],[1,3,0x3f0000,0x10000,'coredump']);
    my $data=join '',map {pack('vCCVVa16V',0x50aa,@$_,0)} @need;
    return 0 unless substr($t,0,length($data)) eq $data;
    my $tail=substr($t,length($data));
    if(substr($tail,0,2) eq \"\\xeb\\xeb\"){
        return 0 unless substr($tail,0,32) eq \"\\xeb\\xeb\".(\"\\xff\"x14).md5($data);
        $tail=substr($tail,32);
    }
    return $tail eq (\"\\xff\" x length($tail));
}

sub valid_path {
    return $_[0] =~ m{\\A/dev/cu[.](?:usbserial|usbmodem|wchusbserial|SLAB_USBtoUART|wchusbmodem|USBtoUART|cuusbserial|ch34[0-9]serial|CP210)[-A-Za-z0-9._]*\\z}i;
}
sub serial_devices {
    my %nodes;
    for my $path (glob('/dev/cu.*')) {
        next unless valid_path($path);
        my @s=stat($path);
        next unless @s && -c _;
        $nodes{$path}=\"$s[6]:$s[1]\";
    }
    return \\%nodes;
}
my $home=$ENV{HOME};
my $root=\"$home/Library/Arduino15/packages/esp32/tools/esptool_py\";
my ($tool)=grep {-x $_ && -f $_} (reverse(sort(bsd_glob(\"$root/5.*/esptool\"))),reverse(sort(bsd_glob(\"$root/4.*/esptool\"))));
finish(\"NO-ESPTOOL\") unless $tool;
my $v4=($tool =~ m{/esptool_py/4[.]});
my $temp=tempdir('Tramli-XXXXXXXX',TMPDIR=>1,CLEANUP=>1);
chdir $temp or finish('TEMP');
END {chdir '/'}
my ($port,$sig,$mac,$id,$phase) = ('','','',0,'PRE');
sub getfile {
    my ($path)=@_;
    open my $fh,'<:raw',$path or finish(\"$phase-FILE\");
    my $d=do {local $/;<$fh>}; close $fh;
    return $d;
}
sub dialog {
    my ($msg,$button)=@_;
    # Only fixed labels and validated digits reach these local prompts.
    my $source='display dialog \"'.$msg.'\" buttons {\"Zrušit\",\"'.$button.'\"} default button \"'.$button.'\" cancel button \"Zrušit\" with title \"Trämli • RC38\"';
    system('/usr/bin/osascript','-e',$source)==0 or finish('CANCEL');
}
sub select_port {
    my $old=serial_devices();
    dialog('Připoj teď pouze Trämli 1 datovým kabelem a zvol Přečíst. Ostatní zařízení nech tak, jak jsou. Displej se při čtení restartuje a může na několik minut zhasnout. Neodpojuj kabel. Čtení nezmění firmware ani nastavení.','Přečíst');
    my ($last,$n)=('',0);
    for (1..48) {
        select undef,undef,undef,0.25;
        my $now=serial_devices();
        for my $p (keys %$old){finish('PORT') if ($now->{$p}//'') ne $old->{$p}}
        my @p=grep {!exists $old->{$_}} keys %$now;
        finish('PORT') if @p>1;
        if(!@p){$last='';$n=0;next}
        my $key=$p[0].'='.$now->{$p[0]};
        $n=$key eq $last ? $n+1:1;$last=$key;
        if($n>=5){ $port=$p[0]; $sig=$now->{$port};return }
    }
    finish('PORT');
}
my ($in_loader,$manual,$helped,$busy_helped)=(0,0,0,0);
my $baud=115200;
sub explain {
    my ($s)=@_;
    return 'BUSY' if $s =~ /resource busy|device busy|port is busy|temporarily unavailable|exclusive lock|errno (?:16|35)\\b/i;
    return 'ACCESS' if $s =~ /permission denied|operation not permitted|errno (?:1|13)\\b|access is denied/i;
    return 'CHIP' if $s =~ /wrong --chip|unexpected chip|not ESP32\\b|not an? ESP32\\b|wrong chip argument|chip is ESP32[-_]/i;
    return 'TOOL' if $s =~ /bad cpu type|bad interpreter|exec format|library not loaded|dyld|no module named|modulenotfound|usage:|no such option|invalid choice|invalid value for|not a valid|exec failed|failed to load python/i;
    return 'PORT' if $s =~ /no such file|device disconnected|could not open port|device not configured|port not found/i;
    return 'FLASH' if $s =~ /flash encryption|secure boot|failed to communicate with the flash|unsupported flash/i;
    return 'SYNC' if $s =~ /failed to connect|no serial data|wrong boot mode|download mode|sync failed|invalid head of packet|waiting for packet header|failed to sync|no sync reply/i;
    return 'LINK' if $s =~ /timed out|timeout|stopped responding|packet content|transfer interrupted|corrupt|stream stopped|serial (?:exception|error)|read failed|input.output error/i;
    return 'EXIT';
}
sub detail {finish('USB-'.$_[3]);}
sub invoke {
    my ($before,$after,$cmd,@args)=@_;
    finish(\"$phase-PORT\") unless (serial_devices()->{$port}//'') eq $sig && valid_path($port);
    if($v4){tr/-/_/ for ($before,$cmd,$after)}
    unlink 'read.bin' if $cmd=~/^read[-_]flash$/;
    unlink 'esplog';
    my $pid=fork();finish(\"$phase-FORK\") unless defined $pid;
    if(!$pid){
        open STDOUT,'>','esplog' or exit 1;
        open STDERR,'>&',\\*STDOUT or exit 1;
        open STDIN,'<','/dev/null' or exit 1;
        $ENV{NO_COLOR}=1;
        $ENV{PYTHONUNBUFFERED}=1;
        $ENV{LC_ALL}='en_US.UTF-8' if $^O eq 'darwin';
        exec {$tool} $tool,'--chip','esp32','--port',$port,'--baud',\"$baud\",
            '--before',$before,'--after',$after,$cmd,@args or do {print STDERR \"exec failed: $!\";exit 126};
    }
    my $limit=($cmd eq 'read-flash' && $args[1] eq '0x3c2000')?490:45;
    my $done=0;
    for (1..10*$limit){
        $done=waitpid($pid,1);
        last if $done!=0;
        select undef,undef,undef,0.1;
    }
    if(!$done){kill 'TERM',$pid; select undef,undef,undef,0.2;
       if(waitpid($pid,1)==0){kill 'KILL',$pid;waitpid($pid,0);}
       finish('USB-TIMEOUT');
    }
    my $status=$?;
    finish(\"$phase-WAIT\") if $done!=$pid;
    my $s=getfile('esplog');
    $s =~ s/\\e\\[[0-9;?]*[a-zA-Z]//g;
    my ($m)=$s=~/\\bMAC:\\s*((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\\b/i;
    if(defined $m){$m=lc($m);finish(\"$phase-MAC\") if $mac && $mac ne $m}
    return ($s,$status);
}
sub esp {
    my ($after,$cmd,@args)=@_;
    finish('RANGE') unless $cmd eq 'read-flash' || $cmd eq 'flash-id';
    my $step='Read';
    my $read=1;
    my $before=$in_loader?'no-reset':'default-reset';
    my $attempt=0;
    while(1){
        ++$attempt;
        my ($s,$status)=invoke($before,$after,$cmd,@args);
        unless($status){
            $in_loader=($after eq 'no-reset');
            return $s;
        }
        my $kind=explain($s);
        $baud=115200 if $kind eq 'LINK' || $kind eq 'SYNC';
        detail($s,$status,$step,$kind) unless $read && $attempt<4;
        if ($kind eq 'BUSY' && !$busy_helped && $phase eq 'PRE'){
            $busy_helped=1;
            dialog('USB port je obsazený. Zavři Arduino IDE a další sériové monitory. Kabel nech zapojený. Po uvolnění portu pokračuj.','Zkusit znovu');
        } elsif (($kind eq 'SYNC'||$kind eq 'LINK') && $attempt==1) {
            $before=($before eq 'no-reset'?'default-reset':'no-reset');
            select undef,undef,undef,0.7;
        } elsif (($kind eq 'SYNC'||$kind eq 'LINK') && !$helped && $phase eq 'PRE'){
            $helped=1;
            dialog('Automatické připojení se nezdařilo. Pokud jsou na desce tlačítka BOOT a EN (nebo RST), podrž BOOT, krátce stiskni a pusť EN, pak pusť BOOT. Kabel nech připojený. Pokud tato tlačítka chybí, zvol Zrušit.','Pokračovat po BOOT');
            $before='no-reset';
            $manual=1;
        } else {
            detail($s,$status,$step,$kind);
        }
    }
}
sub identify {
    my $s=esp('no-reset','flash-id');
    my ($m)=$s=~/\\bMAC:\\s*((?:[0-9a-f]{2}:){5}[0-9a-f]{2})\\b/i;
    finish(\"$phase-FLASH\") unless $m && $s=~/Detected flash size:\\s*4\\s*MB\\b/i;
    if($mac){finish(\"$phase-MAC\") unless lc($m) eq $mac}
    else {$mac=lc($m)}
}
sub read_at {
    my ($address,$bytes,$reset)=@_;
    finish('RANGE') unless ($address==0x8000 && $bytes==0xc00) ||
        ($address==0xe000 && $bytes==0x3c2000) ||
        ($address==0x3f0000 && $bytes==0x10000);
    unlink 'read.bin';
    esp($reset?'hard-reset':'no-reset','read-flash',sprintf(\"0x%x\",$address),sprintf(\"0x%x\",$bytes),'read.bin');
    my $d=getfile('read.bin');
    unlink 'read.bin';
    finish(\"$phase-SIZE\") unless length($d)==$bytes;
    return $d;
}
# Read-only. Caller must check the exact two-slot partition layout first.
# The T-number identifies an image, not the board. OTA records do not bind
# a sequence number to a particular hash. BOOT = selector, not observed execution.
use strict;
use warnings;
use Digest::SHA ();

sub slots_crc32 {
    my $c=0;
    for my $byte (unpack('C*',pack('V',$_[0]))) {
        $c ^= $byte;
        for (1..8) { $c=($c>>1) ^ (($c&1) ? 0xedb88320 : 0); }
    }
    return $c ^ 0xffffffff;
}

sub slots_image {
    my ($bytes)=@_;
    return 'SHORT' if !defined($bytes) || length($bytes)<288;
    return 'OVERSIZE' if length($bytes)>0x1e0000;
    return 'ERASED' if $bytes eq (\"\\xff\" x length($bytes));
    # Hash exactly the signed-off length, ignoring old trailing slot contents.
    for my $spec (
        [1888752,{'664c364fc8be20fe4d70b9e066f888fbcb9748c446a3c59b5796445096e5d036'=>'RC35'}],
        [1927552,{'efc9b39596da343cd80289a2bed3efa5a46d3acf1f17f5d1cd5f5a45e701099c'=>'T1-RC37',
                  '541d0d91719d4cea432e1bca4cdbb84cdb9daaf4a89988c103eac8607c5a1e70'=>'T2-RC37'}],
        [1928832,{'2548980b15609dbf9d50dedf2a72535f506f656e6faffe62ef73774252df8472'=>'T1-RC38',
                  '5eba6832b84482ec2ab1448be0b6135392cb90e90d3335d207efe21e6dd20518'=>'T2-RC38'}]
    ){
        next if length($bytes)<$spec->[0];
        my $tag=$spec->[1]->{Digest::SHA::sha256_hex(substr($bytes,0,$spec->[0]))};
        return $tag if defined $tag;
    }
    return 'NOHEADER' unless substr($bytes,0,1) eq \"\\xe9\" && substr($bytes,32,4) eq \"\\x32\\x54\\xcd\\xab\";
    # Unknown image. Check a built-in hash only for ordinary ESP32 app format.
    my $n=ord(substr($bytes,1,1));
    return 'OTHER' if !$n || $n>16 || substr($bytes,23,1) ne \"\\1\";
    my $p=24;
    for (1..$n) {
        return 'SHORT' if $p+8>length($bytes);
        $p+=8+unpack('V',substr($bytes,$p+4,4));
        return 'BADSIZE' if $p>0x1e0000;
    }
    $p+=16-$p%16;
    return 'SHORT' if $p+32>length($bytes);
    return Digest::SHA::sha256(substr($bytes,0,$p)) eq substr($bytes,$p,32) ? 'OTHER' : 'BADHASH';
}

sub classify_slots {
    my ($ota,$app0,$app1)=@_;
    my @id=(slots_image($app0),slots_image($app1));
    my $tag=$id[0].($id[1] eq 'RC35' ? '' : \"-S1-$id[1]\");
    return \"$tag-BADLEN-BOOTUNKNOWN\" unless defined($ota) && length($ota)==8192;
    my %states=(0=>'NEW',1=>'PENDING',2=>'VALID',3=>'INVALID',4=>'ABORTED',4294967295=>'UNDEFINED');
    my @slots;
    for my $off (0,4096){
        my $rec=substr($ota,$off,32);
        next if $rec eq (\"\\xff\"x32) || $rec eq (\"\\0\"x4).(\"\\xff\"x28);
        my ($seq,$state,$crc)=unpack('Vx20VV',$rec);
        return \"$tag-BADSEQ-BOOTUNKNOWN\" if !$seq || $seq==0xffffffff;
        return \"$tag-BADCRC-BOOTUNKNOWN\" if slots_crc32($seq)!=$crc;
        return \"$tag-BADSTATE-BOOTUNKNOWN\" unless exists $states{$state};
        my $i=($seq-1)%2;  # sector order is not slot order
        return \"$tag-DUPLICATE-BOOTUNKNOWN\" if defined $slots[$i];
        $slots[$i]=[$seq,$states{$state}];
    }
    my $result=defined($slots[0]) ? $slots[0][1] : 'UNMARKED';
    my $boot='NONE';
    my $max=0;
    for my $i (0,1) {
        next unless defined($slots[$i]);
        my ($seq,$state)=@{$slots[$i]};
        next if $state eq 'ABORTED' || $state eq 'INVALID';
        if ($seq>$max) {
            $max=$seq;
            $boot=($id[$i] =~ /RC(35|37|38)\\z/) ? $1 : \"SLOT$i\";
        }
    }
    return \"$tag-$result-BOOT$boot\";
}
1;

# ESP-IDF v5.5.1, components/espcoredump: core_dump_elf.c, core_dump_flash.c,
# esp_core_dump_types.h and src/port/xtensa/core_dump_port.c. ESP32 only.
# Receives the coredump partition and a known ELF SHA-256 (BIN offset 176).
# Emits no RAM, stack, strings, hashes, filenames, exception text or raw notes.
# A saved record is not necessarily from the latest boot. The IDF may save a
# truncated hex digest. PREFIX is intentionally distinct from a full MATCH.
use strict;
use warnings;
use Digest::SHA ();

sub core_crc32 {
    my $c = 0xffffffff;
    for my $v (unpack('C*', $_[0])) {
        $c ^= $v;
        for (1..8) { $c = ($c >> 1) ^ (($c & 1) ? 0xedb88320 : 0); }
    }
    return pack('V', $c ^ 0xffffffff);
}

sub core_info {
    my ($raw, $expected) = @_;
    return 'UNKNOWN' if !defined($raw) || ref($raw) || length($raw)<24 || length($raw)>65536;
    return 'NONE' if substr($raw,0,4) eq \"\\xff\"x4;
    my ($size,$ver,$tasks,$tcb_sz,$mem) = unpack('V5', $raw);
    return 'UNKNOWN' unless ($ver == 0x102 || $ver == 0x103) && !$tasks && !$tcb_sz && !$mem;
    my $cs = $ver == 0x102 ? 4 : 32;
    return 'UNKNOWN' if $size>length($raw) || $size<24+52+3*32+$cs || ($size-$cs)%32;
    my $body = substr($raw,0,$size-$cs);
    my $got = $cs == 4 ? core_crc32($body) : Digest::SHA::sha256($body);
    return 'UNKNOWN' if substr($raw,$size-$cs,$cs) ne $got;
    my $elf = substr($body,24);
    return 'UNKNOWN' unless substr($elf,0,16) eq \"\\x7fELF\\x01\\x01\\x01\".(\"\\0\"x9);
    my ($type,$machine,$ev,$entry,$phoff,$shoff,$flags,$ehsize,$phsize,$n,$shsize,$shnum,$shstr)
        = unpack('x16vvVVVVVvvvvvv', $elf);
    return 'UNKNOWN' unless $type==4 && $machine==94 && $ev==1 && !$entry && !$shoff && !$shnum && !$shstr
                         && $ehsize==52 && $phoff==52 && $phsize==32 && $n>=3 && $n<=512;
    my $end = $phoff+$n*$phsize;
    return 'UNKNOWN' if $end>length($elf);
    my ($hash, $crashed);
    my %pc;
    # Offsets are relative to the ELF header. IDF emits sequential segments:
    # task-register notes, LOAD data, then one metadata segment.
    for my $i (0..$n-1) {
        my ($kind,$pos,$va,$pa,$len,$memlen) = unpack('V6',substr($elf,$phoff+$i*$phsize,24));
        return 'UNKNOWN' unless $pos==$end && $len>0 && $len%4==0 && $len==$memlen && $va==$pa;
        $end += $len;
        return 'UNKNOWN' if $end>length($elf);
        if ($i && $i!=$n-1) { return 'UNKNOWN' unless $kind==1; next; }
        return 'UNKNOWN' unless $kind==4 && !$va;
        while ($pos<$end) {
            return 'UNKNOWN' unless $pos+12<=$end;
            my ($nl,$dl,$nt)=unpack('V3',substr($elf,$pos,12));
            $pos+=12;
            my $desc=$pos+4*int(($nl+3)/4);
            return 'UNKNOWN' unless $nl>=2 && $nl<=32 && $dl>0 && $desc+$dl<=$end;
            my $name=substr($elf,$pos,$nl);
            $pos=$desc+4*int(($dl+3)/4);
            return 'UNKNOWN' if $pos>$end;
            if (!$i && $nt==1 && $name eq \"CORE\\0\") {
                # Xtensa pr_status (72 bytes), gregset (512), reserved (4).
                return 'UNKNOWN' unless $dl==588;
                my ($pid,$reg_pc)=unpack('x24Vx44V',substr($elf,$desc,76));
                return 'UNKNOWN' if exists $pc{$pid};
                $pc{$pid}=$reg_pc;
            } elsif ($i && $nt==8266 && $name eq \"ESP_CORE_DUMP_INFO\\0\") {
                return 'UNKNOWN' unless $dl==72 && !defined($hash);
                my ($v,$s)=unpack('Va66',substr($elf,$desc,70));
                return 'UNKNOWN' unless $v==$ver && $s =~ /\\A([0-9A-Fa-f]{0,64})\\x00/;
                $hash=lc($1);
            } elsif ($i && $nt==677 && $name eq \"ESP_EXTRA_INFO\\0\") {
                return 'UNKNOWN' unless $dl==152 && !defined($crashed);
                $crashed=unpack('V',substr($elf,$desc,4));
            } elsif ($i && $nt==679 && $name eq \"ESP_PANIC_DETAILS\\0\") {
                next; # May contain credentials or other sensitive data.
            } else { return 'UNKNOWN'; }
        }
    }
    return 'UNKNOWN' unless defined($hash) && defined($crashed) && length($elf)-$end<32
                         && substr($elf,$end) eq (\"\\0\" x (length($elf)-$end));
    return 'VALID' unless defined($expected) && !ref($expected) && $expected =~ /\\A[0-9A-Fa-f]{64}\\z/
                       && $expected !~ /\\A(?:0{64}|[fF]{64})\\z/ && length($hash)>=16 && length($hash)%2==0;
    return 'OTHER' unless index(lc($expected),$hash)==0;
    my $code = length($hash)==64 ? 'MATCH' : 'PREFIX';
    my $addr = $pc{$crashed};
    # Raw exception PC only, from the PRSTATUS of the crashed task. Do not
    # expose or try to translate invalid, data, PSRAM or non-ESP32 addresses.
    if ($crashed>=0x3ff80000 && $crashed<0x40000000 && defined($addr) &&
        (($addr>=0x40000000 && $addr<0x40070000) || ($addr>=0x40080000 && $addr<0x400a0000) ||
         ($addr>=0x400d0000 && $addr<0x40400000))) {
        $code.=sprintf('-PC%08X',$addr);
    }
    return $code;
}
1;


select_port();
identify();
my $table=read_at(0x8000,0xc00,0);
if(!layout_ok($table)){
   esp('hard-reset','flash-id');
   finish('TABLE');
}
$baud=460800;
my $apps=read_at(0xe000,0x3c2000,0);
my $a0=substr($apps,0x2000,0x1e0000);
my $a1=substr($apps,0x1e2000,0x1e0000);
my $code=classify_slots(substr($apps,0,8192),$a0,$a1);
my $detail='NA';
if ($code =~ /^T[12]-RC38-/ && sha256_hex(substr($a1,0,1888752)) eq '664c364fc8be20fe4d70b9e066f888fbcb9748c446a3c59b5796445096e5d036') {
    my $core=read_at(0x3f0000,0x10000,1);
    $detail=core_info($core,unpack('H*',substr($a0,176,32)));
} else {
    esp('hard-reset','flash-id');
}
finish('RESULT') unless defined $code && $code =~ /\\A[A-Za-z0-9_+.-]{1,100}\\z/ && defined $detail && $detail =~ /\\A[A-Za-z0-9_+.,:= -]{1,120}\\z/;
finish($code.' / '.$detail);
"
    set oldDelimiter to AppleScript's text item delimiters
    set AppleScript's text item delimiters to linefeed
    set fixedText to (paragraphs of sourceText) as text
    set AppleScript's text item delimiters to oldDelimiter
    return fixedText
end localReader
