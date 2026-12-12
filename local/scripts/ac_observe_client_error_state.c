/* Read-only, bounded observation of source-verified ARM64 client state.
 * No ptrace, signals, code/data writes, account access, or network operations.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
#include "client_error_state_signature.h"

static char state[4096],previous[4096];
static unsigned char message[512];
static int readmem(long fd,U at,void *out,U n){return call6(17,fd,(long)out,n,at,0,0)==(long)n;}
static int readq(long fd,U at,U *out){return readmem(fd,at,out,8);}
static int samebytes(const unsigned char *a,const unsigned char *b,U n){for(U i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}
static int named(long fd,U klass,const char *name){
    U p=0;unsigned char bytes[32];U n=slen(name)+1;
    return n<=32&&klass>4096&&readq(fd,klass+16,&p)&&readmem(fd,p,bytes,n)&&samebytes(bytes,(const unsigned char*)name,n);
}
static int class_statics(long fd,U variable,const char *name,U *klass,U *statics){
    return readq(fd,variable,klass)&&named(fd,*klass,name)&&readq(fd,*klass+0xb8,statics)&&*statics>4096;
}
static U monotonic_ns(void){U ts[2]={0,0};call6(228,1,(long)ts,0,0,0,0);return ts[0]*1000000000UL+ts[1];}
static char *flag(char *p,const char *key,U value){p=text(p,key);return text(p,value?"true":"false");}
static int original_layout(long mem,U base){
    U guard_var=0,log_var=0;
    return readmem(mem,base+0x4b6dfd8,savebuf,sizeof(original_callback_prefix))
       &&samebytes(savebuf,original_callback_prefix,sizeof(original_callback_prefix))
       &&readq(mem,base+0x6208890,&guard_var)&&guard_var==base+0x650c770
       &&readq(mem,base+0x62d4728,&log_var)&&log_var==base+0x6505370;
}
static int contains(const char *begin,const char *end,const char *needle){
    U n=slen(needle);for(const char *at=begin;at+n<=end;at++)
        if(samebytes((const unsigned char*)at,(const unsigned char*)needle,n))return 1;
    return 0;
}
static U discover_base(long mem,U pid){
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/maps");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)return 0;
    U count=0;while(count<2*1024*1024){long got=call6(0,fd,(long)scanbuf+count,2*1024*1024-count,0,0,0);if(got<1)break;count+=got;}
    call6(3,fd,0,0,0,0,0);scanbuf[count]=0;
    char *at=(char*)scanbuf;
    while(*at){
        char *end=at;while(*end&&*end!='\n')end++;
        if(contains(at,end,"/libil2cpp.so")){
            char *parse=at;U base=hex(&parse);
            if(*parse=='-'){parse++;hex(&parse);while(*parse==' ')parse++;while(*parse&&*parse!=' ')parse++;
                U offset=hex(&parse);if(!offset&&base>=4096&&original_layout(mem,base))return base;}
        }
        at=*end?end+1:end;
    }
    return 0;
}

#ifndef AF_STATE_HELPER_LIBRARY
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=2&&argc!=3)finish(2);
    U pid=0;for(char *p=argv[1];*p;p++){if(*p<'0'||*p>'9')finish(2);pid=pid*10+*p-'0';}
    U base=0;if(argc==3){char *a=argv[2];base=hex(&a);if(*a||base<4096||base%4096)finish(2);}if(pid<100)finish(2);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,0,0,0,0);if(mem<0)finish(3);
    U guard_var=0,begin=monotonic_ns(),last=0;
    if(!base){
        output("{\"waiting_for_original_arm64_layout\":true}\n");
        while(monotonic_ns()-begin<300000000000UL){
            base=discover_base(mem,pid);if(base)break;
            U pause[2]={0,100000000};call6(35,(long)pause,0,0,0,0,0);
        }
    }
    if(!base||!original_layout(mem,base)){
        output("{\"matched_original_arm64_layout\":false}\n");finish(0);
    }
    output("{\"matched_original_arm64_layout\":true,\"game_memory_read_only\":true,\"maximum_seconds\":300}\n");
    output("{\"module_base\":");p=number(line,base);*p=0;output(line);output("}\n");
    readq(mem,base+0x6208890,&guard_var);
    for(U iteration=0;monotonic_ns()-begin<300000000000UL;iteration++){
        if(!readq(mem,base+0x6208890,&guard_var))break;
        U klass=0,statics=0,object=0,kind=0;unsigned char show=0,valid=0,first=0,log_enabled=0;W delay=0,length=0;
        int ready=class_statics(mem,guard_var,"PluginManager",&klass,&statics);
        p=flag(state,"{\"plugin_manager_ready\":",ready);
        if(ready){
            U error=0;
            if(readmem(mem,statics+0x20,&show,1)&&show<=1)p=flag(p,",\"appguard_show_error\":",show);
            if(readq(mem,statics+0x18,&error)){
                p=flag(p,",\"last_error_present\":",error!=0);
                if(error&&readq(mem,error,&kind)&&named(mem,kind,"String")&&readmem(mem,error+16,&length,4)&&length<=256
                   &&readmem(mem,error+20,message,2*(U)length)){
                    static const char digits[]="0123456789abcdef";
                    p=text(p,",\"last_error_utf16le_hex\":\"");
                    for(U j=0;j<2*(U)length;j++){*p++=digits[message[j]>>4];*p++=digits[message[j]&15];}*p++='"';
                }
            }
            if(readq(mem,statics,&object)&&object>4096&&readq(mem,object,&kind)&&named(mem,kind,"PluginManager")
               &&readmem(mem,object+0x74,&valid,1)&&valid<=1&&readmem(mem,object+0x75,&first,1)&&first<=1
               &&readmem(mem,object+0x70,&delay,4)){
                p=flag(p,",\"appguard_valid\":",valid);p=flag(p,",\"check_auth_first\":",first);
                p=text(p,",\"guard_delay_raw_u32\":");p=number(p,delay);
            }
        }
        U d_var=0,d_klass=0,d_static=0;
        if(readq(mem,base+0x62d4728,&d_var)&&class_statics(mem,d_var,"D",&d_klass,&d_static)
           &&readmem(mem,d_static,&log_enabled,1)&&log_enabled<=1)p=flag(p,",\"original_diagnostic_log_enabled\":",log_enabled);
        *p++='}';*p=0;
        U now=monotonic_ns();
        if(!equal(state,previous)||now-last>=5000000000UL){
            output("{\"monotonic_ns\":");p=number(line,now);*p=0;output(line);output(",\"state\":");output(state);output("}\n");
            p=text(previous,state);*p=0;last=now;
        }
        U pause[2]={0,20000000};call6(35,(long)pause,0,0,0,0,0);
    }
    call6(3,mem,0,0,0,0,0);output("{\"observer_finished\":true}\n");finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
#endif
