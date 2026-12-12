/* One bounded ordinary default-damage trial on the owned reference VM.
 * No inventory, currency, or transport code changes. Original local damage
 * detail collection is temporarily enabled for numeric evidence. Damage and
 * diagnostic code bytes restore after 120 seconds, then request game exit because translated
 * execution can outlive a memory restoration. The host also force-stops it.
 */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
#include "ac_reference_native_guard.h"
#include "local_damage_trial_signature.h"
#include "reference-diagnostic-init-signature.h"
__attribute__((used,noreturn)) void probe_main(U *stack){
    if(stack[0]!=3)finish(2);char **argv=(char **)(stack+1);U pid=0;
    for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}
    int apply=equal(argv[2],"2"),inspect=equal(argv[2],"0");if(!apply&&!inspect)finish(2);
    long mem=reference_mem(pid,apply);if(mem<0)finish(4);
    U base=discover_base(mem,pid);unsigned char bytes[sizeof(damage_original_context)],setter[sizeof(damage_setter_guard)];
    if(!base||!reference_entry(mem,base)||!readmem(mem,base+DAMAGE_CONTEXT_RVA,bytes,sizeof(bytes))
       ||!samebytes(bytes,damage_original_context,sizeof(bytes))
       ||!readmem(mem,base+DAMAGE_SETTER_RVA,setter,sizeof(setter))||!samebytes(setter,damage_setter_guard,sizeof(setter)))finish(5);
    unsigned char init_code[sizeof(diagnostic_init_original)];
    if(!readmem(mem,base+DIAG_CONTEXT_RVA,init_code,sizeof(init_code))
       ||!samebytes(init_code,diagnostic_init_original,sizeof(init_code)))finish(5);
    output("{\"owned_reference\":true,\"original_account_entry_matched\":true,\"original_damage_bytes_matched\":true}\n");
    if(inspect){call6(3,mem,0,0,0,0,0);finish(0);}
    const U offset=DAMAGE_PATCH_RVA-DAMAGE_CONTEXT_RVA;
    int wrote=call6(18,mem,(long)(damage_double_context+offset),4,base+DAMAGE_PATCH_RVA,0,0)==4
        &&readmem(mem,base+DAMAGE_PATCH_RVA,bytes,4)&&samebytes(bytes,damage_double_context+offset,4);
    if(!wrote){call6(18,mem,(long)(damage_original_context+offset),4,base+DAMAGE_PATCH_RVA,0,0);finish(6);}
    output("{\"double_default_damage_bytes_verified\":true,\"maximum_seconds\":120,\"translated_execution_verified\":false}\n");
    int init_wrote=call6(18,mem,(long)diagnostic_init_nop,4,base+DIAG_PATCH_RVA,0,0)==4
        &&readmem(mem,base+DIAG_PATCH_RVA,init_code,4)&&samebytes(init_code,diagnostic_init_nop,4);
    if(!init_wrote){
        call6(18,mem,(long)(damage_original_context+offset),4,base+DAMAGE_PATCH_RVA,0,0);
        call6(18,mem,(long)(diagnostic_init_original+12),4,base+DIAG_PATCH_RVA,0,0);
        call6(62,pid,15,0,0,0,0);finish(6);
    }
    output("{\"original_chart_initialization_enabled\":true,\"diagnostic_code_bytes\":4}\n");
    U begin=monotonic_ns(),trace_statics=0;unsigned char trace_original=0;int trace_changed=0,trace_seen=0;
    while(monotonic_ns()-begin<120000000000UL){
        if(call6(21,(long)"/data/local/tmp/acefishing-fast-probe/reference-damage-stop",0,0,0,0,0)==0)break;
        if(!trace_seen){
            /* CastingState.Enter calls Init before waiting for a bite.
             * The temporary initialization gate creates a valid chart first;
             * now enable its original setters while the cast is still waiting.
             */
            U var=0,klass=0,instance=0,current=0;unsigned char active=255;
            if(readq(mem,base+0x62c2be0,&var)&&var==base+0x6505430
               &&class_statics(mem,var,"DamageReportV2",&klass,&trace_statics)
               &&readq(mem,trace_statics,&instance)&&instance>4096&&readq(mem,instance,&klass)
               &&named(mem,klass,"DamageReportV2")
               &&readq(mem,instance+0x1b0,&current)&&current>4096&&readq(mem,current,&klass)
               &&named(mem,klass,"DamageReportData")
               &&readmem(mem,trace_statics+8,&active,1)&&active<=1){
                trace_original=active;unsigned char enabled=1;
                if(active||(call6(18,mem,(long)&enabled,1,trace_statics+8,0,0)==1
                   &&readmem(mem,trace_statics+8,&active,1)&&active==1)){
                    trace_seen=1;trace_changed=trace_original==0;
                    output(trace_changed?"{\"original_local_damage_details_enabled\":true,\"diagnostic_flag_changed\":true}\n":
                        "{\"original_local_damage_details_enabled\":true,\"diagnostic_flag_changed\":false}\n");
                }
            }
        }
        U pause[2]={0,100000000};call6(35,(long)pause,0,0,0,0,0);
    }
    int trace_restored=!trace_changed;
    if(trace_changed){unsigned char check=255;
        trace_restored=call6(18,mem,(long)&trace_original,1,trace_statics+8,0,0)==1
            &&readmem(mem,trace_statics+8,&check,1)&&check==trace_original;
    }
    output(trace_restored?"{\"original_diagnostic_flag_restored\":true}\n":"{\"original_diagnostic_flag_restored\":false}\n");
    int init_restored=call6(18,mem,(long)(diagnostic_init_original+12),4,base+DIAG_PATCH_RVA,0,0)==4
        &&readmem(mem,base+DIAG_PATCH_RVA,init_code,4)&&samebytes(init_code,diagnostic_init_original+12,4);
    output(init_restored?"{\"original_diagnostic_init_bytes_restored\":true}\n":"{\"original_diagnostic_init_bytes_restored\":false}\n");
    int restored=call6(18,mem,(long)(damage_original_context+offset),4,base+DAMAGE_PATCH_RVA,0,0)==4
        &&readmem(mem,base+DAMAGE_PATCH_RVA,bytes,4)&&samebytes(bytes,damage_original_context+offset,4);
    output(restored?"{\"original_damage_bytes_restored\":true":"{\"original_damage_bytes_restored\":false");
    int still_live=readmem(mem,base+DAMAGE_SETTER_RVA,setter,sizeof(setter))
        &&samebytes(setter,damage_setter_guard,sizeof(setter));
    int exit_requested=still_live&&call6(62,pid,15,0,0,0,0)==0;
    output(exit_requested?",\"game_exit_requested\":true}\n":",\"game_exit_requested\":false}\n");
    call6(3,mem,0,0,0,0,0);finish(restored&&init_restored&&trace_restored?0:7);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
