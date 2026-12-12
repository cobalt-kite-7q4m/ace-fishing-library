/* Source-verified numeric tension feedback plus ordinary touchscreen input.
 * Opens the owned original-account game memory read-only. Releases input on
 * completion, stop request, state transition, or its bounded 95-second limit.
 */
#define AF_REEL_TRIAL_LIBRARY
#include "ac_local_reel_trial.c"
#include "ac_reference_native_guard.h"
__attribute__((used,noreturn)) void probe_main(U *stack){
    if(stack[0]!=2)finish(2);char **argv=(char **)(stack+1);U pid=0;
    for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}
    long mem=reference_mem(pid,0);if(mem<0)finish(4);
    U base=discover_base(mem,pid);if(!base||!reference_entry(mem,base))finish(5);
    U var=0,klass=0,fields=0,fishing=0,begin=monotonic_ns();
    long input=call6(257,-100,(long)"/dev/input/event6",1,0,0,0);if(input<0)finish(6);
    int down=0;touch(input,0);U transitions=0,last=0;
    while(monotonic_ns()-begin<95000000000UL){
        if(call6(21,(long)"/data/local/tmp/acefishing-fast-probe/reference-reel-stop",0,0,0,0,0)==0)break;
        if(!reference_entry(mem,base))break;
        if(!fields||!fishing){
            if(readq(mem,base+0x62af408,&var)&&var==base+0x650fd58)
                class_statics(mem,var,"VibrationSingleton",&klass,&fields);
            if(readq(mem,base+0x6239af0,&var)&&var==base+0x6506b68)
                class_statics(mem,var,"FishingManager",&klass,&fishing);
        }
        if(fields&&fishing){
            union{W bits;float f;} meter;W state=999;
            int known=value32(mem,fishing,0,"CHJOHDIGFNI",&state);
            if(!readmem(mem,fields+0x14,&meter.bits,4)||!(meter.f>=0&&meter.f<=1.01f))break;
            int next=down;
            if(known&&(state==1||state==3||state>=13))next=0;
            else if(meter.f>.76f)next=0;
            else if(meter.f<.52f)next=1;
            if(next!=down){touch(input,next);down=next;transitions++;}
            if(known&&(state==13||state==14||state==15||state==17))break;
            U now=monotonic_ns();if(now-last>=200000000UL){
                output("{\"elapsed_ms\":");num((now-begin)/1000000);
                output(",\"state\":");num(state);output(",\"tension_bits\":");num(meter.bits);
                output(",\"pressed\":");output(down?"true":"false");output("}\n");last=now;
            }
        }
        U pause[2]={0,20000000};call6(35,(long)pause,0,0,0,0,0);
    }
    touch(input,0);call6(3,input,0,0,0,0,0);call6(3,mem,0,0,0,0,0);
    output("{\"input_released\":true,\"game_memory_read_only\":true,\"input_transitions\":");num(transitions);output("}\n");finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
