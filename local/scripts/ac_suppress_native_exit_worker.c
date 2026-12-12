/* One source-matched, process-local delayed-exit worker trial.
 * Exact original package + 128-byte entry + 32-byte dead tail are checked.
 * Only its cold terminal block is replaced: marker, then original epilogue.
 * Original wait, prologue, stack frame and epilogue are retained. No injection,
 * ptrace, APK, imported-save, server or resource operations.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
#include "native_exit_worker_signature.h"
static int samebytes(const unsigned char *a,const unsigned char *b,U n){for(U i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}
static U now(void){U ts[2]={0,0};call6(228,1,(long)ts,0,0,0,0);return ts[0];}
static int readmem(long fd,U at,void *out,U n){return call6(17,fd,(long)out,n,at,0,0)==(long)n;}
static void field(const char *key,U value){char *p=text(line,"\"");p=text(p,key);p=text(p,"\":");p=number(p,value);*p=0;output(line);}
static U locate(long mem,U pid){
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/maps");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)return 0;
    U count=0;while(count<2*1024*1024){long n=call6(0,fd,(long)scanbuf+count,2*1024*1024-count,0,0,0);if(n<1)break;count+=n;}
    call6(3,fd,0,0,0,0,0);scanbuf[count]=0;p=(char*)scanbuf;U found=0,matches=0;
    while(*p){
        char *end=p;while(*end&&*end!='\n')end++;
        char *a=p;U start=hex(&a),stop=0;if(*a=='-'){a++;stop=hex(&a);}
        while(*a==' ')a++;
        int rw=a[0]=='r'&&a[1]=='w';int anonymous=1;for(char *s=a;s<end;s++)if(*s=='/'||*s=='[')anonymous=0;
        if(rw&&anonymous&&stop>start&&stop-start==0x17a000UL){
            U site=start+0xbf504;
            if(readmem(mem,site,savebuf,sizeof(exit_worker_prefix))&&samebytes(savebuf,exit_worker_prefix,sizeof(exit_worker_prefix))
               &&readmem(mem,site+124,savebuf,sizeof(exit_worker_block))&&samebytes(savebuf,exit_worker_block,sizeof(exit_worker_block))
               &&readmem(mem,site+172,savebuf,sizeof(exit_worker_tail))&&samebytes(savebuf,exit_worker_tail,sizeof(exit_worker_tail))){found=site;matches++;}
        }
        p=*end?end+1:end;
    }
    return matches==1?found:0;
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=2)finish(2);
    U pid=0;for(char *s=argv[1];*s;s++){if(*s<'0'||*s>'9')finish(2);pid=pid*10+*s-'0';}if(pid<100)finish(2);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,2,0,0,0);if(mem<0)finish(3);
    U begin=now(),site=0;
    while(now()-begin<60){site=locate(mem,pid);if(site)break;U pause[2]={0,50000000};call6(35,(long)pause,0,0,0,0,0);}
    if(!site){output("{\"source_worker_matched\":false,\"game_memory_written\":false}\n");finish(0);}
    W payload[12]={0x100000c8,0x52800000|(0x5a71<<5)|9,0xb9000109,0x14000009,
        0xd503201f,0xd503201f,0,0xd503201f,0xd503201f,0xd503201f,0xd503201f,0xd503201f};
    long written=call6(18,mem,(long)payload,sizeof(payload),site+124,0,0);
    if(written!=48||!readmem(mem,site+124,savebuf,48)||!samebytes(savebuf,(unsigned char*)payload,48))finish(5);
    output("{");field("worker_entry",site);output(",");field("marker_address",site+148);output(",");field("seconds_to_write",now()-begin);
    output(",\"source_worker_matched\":true,\"written_bytes\":48,\"readback_verified\":true,\"execution_verified\":false}\n");
    U last=now();
    while(now()-begin<240){
        W marker=0;if(!readmem(mem,site+148,&marker,4))break;
        if(marker==0x5a71){output("{\"execution_verified\":true,\"marker\":23153,\"modified_termination_block_executed\":true}\n");break;}
        if(now()-last>=10){output("{\"marker_pending\":true}\n");last=now();}
        U pause[2]={0,50000000};call6(35,(long)pause,0,0,0,0,0);
    }
    call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
