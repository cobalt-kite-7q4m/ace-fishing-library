/* Explicit early, private-COW bridge mapping trial. Never changes a disk file.
 * Host verifies VM UUID/marker/library hash and pauses this exact game first.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
#include "initial_map32_signature.h"
static int same(const unsigned char*a,const unsigned char*b,U n){for(U i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}
static int contains(const char*a,const char*end,const char*s){U n=slen(s);for(;a+n<=end;a++)if(same((const unsigned char*)a,(const unsigned char*)s,n))return 1;return 0;}
static int readmem(long fd,U at,void*out,U n){return call6(17,fd,(long)out,n,at,0,0)==(long)n;}
__attribute__((used,noreturn)) void probe_main(U*stack){
    U argc=stack[0];char**argv=(char**)(stack+1);if(argc!=2)finish(2);
    U pid=0;for(char*a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    long n=fd>=0?call6(0,fd,(long)savebuf,10,0,0,0):0;if(fd>=0)call6(3,fd,0,0,0,0,0);
    if(n!=10||!same(savebuf,(const unsigned char*)"ace-local-",10))finish(4);
    char*p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,512,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/maps");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    U size=0;while(size<sizeof(scanbuf)-1){n=call6(0,fd,(long)scanbuf+size,sizeof(scanbuf)-1-size,0,0,0);if(n<1)break;size+=n;}
    call6(3,fd,0,0,0,0,0);scanbuf[size]=0;
    if(contains((char*)scanbuf,(char*)scanbuf+size,"/libil2cpp.so")){output("{\"initial_map32_applied\":false,\"reason\":\"game_image_already_mapped\"}\n");finish(5);}
    U base=0,matches=0;p=(char*)scanbuf;
    while(*p){char*end=p;while(*end&&*end!='\n')end++;char*a=p;U begin=hex(&a);
        if(*a=='-'){a++;U finish_at=hex(&a);while(*a==' ')a++;
            int executable=a[0]=='r'&&a[2]=='x'&&a[3]=='p';while(*a&&*a!=' ')a++;U offset=hex(&a);
            if(executable&&offset==0&&finish_at>=begin+INITIAL_MAP_CAVE+128&&contains(a,end,"/system/lib64/libhoudini.so")){base=begin;matches++;}}
        p=*end?end+1:end;
    }
    if(matches!=1)finish(5);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,2,0,0,0);if(mem<0)finish(3);
    unsigned char entry[32],padding[128],after[128];
    if(!readmem(mem,base+INITIAL_MAP_ENTRY,entry,32)||!same(entry,initial_map_original,32)
        ||!readmem(mem,base+INITIAL_MAP_CAVE,padding,128)||!same(padding,initial_map_padding,128)){
        output("{\"initial_map32_applied\":false,\"source_matched\":false}\n");finish(5);}
    int stub_ok=call6(18,mem,(long)initial_map_stub,sizeof(initial_map_stub),base+INITIAL_MAP_CAVE,0,0)==sizeof(initial_map_stub)
        &&readmem(mem,base+INITIAL_MAP_CAVE,after,sizeof(initial_map_stub))&&same(after,initial_map_stub,sizeof(initial_map_stub));
    int entry_ok=stub_ok&&call6(18,mem,(long)initial_map_jump,sizeof(initial_map_jump),base+INITIAL_MAP_ENTRY,0,0)==sizeof(initial_map_jump)
        &&readmem(mem,base+INITIAL_MAP_ENTRY,after,sizeof(initial_map_jump))&&same(after,initial_map_jump,sizeof(initial_map_jump));
    int rollback=0;
    if(!entry_ok){call6(18,mem,(long)entry,32,base+INITIAL_MAP_ENTRY,0,0);call6(18,mem,(long)padding,128,base+INITIAL_MAP_CAVE,0,0);
        rollback=readmem(mem,base+INITIAL_MAP_ENTRY,after,32)&&same(after,entry,32)
            &&readmem(mem,base+INITIAL_MAP_CAVE,after,128)&&same(after,padding,128);}
    call6(3,mem,0,0,0,0,0);
    output("{\"initial_map32_applied\":");output(entry_ok?"true":"false");
    output(",\"source_matched\":true,\"entry_bytes\":7,\"stub_bytes\":79,\"rollback_verified\":");output(rollback?"true":"false");
    output(",\"original_disk_library_changed\":false,\"game_image_was_not_mapped\":true}\n");finish(entry_ok?0:6);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
