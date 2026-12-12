/* Bounded, read-only sys_exit_mmap collector for the owned original game.
 * Four per-CPU perf descriptors; retain only this TGID and len>=64MiB.
 * Actual syscall register preservation is checked using an owned fork child.
 * No ptrace, game-memory writes, injected library, or temporary kernel probes.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
static long descriptors[4]={-1,-1,-1,-1};
static U buffers[4],attr[14],records_count,failures;
static unsigned char record[4096];
static char encoded[8193];
static U now(void){U t[2]={0,0};call6(228,1,(long)t,0,0,0,0);return t[0];}
static U dec(const char *s){U v=0;for(;*s;s++){if(*s<'0'||*s>'9')finish(2);v=v*10+*s-'0';}return v;}
static void field(const char *key,U v){char *p=text(line,"\"");p=text(p,key);p=text(p,"\":");p=number(p,v);*p=0;output(line);}
static void add(U cpu,U event){
    attr[0]=2|((U)112<<32);attr[1]=event;attr[2]=1;attr[3]=2|4|1024|4096;
    attr[5]=1UL<<6;attr[6]=1;attr[10]=511UL|(255UL<<16);
    long fd=call6(298,(long)attr,-1,cpu,-1,8,0);
    if(fd<0){failures++;return;}
    long mapped=call6(9,0,36864,3,1,fd,0);
    if(mapped<0&&mapped>=-4095){call6(3,fd,0,0,0,0,0);failures++;return;}
    descriptors[cpu]=fd;buffers[cpu]=(U)mapped;
}
static void drain(U pid){
    static const char digits[]="0123456789abcdef";
    for(U i=0;i<4;i++)if(descriptors[i]>=0){
        volatile U *meta=(volatile U*)buffers[i];U head=meta[128],tail=meta[129];__asm__ volatile("lfence":::"memory");
        U offset=meta[130],size=meta[131];if(offset!=4096||size!=32768)continue;
        if(head-tail>size){output("{\"ring_overrun\":true}\n");meta[129]=head;continue;}
        while(head-tail>=8&&records_count<4096){
            unsigned char *data=(unsigned char*)(buffers[i]+offset);
            for(U j=0;j<8;j++)record[j]=data[(tail+j)%size];
            U length=(U)record[6]|((U)record[7]<<8);if(length<8||length>sizeof(record)||length>head-tail)break;
            for(U j=8;j<length;j++)record[j]=data[(tail+j)%size];
            if(word(record)==9){
                if(length<28||word(record+8)!=pid){tail+=length;continue;}
                U raw_size=word(record+24),at=28+raw_size;
                if(raw_size>1024||at+8+17*8>length||*(U*)(record+at)!=2){tail+=length;continue;}
                U *regs=(U*)(record+at+8);
                if(regs[4]<67108864){tail+=length;continue;}
            }
            for(U j=0;j<length;j++){encoded[2*j]=digits[record[j]>>4];encoded[2*j+1]=digits[record[j]&15];}encoded[2*length]=0;
            output("{");field("target_pid",pid);output(",\"record_hex\":\"");output(encoded);output("\"}\n");
            tail+=length;records_count++;
        }
        __asm__ volatile("mfence":::"memory");meta[129]=tail;
    }
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char**)(stack+1);if(argc!=3)finish(2);
    U event=dec(argv[2]);if(!event||event>65535)finish(2);
    U pid=0;int self=equal(argv[1],"--self-test"),pipe[2]={-1,-1};
    if(self){
        if(call6(293,(long)pipe,0,0,0,0,0)<0)finish(3);
        long child=call6(57,0,0,0,0,0,0);if(child<0)finish(3);
        if(!child){char ready=0;call6(3,pipe[1],0,0,0,0,0);
            if(call6(0,pipe[0],(long)&ready,1,0,0,0)!=1)finish(20);
            long mapped=call6(9,0,0x6000000,0,0x22,-1,0);
            output("{");field("control_mapping_result",mapped>0?(U)mapped:0);output("}\n");
            if(mapped>0)call6(11,mapped,0x6000000,0,0,0,0);
            call6(231,mapped>0?17:19,0,0,0,0,0);finish(17);}
        pid=(U)child;
    }else{
        pid=dec(argv[1]);if(pid<100)finish(2);
        char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
        long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
        long n=call6(0,fd,(long)scanbuf,512,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);scanbuf[n]=0;
        if(!equal((char*)scanbuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
        fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
        n=fd>=0?call6(0,fd,(long)scanbuf,10,0,0,0):0;if(fd>=0)call6(3,fd,0,0,0,0,0);
        if(n!=10)finish(4);for(U i=0;i<10;i++)if(scanbuf[i]!=(unsigned char)"ace-local-"[i])finish(4);
    }
    for(U cpu=0;cpu<4;cpu++)add(cpu,event);
    output("{");field("target_pid",pid);output(",");field("open_failures",failures);
    output(",\"retained_minimum_bytes\":67108864,\"direct_process_writes\":false,\"transient_kernel_uprobes\":false,\"register_count\":17}\n");
    if(self){char ready=1;call6(3,pipe[0],0,0,0,0,0);call6(1,pipe[1],(long)&ready,1,0,0,0);call6(3,pipe[1],0,0,0,0,0);}
    U start=now();
    while(now()-start<(self?4UL:180UL)&&records_count<4096){
        drain(pid);
        if(self){int status=0;long got=call6(61,pid,(long)&status,1,0,0,0);if(got==(long)pid){drain(pid);output("{");field("control_wait_status",status);output("}\n");break;}}
        else if(call6(62,pid,0,0,0,0,0)<0){drain(pid);break;}
        U pause[2]={0,10000000};call6(35,(long)pause,0,0,0,0,0);
    }
    for(U i=0;i<4;i++)if(descriptors[i]>=0){call6(11,buffers[i],36864,0,0,0,0);call6(3,descriptors[i],0,0,0,0,0);}
    output("{");field("records_count",records_count);output(",\"observer_finished\":true}\n");finish(failures?5:0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
