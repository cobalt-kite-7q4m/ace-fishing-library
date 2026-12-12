/* Bounded UI-only reel trial. Game memory is opened read-only; input goes
 * through the measured local VM touchscreen. Never changes game state bytes. */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
#include "ac_fishing_state_reader.h"
static void num(U v){char *p=number(line,v);*p=0;output(line);}
static int value32(long mem,U fields,U offset,const char *type,W *bits){
    U obj=0,klass=0,storage=0,array=0,len=0;unsigned char generic=2,b[4];
    if(!readq(mem,fields+offset,&obj)||!readq(mem,obj,&klass)||!named(mem,klass,type)
       ||!readmem(mem,obj+0x20,&generic,1)||generic)return 0;
    if(!readq(mem,obj+0x18,&storage)||!readq(mem,storage+0x20,&array)
       ||!readq(mem,array+0x18,&len)||len!=4||!readmem(mem,array+0x20,b,4))return 0;
    *bits=((W)b[0]<<24)|((W)b[1]<<16)|((W)b[2]<<8)|b[3];return 1;
}
struct Event {U sec,usec;unsigned short type,code;int value;};
static void event(long fd,unsigned short type,unsigned short code,int value){
    struct Event e={0,0,type,code,value};call6(1,fd,(long)&e,sizeof(e),0,0,0);
}
static void touch(long fd,int down){
    event(fd,3,47,0);event(fd,3,57,down?42:-1);
    if(down){event(fd,3,53,640);event(fd,3,54,661);event(fd,3,48,5);event(fd,3,58,5);}
    event(fd,0,0,0);
}
#ifndef AF_REEL_TRIAL_LIBRARY
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=3&&argc!=4)finish(2);
    int control=argc==4&&equal(argv[3],"--reel");if(argc==4&&!control)finish(2);
    U seconds=0,pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}
    for(char *a=argv[2];*a;a++){if(*a<'0'||*a>'9')finish(2);seconds=seconds*10+*a-'0';}
    if(pid<100||seconds<1||seconds>55)finish(2);
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)finish(3);long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);
    if(n<10||!contains((char*)savebuf,(char*)savebuf+n,"ace-local-"))finish(4);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,0,0,0,0);if(mem<0)finish(3);
    U base=discover_base(mem,pid),var=0,klass=0,fields=0,fishing=0;
    if(!base)finish(5);
    /* On a fresh process these metadata slots are unresolved until the first
       cast/battle. Wait within the same overall lease instead of failing before
       the observed cast can initialize them. Do not initialize game classes. */
    U start=monotonic_ns(),deadline=start+seconds*1000000000UL;
    while(monotonic_ns()<deadline){
        if(readq(mem,base+0x62af408,&var)&&var==base+0x650fd58
           &&class_statics(mem,var,"VibrationSingleton",&klass,&fields)
           &&readq(mem,base+0x6239af0,&var)&&var==base+0x6506b68
           &&class_statics(mem,var,"FishingManager",&klass,&fishing))break;
        fields=0;fishing=0;U pause[2]={0,20000000};call6(35,(long)pause,0,0,0,0,0);
    }
    if(!fields||!fishing){output("{\"combat_observer_not_initialized_before_deadline\":true}\n");finish(5);}
    long input=-1;if(control){input=call6(257,-100,(long)"/dev/input/event6",1,0,0,0);if(input<0)finish(6);touch(input,0);}
    U lastlog=0,changes=0;int down=0,entered_combat=0;W previous_state=999;
    do {
        if(control){long stop=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/reel-stop",0,0,0,0);if(stop>=0){call6(3,stop,0,0,0,0,0);break;}}
        union {W bits;float f;} tension;W state=999;
        int known=fishing_fsm_state(mem,base,&state);
        if(!known)known=value32(mem,fishing,0,"CHJOHDIGFNI",&state);
        if(!readmem(mem,fields+0x14,&tension.bits,4)||!(tension.f>=0&&tension.f<=1.01f))break;
        if(control){
            if(known&&state>=7&&state<=12)entered_combat=1;
            /* UI controls are recreated between casting/hooking/fighting.
             * A press begun before the combat button exists must not remain
             * latched across that transition. Never reel from unknown state. */
            if(known&&state!=previous_state&&down){touch(input,0);down=0;changes++;}
            int next=down;
            if(!known||state<=6||state>=13)next=0;
            else if(tension.f>0.76f)next=0;
            else if(tension.f<0.52f)next=1;
            if(next!=down){touch(input,next);down=next;changes++;}
            previous_state=known?state:999;
            /* Arming at the previous failure screen is safe: observe until
             * the native retry enters combat, then stop at its terminal state. */
            if(entered_combat&&known&&(state==13||state==14||state==15||state==17))break;
        }
        U now=monotonic_ns();if(now-lastlog>=200000000UL){
            output("{\"elapsed_ms\":");num((now-start)/1000000);output(",\"tension_bits\":");num(tension.bits);
            output(",\"state_known\":");output(known?"true":"false");output(",\"state\":");num(state);
            output(",\"pressed\":");output(down?"true":"false");output(",\"transitions\":");num(changes);output("}\n");lastlog=now;
        }
        U delay[2]={0,20000000};call6(35,(long)delay,0,0,0,0,0);
    }while(monotonic_ns()<deadline);
    if(control){touch(input,0);call6(3,input,0,0,0,0,0);}call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
#endif
