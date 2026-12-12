/* Explicit single-instruction compatibility experiment for the local VM.
 * Verify the package, local guest marker and full original function first.
 * No APK/file changes; --restore reverses only this experiment's instruction.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
#include "local_bridge_guard_trial_signature.h"

static int same(const unsigned char *a,const unsigned char *b,U n){for(U i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}
static int readmem(long fd,U at,void *out,U n){return call6(17,fd,(long)out,n,at,0,0)==(long)n;}
static U now(void){U t[2]={0,0};call6(228,1,(long)t,0,0,0,0);return t[0];}
static int contains(const char *a,const char *end,const char *s){U n=slen(s);for(;a+n<=end;a++)if(same((const unsigned char*)a,(const unsigned char*)s,n))return 1;return 0;}
static U module(U pid){
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/maps");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)return 0;
    U size=0;while(size<sizeof(scanbuf)-1){long n=call6(0,fd,(long)scanbuf+size,sizeof(scanbuf)-1-size,0,0,0);if(n<1)break;size+=n;}
    call6(3,fd,0,0,0,0,0);scanbuf[size]=0;p=(char*)scanbuf;
    U found=0,matches=0;
    while(*p){char *end=p;while(*end&&*end!='\n')end++;char *a=p;U start=hex(&a);
        if(*a=='-'){a++;hex(&a);while(*a==' ')a++;int writable=a[0]=='r'&&a[1]=='w';while(*a&&*a!=' ')a++;U offset=hex(&a);
            /* Houdini also keeps a read-only full-file alias. Only the
             * source-observed writable ARM image is a runtime patch target. */
            if(writable&&offset==0&&contains(a,end,"/lib/arm64/libcompatible.so")
               &&contains(a,end,"com.com2us.acefishing.normal.freefull.google.global.android.common")){found=start;matches++;}}
        p=*end?end+1:end;
    }return matches==1?found:0;
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char**)(stack+1);if(argc!=3)finish(2);
    int restore=equal(argv[2],"--restore"),verify_only=equal(argv[2],"--verify-only");
    if(!restore&&!verify_only&&!equal(argv[2],"--single-guard-trial"))finish(2);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)finish(3);long n=call6(0,fd,(long)savebuf,10,0,0,0);call6(3,fd,0,0,0,0,0);
    if(n!=10||!same(savebuf,(const unsigned char*)"ace-local-",10))finish(4);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,2,0,0,0);if(mem<0)finish(3);
    U begin=now(),base=0;while(now()-begin<90){base=module(pid);if(base)break;U pause[2]={0,20000000};call6(35,(long)pause,0,0,0,0,0);}
    unsigned char before[BRIDGE_BODY_SIZE],wanted[BRIDGE_BODY_SIZE],after[BRIDGE_BODY_SIZE];
    for(U i=0;i<BRIDGE_BODY_SIZE;i++)wanted[i]=bridge_body_original[i];
    if(restore)for(U i=0;i<4;i++)wanted[BRIDGE_GUARD_OFFSET+i]=bridge_guard_trial[i];
    if(!base||!readmem(mem,base+BRIDGE_BODY_RVA,before,sizeof(before))||!same(before,wanted,sizeof(before))){
        output("{\"source_function_matched\":false,\"direct_process_write\":false}\n");finish(5);}
    if(verify_only){call6(3,mem,0,0,0,0,0);output("{\"source_function_matched\":true,\"direct_process_write\":false,\"function_bytes_checked\":84}\n");finish(0);}
    const unsigned char *replacement=restore?bridge_body_original+BRIDGE_GUARD_OFFSET:bridge_guard_trial;
    U address=base+BRIDGE_BODY_RVA+BRIDGE_GUARD_OFFSET;
    int written=call6(18,mem,(long)replacement,4,address,0,0)==4;
    for(U i=0;i<4;i++)wanted[BRIDGE_GUARD_OFFSET+i]=replacement[i];
    int verified=written&&readmem(mem,base+BRIDGE_BODY_RVA,after,sizeof(after))&&same(after,wanted,sizeof(after));
    int rollback=0;
    if(!verified){call6(18,mem,(long)(before+BRIDGE_GUARD_OFFSET),4,address,0,0);rollback=readmem(mem,base+BRIDGE_BODY_RVA,after,sizeof(after))&&same(after,before,sizeof(after));}
    call6(3,mem,0,0,0,0,0);
    output("{\"source_function_matched\":true,\"experimental_single_guard_skip\":");output(restore?"false":"true");
    output(",\"write_verified\":");output(verified?"true":"false");output(",\"rollback_verified\":");output(rollback?"true":"false");
    output(",\"written_bytes\":4,\"patch_rva\":552224,\"apk_modified\":false}\n");finish(verified?0:6);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
