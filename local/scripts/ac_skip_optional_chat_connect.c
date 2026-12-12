/* Owned reference-client UI only: skip the optional chat startup connection
 * and its completion wait. Account login, resource replies and fishing APIs
 * retain their original behavior. No chat messages or purchase calls are made.
 */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
#include "optional_chat_signature.h"
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=2)finish(2);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,2,0,0,0);if(mem<0)finish(3);
    U base=0,begin=monotonic_ns();
    while(monotonic_ns()-begin<90000000000UL){
        base=discover_base(mem,pid);if(base)break;
        U pause[2]={0,50000000};call6(35,(long)pause,0,0,0,0,0);
    }
    unsigned char first[16],second[16],after[4];
    if(!base||!readmem(mem,base+0x2ac2ce8,first,16)||!samebytes(first,chat_call_original,16)
       ||!readmem(mem,base+0x2ac2cf8,second,16)||!samebytes(second,chat_wait_original,16))finish(5);
    int ok=call6(18,mem,(long)chat_nop,4,base+0x2ac2ce8,0,0)==4
       &&readmem(mem,base+0x2ac2ce8,after,4)&&samebytes(after,chat_nop,4)
       &&call6(18,mem,(long)chat_nop,4,base+0x2ac2cf8,0,0)==4
       &&readmem(mem,base+0x2ac2cf8,after,4)&&samebytes(after,chat_nop,4);
    if(!ok){call6(18,mem,(long)first,4,base+0x2ac2ce8,0,0);call6(18,mem,(long)second,4,base+0x2ac2cf8,0,0);}
    call6(3,mem,0,0,0,0,0);
    output(ok?"{\"optional_chat_skip_readback_verified\":true,\"bytes\":8,\"account_or_resource_logic_changed\":false}\n":"{\"optional_chat_skip_readback_verified\":false}\n");finish(ok?0:6);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
