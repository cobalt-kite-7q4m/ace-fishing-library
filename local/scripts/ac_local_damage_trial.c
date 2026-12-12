/* Temporary, four-byte ordinary BASE continuous damage experiment. The owned clone
 * must already have its independent local bootstrap. Never changes an APK,
 * account, inventory, protocol, reporting path or anti-tamper routine.
 * Restores bytes after at most 55 seconds; restart ends translated execution.
 */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
#include "local_bootstrap_entry_signature.h"
#include "local_damage_trial_signature.h"
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=3)finish(2);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}
    int apply=equal(argv[2],"2"),restore=equal(argv[2],"1");
    if(pid<100||(!apply&&!restore&&!equal(argv[2],"0")))finish(2);
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)finish(3);long n=call6(0,fd,(long)savebuf,10,0,0,0);call6(3,fd,0,0,0,0,0);
    if(n!=10||!samebytes(savebuf,(unsigned char*)"ace-local-",10))finish(4);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,apply||restore?2:0,0,0,0);if(mem<0)finish(3);
    U base=discover_base(mem,pid);unsigned char entry[LOCAL_ENTRY_SIZE],context[sizeof(damage_original_context)],setter[sizeof(damage_setter_guard)];
    if(!base||!readmem(mem,base+LOCAL_ENTRY_RVA,entry,sizeof(entry))||!samebytes(entry,local_entry_replacement,sizeof(entry))
       ||!readmem(mem,base+DAMAGE_SETTER_RVA,setter,sizeof(setter))||!samebytes(setter,damage_setter_guard,sizeof(setter))
       ||!readmem(mem,base+DAMAGE_CONTEXT_RVA,context,sizeof(context))
       ||(!samebytes(context,damage_original_context,sizeof(context))&&!samebytes(context,damage_double_context,sizeof(context))))finish(5);
    output("{\"local_only\":true,\"source_and_local_bootstrap_matched\":true,\"currently_doubled\":");
    output(samebytes(context,damage_double_context,sizeof(context))?"true":"false");output("}\n");
    const U patch_offset=DAMAGE_PATCH_RVA-DAMAGE_CONTEXT_RVA;
    const unsigned char *target=apply?damage_double_context+patch_offset:damage_original_context+patch_offset;
    if(apply||restore){
        if(call6(18,mem,(long)target,4,base+DAMAGE_PATCH_RVA,0,0)!=4
           ||!readmem(mem,base+DAMAGE_PATCH_RVA,context,4)||!samebytes(context,target,4))finish(6);
        output(apply?"{\"double_damage_bytes_verified\":true,\"maximum_seconds\":55,\"execution_verified\":false}\n":"{\"original_bytes_restored\":true,\"execution_restored_requires_fresh_process\":true}\n");
    }
    if(apply){
        U start=monotonic_ns();
        while(monotonic_ns()-start<55000000000UL){
            fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/damage-trial-stop",0,0,0,0);
            if(fd>=0){call6(3,fd,0,0,0,0,0);break;}
            U pause[2]={0,100000000};call6(35,(long)pause,0,0,0,0,0);
        }
        int restored=call6(18,mem,(long)(damage_original_context+patch_offset),4,base+DAMAGE_PATCH_RVA,0,0)==4
            &&readmem(mem,base+DAMAGE_PATCH_RVA,context,4)&&samebytes(context,damage_original_context+patch_offset,4);
        output(restored?"{\"original_bytes_restored\":true,\"execution_restored_requires_fresh_process\":true}\n":"{\"original_bytes_restored\":false}\n");
        call6(3,mem,0,0,0,0,0);finish(restored?0:7);
    }
    call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
