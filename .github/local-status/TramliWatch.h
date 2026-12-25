#pragma once
// Fixed, read-only RC35 observer. watchIp(0/1/2) supplies the provisioned
// station and two peer IPv4 strings. No request can specify a host or a URL.
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <fcntl.h>
#ifdef ARDUINO
#include <Arduino.h>
#include <WiFi.h>
#include <lwip/sockets.h>
#include <unistd.h>
#include <lwip/inet.h>
#include <esp_timer.h>
#include <atomic>
#else
#include <sys/socket.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <chrono>
#endif
#ifndef TRAMLI_WATCH_PAUSED
#define TRAMLI_WATCH_PAUSED() false
#endif
namespace TramliWatch {
using Time = int64_t;
static Time ms() {
#ifdef ARDUINO
  return esp_timer_get_time()/1000;
#else
  return std::chrono::duration_cast<std::chrono::milliseconds>(
    std::chrono::steady_clock::now().time_since_epoch()).count();
#endif
}
struct Sample {
  Time checked = -1, named = -1;
  int number = 0;
  bool ok = false;
};
static int age(const Sample &s, Time now) {
  return s.checked < 0 || now < s.checked || now - s.checked >= 35000 ? -1 : int(now-s.checked);
}
static bool encode(char *dst, size_t cap, const char *via, const Sample *s, Time now) {
  if (!dst || cap<3) return false;
  int a=age(s[0],now), b=age(s[1],now);
  bool x=a>=0 && s[0].ok, y=b>=0 && s[1].ok;
  int n=snprintf(dst,cap,
    "{\"v\":1,\"via\":\"%s\",\"displays\":["
    "{\"ip\":\"%s\",\"rc35\":%s,\"number\":%d,\"ageMs\":%d},"
    "{\"ip\":\"%s\",\"rc35\":%s,\"number\":%d,\"ageMs\":%d}]}",
    via,watchIp(1),x?"true":"false",x?s[0].number:0,a,
    watchIp(2),y?"true":"false",y?s[1].number:0,b);
  if (n<0 || size_t(n)>=cap) { memcpy(dst,"{}",3); return false; }
  return true;
}
// RC35 emits this exact compact layout. Fail closed on a different firmware,
// an OTA transition, duplicate/truncated fields, a portal or arbitrary text.
// pending and activated refer to the *last update*, not current reachability.
static bool eat(const char *&p, const char *literal) {
  size_t len=strlen(literal);
  if (strncmp(p,literal,len)) return false;
  p+=len; return true;
}
static bool matches(const char *p) {
  if (!eat(p,"{\"version\":\"TramliBern 4.0 RC35 OTA-TEST\",\"running\":\"app")) return false;
  char slot=*p;
  if (slot!='0' && slot!='1') return false;
  ++p;
  if (!eat(p,"\",\"boot\":\"app") || *p!=slot) return false;
  ++p;
  if (!eat(p,"\",\"pending\":") || *p<'0' || *p>'9') return false;
  const char *first=p;
  uint64_t value=0;
  while (*p>='0' && *p<='9') {
    if (p-first>=10) return false;
    value=value*10+(*p++-'0');
  }
  if (value>UINT32_MAX || (*first=='0' && p-first>1)) return false;
  return !strcmp(p,",\"activated\":false}") || !strcmp(p,",\"activated\":true}");
}
struct Reader {
  char buf[400]; size_t used=0, left=0;
  bool body=false, type=false, length=false, first=true;
  // Only the exact local label field in RC35's /settings. No peer aliases.
  const char *mark="<input id='boardname' name='name' maxlength='60' value='";
  size_t seen=0;
  int num=0;
  bool line(bool html) {
    buf[used]=0;
    if (first) {
      first=false;
      return !strncmp(buf,"HTTP/1.1 200 ",13) || !strncmp(buf,"HTTP/1.0 200 ",13);
    }
    if (!used) { body=type && length; return body; }
    for(size_t k=0;k<used;++k) if(buf[k]>='A' && buf[k]<='Z') buf[k]+=32;
    const char *p=buf;
    if (eat(p,"content-length:")) {
      if (length) return false;
      while (*p==' ') ++p;
      if (!*p) return false;
      for (; *p; ++p) {
        if (*p<'0' || *p>'9') return false;
        left=left*10+(*p-'0');
        if (left>(html?24576:240)) return false;
      }
      length=left>0; return length;
    }
    if (eat(p,"content-type:")) {
      if (type) return false;
      while (*p==' ') ++p;
      type=eat(p,html?"text/html":"application/json") && (!*p || *p==';');
      return type;
    }
    return !eat(p,"transfer-encoding:") && !eat(p,"content-encoding:");
  }
  bool accept(char c,bool html) {
    if (!c) return false;
    if (!body) {
      if (c=='\n') {
        if (!used || buf[used-1]!='\r') return false;
        --used;
        bool good=line(html);used=0;
        return good;
      }
      if (used+1>=sizeof(buf)) return false;
      buf[used++]=c; return true;
    }
    if (!left) return false;
    --left;
    if (!html) { buf[used++]=c; return true; }
    if (mark[seen]) {
      seen=c==mark[seen]?seen+1:size_t(c==mark[0]);return true;
    }
    if (!num && used<80) {
      if(c=='\'') {
        buf[used]=0;
        const char *p=buf;
        if((eat(p,"Trämli ") || eat(p,"Tramli ") || eat(p,"Traemli ")) &&
           (p[0]=='1' || p[0]=='2') && p[1]==0) num=*p-'0';
        used=80;
      } else buf[used++]=c;
    }
    return true;
  }
  int finish(bool html) {
    if(!body || left) return 0;
    if (html) return num;
    buf[used]=0;
    return matches(buf)?1:0;
  }
};
struct Socket {
  int fd;
  ~Socket() { if(fd>=0) close(fd); }
  bool ready(bool writing,Time end) {
    Time rem=end-ms();
    if(rem<=0 || fd<0 || fd>=FD_SETSIZE || TRAMLI_WATCH_PAUSED()) return false;
    timeval tv{};tv.tv_sec=rem/1000;tv.tv_usec=(rem%1000)*1000;
    fd_set set; FD_ZERO(&set); FD_SET(fd,&set);
    return select(fd+1,writing?nullptr:&set,writing?&set:nullptr,nullptr,&tv)==1;
  }
};
static int query(const char *ip,bool html
#ifndef ARDUINO
  ,uint16_t port=80
#endif
) {
#ifdef ARDUINO
  constexpr uint16_t port=80;
#endif
  Time end=ms()+(html?2100:1650);
  sockaddr_in addr{};
  addr.sin_family=AF_INET;addr.sin_port=htons(port);
  if(inet_pton(AF_INET,ip,&addr.sin_addr)!=1) return 0;
  Socket c{socket(AF_INET,SOCK_STREAM,IPPROTO_TCP)};
  if(c.fd<0 || fcntl(c.fd,F_SETFL,O_NONBLOCK)<0) return 0;
  if(connect(c.fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))<0) {
    if(errno!=EINPROGRESS || !c.ready(true,end)) return 0;
    int error=0;socklen_t n=sizeof(error);
    if(getsockopt(c.fd,SOL_SOCKET,SO_ERROR,&error,&n)!=0 || error) return 0;
  }
  char wire[256];
  int len=snprintf(wire,sizeof(wire),"GET %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\nCache-Control: no-cache\r\n\r\n",
                   html?"/settings":"/ota/status",ip);
  if(len<1 || size_t(len)>=sizeof(wire) || !c.ready(true,end) ||
     send(c.fd,wire,len,0)!=len) return 0;
  Reader r;
  unsigned total=0;
  while(c.ready(false,end)) {
    int n=recv(c.fd,wire,sizeof(wire),0);
    if(n<=0 || (total+=n)>27000) return 0;
    for(int i=0;i<n;i++) if(!r.accept(wire[i],html)) return 0;
    if(r.body && !r.left) return r.finish(html);
  }
  return 0;
}
#ifdef ARDUINO
static portMUX_TYPE guard=portMUX_INITIALIZER_UNLOCKED;
static Time until=0;
static Sample current[2];
static std::atomic<unsigned> generation{0};
static unsigned cachedGeneration=0;
static bool allowed(IPAddress ip) {
  if (WiFi.status()!=WL_CONNECTED || TRAMLI_WATCH_PAUSED()) return false;
  uint32_t mask=uint32_t(WiFi.subnetMask());
  if(!mask || !uint32_t(ip)) return false;
  for (unsigned i=0;i<3;i++) {
    in_addr a{};
    if (inet_pton(AF_INET,watchIp(i),&a)!=1) return false;
    if (i==0 ? (a.s_addr!=uint32_t(ip)) :
       ((a.s_addr&mask)!=(uint32_t(ip)&mask) || a.s_addr==uint32_t(ip))) return false;
  }
  return strcmp(watchIp(1),watchIp(2))!=0;
}
static bool snapshot(char *dest,size_t cap) {
  IPAddress ip=WiFi.localIP();
  unsigned g=generation.load();
  bool good=allowed(ip);
  Time now=ms();
  Sample copy[2];
  portENTER_CRITICAL(&guard);
  if (!good || cachedGeneration!=g || now>=until) {
    current[0]=Sample{};current[1]=Sample{};cachedGeneration=g;
  }
  until=good?now+60000:0;
  copy[0]=current[0];copy[1]=current[1];
  portEXIT_CRITICAL(&guard);
  char via[16];
  snprintf(via,sizeof(via),"%u.%u.%u.%u",unsigned(ip[0]),unsigned(ip[1]),unsigned(ip[2]),unsigned(ip[3]));
  return encode(dest,cap,via,copy,now);
}
static void worker(void *) {
  for(;;) {
    delay(300);
    Time now=ms();unsigned g=generation.load();
    portENTER_CRITICAL(&guard);
    bool active=now<until && cachedGeneration==g;
    portEXIT_CRITICAL(&guard);
    if(!active) continue;
    if(!allowed(WiFi.localIP())) {
      portENTER_CRITICAL(&guard);
      until=0;current[0]=Sample{};current[1]=Sample{};
      portEXIT_CRITICAL(&guard);
      continue;
    }
    for(unsigned i=0;i<2;i++) {
      portENTER_CRITICAL(&guard);
      Sample s=current[i];
      portEXIT_CRITICAL(&guard);
      if (s.checked>=0 && ms()-s.checked<10000) continue;
      if (generation.load()!=g || !allowed(WiFi.localIP()) || ESP.getFreeHeap()<14000) break;
      const char *ip=watchIp(i+1);
      s.ok=query(ip,false)==1;
      s.checked=ms();
      if(!s.ok) { s.number=0;s.named=-1; }
      else if (s.named<0 || s.checked-s.named>=30000) {
        if(generation.load()!=g || !allowed(WiFi.localIP())) break;
        delay(100);
        s.number=query(ip,true);
        s.named=ms();
      }
      if(generation.load()!=g || !allowed(WiFi.localIP())) break;
      portENTER_CRITICAL(&guard);
      if(cachedGeneration==g) current[i]=s;
      portEXIT_CRITICAL(&guard);
    }
  }
}
static bool start() {
  // Single supervisor invokes this method. Do not accumulate callbacks on
  // allocation retries. Only a successful worker needs a disconnect observer.
  static bool started=false;
  if(started) return true;
  if(xTaskCreate(worker,"rc35",4096,nullptr,1,nullptr)!=pdPASS) return false;
  WiFi.onEvent([](WiFiEvent_t){ ++generation; },ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  started=true;
  return true;
}
#endif
} // namespace TramliWatch
