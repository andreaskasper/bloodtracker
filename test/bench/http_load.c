// HTTP announce load: http_load PORT CONNECTIONS SECONDS KEEPALIVE(1/0); one announce in flight each
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/tcp.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/epoll.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
typedef struct { int fd; uint64_t t; } C;
static uint64_t now(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec*1000000000ull+t.tv_nsec;}
static uint32_t rs=2463534242u; static uint32_t rnd(void){rs^=rs<<13;rs^=rs>>17;rs^=rs<<5;return rs;}
static struct sockaddr_in A; static int ep, keep, torrents=20000;
static int mk(char*b){uint32_t t=rnd()%torrents;return sprintf(b,"GET /announce?info_hash=%%%02x%%%02xaaaaaaaaaaaaaaaaaa&peer_id=-qB4650-abcdefghijkl&port=%u&uploaded=0&downloaded=0&left=%u&corrupt=0&key=ABCDEF12&numwant=50&compact=1&no_peer_id=1&supportcrypto=1&redundant=0 HTTP/1.1\r\nHost: tracker.example.org:6969\r\nUser-Agent: qBittorrent/4.6.5\r\nAccept-Encoding: gzip\r\nConnection: %s\r\n\r\n",t/256,t%256,1024+rnd()%100,rnd()%2,keep?"keep-alive":"close");}
static void op(C*c){c->fd=socket(AF_INET,SOCK_STREAM|SOCK_NONBLOCK,0);int o=1;setsockopt(c->fd,6,TCP_NODELAY,&o,4);struct linger l={1,0};if(!keep)setsockopt(c->fd,SOL_SOCKET,SO_LINGER,&l,sizeof l);
 if(connect(c->fd,(void*)&A,sizeof A)&&errno!=EINPROGRESS){perror("connect");exit(1);}struct epoll_event e={EPOLLOUT,{.ptr=c}};epoll_ctl(ep,EPOLL_CTL_ADD,c->fd,&e);}
static void sendr(C*c){char b[1024];int n=mk(b);if(send(c->fd,b,n,MSG_NOSIGNAL)!=n){fprintf(stderr,"send %d\n",errno);exit(1);}}
int main(int c,char**v){int n=atoi(v[2]);double s=atof(v[3]);keep=atoi(v[4]);A.sin_family=AF_INET;A.sin_port=htons(atoi(v[1]));A.sin_addr.s_addr=htonl(0x7f000001);
 ep=epoll_create1(0);C*cs=calloc(n,sizeof(C));uint64_t t0=now(),end=t0+s*1e9;for(int i=0;i<n;i++){cs[i].t=now();op(&cs[i]);}
 static uint32_t h[1000000];uint64_t ok=0,bad=0;struct epoll_event ev[512];char b[65536];
 while(now()<end){int k=epoll_wait(ep,ev,512,100);for(int i=0;i<k;i++){C*x=ev[i].data.ptr;
  if(ev[i].events&EPOLLOUT){sendr(x);struct epoll_event e={EPOLLIN,{.ptr=x}};epoll_ctl(ep,EPOLL_CTL_MOD,x->fd,&e);continue;}
  int r=recv(x->fd,b,sizeof b,0);
  if(r>0&&memcmp(b,"HTTP/1.1 200",12)==0&&memmem(b,r,"d8:complete",11))ok++;else bad++;
  uint64_t t=now(),us=(t-x->t)/1000;h[us<999999?us:999999]++;
  if(keep&&r>0){x->t=t;sendr(x);}else{close(x->fd);x->t=t;op(x);}}}
 double d=(now()-t0)/1e9;uint64_t tot=ok+bad,a=0,p50=0,p99=0;for(int i=0;i<1000000;i++){a+=h[i];if(!p50&&a*2>=tot)p50=i;if(!p99&&a*100>=tot*99){p99=i;break;}}
 printf("%.0f req/s p50=%luus p99=%luus bad=%lu n=%lu\n",ok/d,p50,p99,bad,ok);}
