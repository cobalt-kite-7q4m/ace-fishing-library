/* Bounded perf uprobes for source-verified host pthread_mutex_destroy.
 * No ptrace, injected agent, /proc/PID/mem writes, APK or server operations.
 * The kernel installs transient software probes, removed when fds close.
 * One owned game only, or our own forked control; max 180 s / 8192 records.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
static U ids[512],buffers[512],slots,failures,attr[14],records_count;
static long descriptors[512];
static unsigned char directory[32768],record[4096],comm[128];
static char encoded[8193];
static const char *target;
static U target_offset,pmu;
static int trace_mode;
static U context_caller;
static char event_filter[96];
static U control_context[35];
static U control_stack[32];
static U now(void){U t[2]={0,0};call6(228,1,(long)t,0,0,0,0);return t[0];}
static U dec(const char *s){U v=0;for(;*s;s++){if(*s<'0'||*s>'9')finish(2);v=v*10+*s-'0';}return v;}
static void field(const char *key,U value){char *p=text(line,"\"");p=text(p,key);p=text(p,"\":");p=number(p,value);*p=0;output(line);}
__attribute__((used,noinline,optnone)) U af_uprobe_control(U marker){return marker+1;}
static void add(U pid,U tid){
    for(U i=0;i<slots;i++)if(ids[i]==tid)return;if(slots==512)return;
    U index=slots++;ids[index]=tid;descriptors[index]=-1;
    attr[0]=pmu|((U)112<<32);attr[1]=trace_mode?target_offset:0;attr[2]=1;attr[3]=2|4|4096|8192|(trace_mode?1024:0);
    attr[4]=0;attr[5]=(1UL<<6);attr[6]=1;attr[7]=trace_mode?0:(U)target;attr[8]=trace_mode?0:target_offset;
    attr[9]=0;attr[10]=511UL|(255UL<<16);attr[11]=2048;attr[12]=0;attr[13]=0;
    long fd=call6(298,(long)attr,trace_mode?-1:(long)tid,trace_mode?(long)tid:-1,-1,8,0);
    if(fd<0){if(!failures){output("{");field("perf_uprobe_open_errno",(U)-fd);output("}\n");}failures++;return;}
    if(context_caller){char *f=text(event_filter,"caller == ");f=number(f,context_caller);*f=0;
        if(call6(16,fd,0x40082406,(long)event_filter,0,0,0)<0){call6(3,fd,0,0,0,0,0);failures++;return;}}
    long mapped=call6(9,0,36864,3,1,fd,0);
    if(mapped<0&&mapped>=-4095){call6(3,fd,0,0,0,0,0);failures++;return;}
    descriptors[index]=fd;buffers[index]=(U)mapped;
    if(trace_mode){output("{");field("observed_cpu",tid);output(",\"retained_pid_filter\":");char *v=number(line,pid);*v=0;output(line);output("}\n");return;}
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/task/");p=number(p,tid);p=text(p,"/comm");*p=0;
    long names=call6(257,-100,(long)path,0,0,0,0);long n=names>=0?call6(0,names,(long)comm,127,0,0,0):0;
    if(names>=0)call6(3,names,0,0,0,0,0);
    if(n<0)n=0;while(n>0&&(comm[n-1]=='\n'||comm[n-1]=='\r'))n--;comm[n]=0;
    for(U i=0;i<(U)n;i++)if(comm[i]<32||comm[i]=='"'||comm[i]=='\\')comm[i]='_';
    output("{");field("observed_tid",tid);output(",\"thread_name\":\"");output((char*)comm);output("\"}\n");
}
static void discover(U pid){
    if(trace_mode){if(!slots)for(U cpu=0;cpu<4;cpu++)add(pid,cpu);return;}
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/task");*p=0;
    long fd=call6(257,-100,(long)path,65536,0,0,0);if(fd<0)return;
    long n;while((n=call6(217,fd,(long)directory,sizeof(directory),0,0,0))>0){
        for(U off=0;off+19<(U)n;){U size=(U)directory[off+16]|((U)directory[off+17]<<8);if(size<20||off+size>(U)n)break;
            char *s=(char*)directory+off+19;U tid=0;while(*s>='0'&&*s<='9')tid=tid*10+*s++-'0';
            if(!*s&&tid>=pid)add(pid,tid);off+=size;}
    }call6(3,fd,0,0,0,0,0);
}
static void drain(U pid){
    static const char digits[]="0123456789abcdef";
    for(U i=0;i<slots;i++)if(descriptors[i]>=0){
        volatile U *meta=(volatile U*)buffers[i];U head=meta[128],tail=meta[129];__asm__ volatile("lfence":::"memory");
        U offset=meta[130],size=meta[131];if(offset!=4096||size!=32768)continue;
        if(head-tail>size){output("{\"ring_overrun\":true}\n");meta[129]=head;continue;}
        while(head-tail>=8&&records_count<8192){
            unsigned char *data=(unsigned char*)(buffers[i]+offset);
            for(U j=0;j<8;j++)record[j]=data[(tail+j)%size];
            U length=(U)record[6]|((U)record[7]<<8);if(length<8||length>sizeof(record)||length>head-tail)break;
            for(U j=8;j<length;j++)record[j]=data[(tail+j)%size];
            if(trace_mode&&word(record)==9&&length>=24&&word(record+8)!=pid){tail+=length;continue;}
            for(U j=0;j<length;j++){encoded[2*j]=digits[record[j]>>4];encoded[2*j+1]=digits[record[j]&15];}encoded[2*length]=0;
            output("{");field("target_pid",pid);output(",");field("observed_tid",trace_mode&&word(record)==9?word(record+12):ids[i]);
            output(",\"record_hex\":\"");output(encoded);output("\"}\n");tail+=length;records_count++;
        }
        __asm__ volatile("mfence":::"memory");meta[129]=tail;
    }
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=4&&argc!=5&&argc!=6)finish(2);
    if(argc>=5){if(!equal(argv[4],"--arm-context"))finish(2);trace_mode=1;}
    if(argc==6){char *value=argv[5];context_caller=hex(&value);if(*value||context_caller<4096)finish(2);}
    int self=equal(argv[1],"--self-test");pmu=dec(argv[2]);char *arg=argv[3];target_offset=hex(&arg);
    if(*arg||!target_offset||!pmu||pmu>65535)finish(2);
    U pid=0;int control_pipe[2]={-1,-1};
    if(self){
        target="/data/local/tmp/acefishing-fast-probe/af-observe-mutex-destroy";
        if(call6(293,(long)control_pipe,0,0,0,0,0)<0)finish(3);
        long child=call6(57,0,0,0,0,0,0);if(child<0)finish(3);
        if(!child){char ready=0;call6(3,control_pipe[1],0,0,0,0,0);
            if(call6(0,control_pipe[0],(long)&ready,1,0,0,0)!=1)finish(20);
            control_context[0]=0x12345678;control_context[30]=0x123456789abcdef0UL;
            control_stack[1]=0x0123456789abcdefUL;control_context[31]=(U)control_stack;control_context[32]=0x8877665544332211UL;
            register U context __asm__("r14")=(U)control_context;
            __asm__ volatile(""::"r"(context));volatile U got=af_uprobe_control(0x12345678);__asm__ volatile(""::"r"(context));
            call6(231,got==0x12345679?17:19,0,0,0,0,0);finish(17);}pid=child;
    }else{
        pid=dec(argv[1]);if(pid<100||(!trace_mode&&target_offset!=0x96cb0)||(trace_mode&&(pmu!=2||target_offset>65535)))finish(2);
        target="/system/lib64/libc.so";
        char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
        long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
        long n=call6(0,fd,(long)directory,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);directory[n]=0;
        if(!equal((char*)directory,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    }
    discover(pid);output("{");field("initial_threads",slots);output(",");field("open_failures",failures);
    output(",\"regs_mask\":16712191,\"register_count\":17,\"stack_bytes\":2048,\"ptrace_used\":false,\"transient_kernel_uprobes\":true}\n");
    if(self){char ready=1;call6(3,control_pipe[0],0,0,0,0,0);call6(1,control_pipe[1],(long)&ready,1,0,0,0);call6(3,control_pipe[1],0,0,0,0,0);}
    U beginning=now(),last=beginning;
    while(now()-beginning<(self?4UL:180UL)&&records_count<8192){
        drain(pid);if(now()!=last){discover(pid);last=now();}
        if(self){int status=0;long child=call6(61,pid,(long)&status,1,0,0,0);if(child==(long)pid){drain(pid);output("{");field("control_child_wait_status",status);output("}\n");break;}}
        else if(call6(62,pid,0,0,0,0,0)<0){drain(pid);break;}
        U pause[2]={0,10000000};call6(35,(long)pause,0,0,0,0,0);
    }
    for(U i=0;i<slots;i++)if(descriptors[i]>=0){
        if(self){U counter=0;call6(0,descriptors[i],(long)&counter,8,0,0,0);output("{");field("kernel_counter",counter);
            volatile U *meta=(volatile U*)buffers[i];output(",");field("data_head",meta[128]);output(",");field("data_tail",meta[129]);
            output(",");field("data_offset",meta[130]);output(",");field("data_size",meta[131]);output("}\n");}
        call6(11,buffers[i],36864,0,0,0,0);call6(3,descriptors[i],0,0,0,0,0);}
    output("{");field("records_count",records_count);output(",\"observer_finished\":true}\n");finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
