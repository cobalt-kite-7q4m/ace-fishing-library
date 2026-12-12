/* Read only the exact FishingManager state wrapper, with failure-stage facts.
 * No calls into game code, input events, keys or account/session fields. */
#define AF_REEL_TRIAL_LIBRARY
#include "ac_local_reel_trial.c"
static void fact(const char *key,U value){output(",\"");output(key);output("\":");num(value);}
static void label(long mem,U obj,const char *key){
    U klass=0,name=0;char text[80]={0};
    if(!readq(mem,obj,&klass)||!readq(mem,klass+0x10,&name)||!readmem(mem,name,text,79))return;
    for(U i=0;i<79&&text[i];i++)if(!((text[i]>='A'&&text[i]<='Z')||(text[i]>='a'&&text[i]<='z')
        ||(text[i]>='0'&&text[i]<='9')||text[i]=='_'||text[i]=='`'))text[i]='_';
    output(",\"");output(key);output("\":\"");output(text);output("\"");
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    if(stack[0]!=2)finish(2);char **argv=(char **)(stack+1);U pid=0;
    for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)finish(3);long n=call6(0,fd,(long)savebuf,10,0,0,0);call6(3,fd,0,0,0,0,0);
    if(n!=10||!samebytes(savebuf,(unsigned char*)"ace-local-",10))finish(4);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,0,0,0,0);if(mem<0)finish(3);
    U base=discover_base(mem,pid),var=0,klass=0,fields=0,obj=0,storage=0,array=0,len=0;
    if(!base||!readq(mem,base+0x6239af0,&var)||var!=base+0x6506b68
       ||!class_statics(mem,var,"FishingManager",&klass,&fields))finish(5);
    output("{\"local_only\":true,\"read_only\":true");
    if(readq(mem,fields,&obj)&&obj>4096){
        label(mem,obj,"state_wrapper_class");unsigned char generic=255;
        if(readmem(mem,obj+0x20,&generic,1))fact("generic_flag",generic);
        if(readq(mem,obj+(generic?0x10:0x18),&storage)&&storage>4096){
            label(mem,storage,"storage_class");
            if(!generic&&readq(mem,storage+0x20,&array)&&array>4096){
                label(mem,array,"array_class");
                if(readq(mem,array+0x18,&len)){fact("array_length",len);
                    if(len==4){W raw=0;if(readmem(mem,array+0x20,&raw,4))fact("little_endian_raw",raw);}}
            }
        }
        W state=999;int known=value32(mem,fields,0,"CHJOHDIGFNI",&state);
        fact("legacy_state_known",known);if(known)fact("legacy_state",state);
        known=fishing_fsm_state(mem,base,&state);
        fact("fsm_state_known",known);if(known)fact("fsm_state",state);
    }else fact("state_wrapper_missing",1);
    output("}\n");call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
