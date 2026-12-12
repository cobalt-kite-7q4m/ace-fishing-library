/* Observe only the two source-proven AppGuard validation quit delegates.
 * Redirect matching delegate function pointers to the game's existing no-op.
 * No native code bytes, authentication replies, APKs or saves are changed.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
#include "cold_quit_signature.h"
static int samebytes(const unsigned char *a,const unsigned char *b,U n){for(U i=0;i<n;i++)if(a[i]!=b[i])return 0;return 1;}
static int readmem(long fd,U at,void *buf,U size){return call6(17,fd,(long)buf,size,at,0,0)==(long)size;}
static int readq(long fd,U at,U *out){return readmem(fd,at,out,8);}
static int named(long fd,U klass,const char *name){U p=0;unsigned char buf[24];U n=slen(name)+1;return klass>4096&&readq(fd,klass+16,&p)&&readmem(fd,p,buf,n)&&samebytes(buf,(const unsigned char*)name,n);}
__attribute__((used,noreturn)) void probe_main(U *stack) {
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=3)finish(2);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}
    char *a=argv[2];U base=hex(&a);if(*a||pid<100||base<4096||base%4096)finish(2);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,2,0,0,0);if(mem<0)finish(3);
    U got=0;W noop=0;
    if(!readq(mem,base+0x62a5158,&got)||got!=base+0x651b110||!readmem(mem,base+0x4b6ea18,&noop,4)||noop!=0xd65f03c0
       ||!readmem(mem,base+0x4a6fd80,savebuf,16)||!samebytes(savebuf,cold_direct_prefix,16)){
        output("{\"matched\":false}\n");finish(0);
    }
    output("{\"matched\":true,\"watch_started\":true}\n");
    U ignored[4]={1,0,0,0};call6(13,1,(long)ignored,0,8,0,0);call6(112,0,0,0,0,0,0);
    U changes=0,observed[2]={0,0};
    for(U iteration=0;iteration<30000;iteration++) {
        if(!readmem(mem,base+0x4b6ea18,&noop,4))break;
        U klass=0,statics=0,target=0;
        if(readq(mem,got,&klass)&&named(mem,klass,"<>c")&&readq(mem,klass+0xb8,&statics)&&statics>4096&&readq(mem,statics,&target)) {
            for(U i=0;i<2;i++) {
                U obj=0,kind=0,owner=0,method=0,invoke=0;
                if(!readq(mem,statics+0x10+i*8,&obj)||obj<4096||!readq(mem,obj,&kind)||!named(mem,kind,"Action")
                   ||!readq(mem,obj+0x20,&owner)||owner!=target||!readq(mem,obj+0x10,&method)||!readq(mem,obj+0x18,&invoke))continue;
                U expected=base+0x4a6fd80+i*8,replacement=base+0x4b6ea18;
                if(observed[i]!=obj) {
                    p=text(line,"{\"delegate_observed\":true,\"callback_index\":");p=number(p,i);
                    p=text(p,",\"object\":");p=number(p,obj);p=text(p,",\"method_ptr\":");p=number(p,method);
                    p=text(p,",\"invoke_impl\":");p=number(p,invoke);p=text(p,",\"expected\":");p=number(p,expected);p=text(p,"}\n");*p=0;output(line);observed[i]=obj;
                }
                U written=0;
                if(method==expected&&call6(18,mem,(long)&replacement,8,obj+0x10,0,0)==8)written++;
                if(invoke==expected&&call6(18,mem,(long)&replacement,8,obj+0x18,0,0)==8)written++;
                if(written){changes+=written;p=text(line,"{\"quit_delegate_pointer_updates\":");p=number(p,written);p=text(p,",\"callback_index\":");p=number(p,i);p=text(p,"}\n");*p=0;output(line);}
            }
        }
        U duration[2]={0,10000000};call6(35,(long)duration,0,0,0,0,0);
    }
    p=text(line,"{\"watch_ended\":true,\"pointer_updates\":");p=number(p,changes);p=text(p,"}\n");*p=0;output(line);
    call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
