// UDP announce load: udp_load PORT SOCKETS WINDOW SECONDS ; batches with sendmmsg/recvmmsg
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <endian.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
static uint64_t now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec*1000000000ull+t.tv_nsec;}
static uint32_t rs=88172645u; static uint32_t rnd(void){rs^=rs<<13;rs^=rs>>17;rs^=rs<<5;return rs;}
#define B 32
static void w32(char*p,uint32_t v){v=htonl(v);memcpy(p,&v,4);} static void w64(char*p,uint64_t v){v=htobe64(v);memcpy(p,&v,8);}
int main(int c,char**v){int ns=atoi(v[2]),win=atoi(v[3]);double s=atof(v[4]);struct sockaddr_in a={AF_INET,htons(atoi(v[1])),{htonl(0x7f000001)}};
 int fd[64];struct pollfd pf[64];char b[2048];w64(b,0x41727101980ull);w32(b+8,0);w32(b+12,1);
 for(int i=0;i<ns;i++){fd[i]=socket(AF_INET,SOCK_DGRAM|SOCK_NONBLOCK,0);int z=4<<20;setsockopt(fd[i],SOL_SOCKET,SO_RCVBUF,&z,4);connect(fd[i],(void*)&a,sizeof a);pf[i]=(struct pollfd){fd[i],POLLIN};}
 send(fd[0],b,16,0);poll(pf,1,1000);if(recv(fd[0],b,2048,0)!=16){puts("connect failed");return 1;}uint64_t id;memcpy(&id,b+8,8);
 static char out[B][98],in[B][2048];struct mmsghdr mo[B],mi[B];struct iovec io[B],ii[B];
 for(int i=0;i<B;i++){memset(out[i],'a',98);memcpy(out[i],&id,8);w32(out[i]+8,1);w32(out[i]+80,0);w32(out[i]+92,50);io[i]=(struct iovec){out[i],98};ii[i]=(struct iovec){in[i],2048};memset(&mo[i],0,sizeof mo[i]);mo[i].msg_hdr.msg_iov=&io[i];mo[i].msg_hdr.msg_iovlen=1;memset(&mi[i],0,sizeof mi[i]);mi[i].msg_hdr.msg_iov=&ii[i];mi[i].msg_hdr.msg_iovlen=1;}
 uint64_t ok=0,bad=0,sent=0,t0=now(),end=t0+s*1e9;int fl[64]={0};uint64_t last[64]={0};
 while(now()<end){for(int k=0;k<ns;k++){
   if(now()-last[k]>50000000ull)fl[k]=0; // written off as lost
   while(fl[k]+B<=win){for(int i=0;i<B;i++){uint32_t t=rnd()%20000;out[i][16]=t/256;out[i][17]=t%256;w64(out[i]+64,rnd()%2);uint16_t p=htons(1024+rnd()%100);memcpy(out[i]+96,&p,2);w32(out[i]+12,rnd());}
     int r=sendmmsg(fd[k],mo,B,0);if(r<=0)break;fl[k]+=r;sent+=r;last[k]=now();}
   int r=recvmmsg(fd[k],mi,B,0,0);for(int i=0;i<r;i++){uint32_t x;memcpy(&x,in[i],4);if(ntohl(x)==1)ok++;else bad++;}if(r>0){fl[k]-=r;if(fl[k]<0)fl[k]=0;last[k]=now();}}}
 double d=(now()-t0)/1e9;printf("udp %.0f req/s lost=%.2f%% bad=%lu n=%lu\n",ok/d,100.0*(sent-ok)/sent,bad,ok);}
