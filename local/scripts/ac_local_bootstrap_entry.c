/* A source-pinned local-clone-only entry after accepted first_data.
 * Establish an independent save identity, run the complete original patch/font
 * coroutine, and route its post-font login into the existing data-loading path.
 * Only private runtime code changes; APK/imported saves stay intact.
 */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
#include "local_bootstrap_entry_signature.h"
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=2)finish(2);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    long marker=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(marker<0)finish(3);
    long count=call6(0,marker,(long)savebuf,10,0,0,0);call6(3,marker,0,0,0,0,0);
    if(count!=10||!samebytes(savebuf,(unsigned char*)"ace-local-",10))finish(4);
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
    unsigned char before[LOCAL_ENTRY_SIZE],target[16],after[LOCAL_ENTRY_SIZE],auth[16],auth_after[4];
    unsigned char ui_original[4],stub_original[32],hide[16],ui_after[4],stub_after[32];
    if(!base||!readmem(mem,base+LOCAL_ENTRY_RVA,before,LOCAL_ENTRY_SIZE)||!samebytes(before,local_entry_original,LOCAL_ENTRY_SIZE)
       ||!readmem(mem,base+LOCAL_TARGET_RVA,target,16)||!samebytes(target,local_target_original,16)
       ||!readmem(mem,base+LOCAL_AUTH_RVA,auth,16)||!samebytes(auth,local_auth_original,16)
       ||!readmem(mem,base+LOCAL_UI_READY_RVA,ui_original,4)||!samebytes(ui_original,local_ui_ready_original,4)
       ||!readmem(mem,base+LOCAL_UI_STUB_RVA,stub_original,32)||!samebytes(stub_original,local_ui_stub_original,32)
       ||!readmem(mem,base+LOCAL_UI_HIDE_RVA,hide,16)||!samebytes(hide,local_ui_hide_original,16)){
        output("{\"source_entry_matched\":false}\n");finish(5);
    }
    int ui_ok=call6(18,mem,(long)local_ui_stub_replacement,32,base+LOCAL_UI_STUB_RVA,0,0)==32
       &&readmem(mem,base+LOCAL_UI_STUB_RVA,stub_after,32)&&samebytes(stub_after,local_ui_stub_replacement,32)
       &&call6(18,mem,(long)local_ui_ready_replacement,4,base+LOCAL_UI_READY_RVA,0,0)==4
       &&readmem(mem,base+LOCAL_UI_READY_RVA,ui_after,4)&&samebytes(ui_after,local_ui_ready_replacement,4);
    int auth_ok=ui_ok&&call6(18,mem,(long)local_auth_replacement,4,base+LOCAL_AUTH_RVA,0,0)==4
       &&readmem(mem,base+LOCAL_AUTH_RVA,auth_after,4)&&samebytes(auth_after,local_auth_replacement,4);
    int wrote=auth_ok&&call6(18,mem,(long)local_entry_replacement,LOCAL_ENTRY_SIZE,base+LOCAL_ENTRY_RVA,0,0)==LOCAL_ENTRY_SIZE;
    int verified=wrote&&readmem(mem,base+LOCAL_ENTRY_RVA,after,LOCAL_ENTRY_SIZE)&&samebytes(after,local_entry_replacement,LOCAL_ENTRY_SIZE);
    if(!verified){
        call6(18,mem,(long)before,LOCAL_ENTRY_SIZE,base+LOCAL_ENTRY_RVA,0,0);
        call6(18,mem,(long)auth,4,base+LOCAL_AUTH_RVA,0,0);
        call6(18,mem,(long)ui_original,4,base+LOCAL_UI_READY_RVA,0,0);
        call6(18,mem,(long)stub_original,32,base+LOCAL_UI_STUB_RVA,0,0);
    }
    call6(3,mem,0,0,0,0,0);
    output(verified?"{\"source_entry_matched\":true,\"local_entry_write_verified\":true,\"local_worldmap_ready_adapter_verified\":true,\"worldmap_adapter_bytes\":36,\"bytes\":88,\"post_font_local_route_bytes\":4,\"execution_verified\":false}\n":"{\"local_entry_write_verified\":false}\n");finish(verified?0:6);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
