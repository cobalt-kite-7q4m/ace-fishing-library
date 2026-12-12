/* Bounded perf tracepoint observer for one owned game process, or a self-test.
 * Linux 4.19 UAPI: PERF_SAMPLE_TID|TIME|REGS_USER|STACK_USER, x86 registers 0..8.
 * No ptrace, injected code, game-memory writes or kernel setting changes.
 */
#define probe_main unused_collector_main
#define _start unused_collector_start
#include "ac_mem_probe.c"
#undef probe_main
#undef _start
static U ids[512],buffers[512],slots,failures_open,attr[16];
static long descriptors[512];
static unsigned char entries[32768],record[4096];
static char encoded[8193];
static int filter_abort;
static long code_mem=-1;
static U exec_starts[128],exec_ends[128],exec_count,saved_pages[8],saved_count;
static unsigned char code_page[4096];
static void prepare_code(U pid){
    char *p=text(path,"/data/local/tmp/acefishing-fast-probe/perf-exec-");p=number(p,pid);p=text(p,".plan");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)return;
    long n=call6(0,fd,(long)plan,sizeof(plan)-1,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)return;plan[n]=0;p=plan;
    while(*p&&exec_count<128){U begin=hex(&p),end=hex(&p);while(*p&&*p!='\n')p++;if(*p)p++;
        if(begin>=4096&&begin%4096==0&&end>begin){exec_starts[exec_count]=begin;exec_ends[exec_count++]=end;}}
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;code_mem=call6(257,-100,(long)path,0,0,0,0);
}
static void capture_code(U pid,U length){
    if(code_mem<0||word(record)!=9||length<120||*(U*)(record+24)!=2)return;
    U size=*(U*)(record+104);if(size>2048||112+size>length)return;
    for(U off=112;off+8<=112+size&&saved_count<8;off+=8){
        U address=*(U*)(record+off),page=address&~4095UL,valid=0,seen=0;
        for(U j=0;j<exec_count;j++)if(page>=exec_starts[j]&&page+4096<=exec_ends[j])valid=1;
        for(U j=0;j<saved_count;j++)if(saved_pages[j]==page)seen=1;
        if(!valid||seen)continue;saved_pages[saved_count++]=page;
        if(call6(17,code_mem,(long)code_page,4096,page,0,0)!=4096)continue;
        char *p=text(path,"/data/local/tmp/acefishing-fast-probe/perf-code-");p=number(p,pid);p=text(p,"-");p=number(p,page);p=text(p,".bin");*p=0;
        long fd=call6(257,-100,(long)path,1|64|512,0600,0,0);if(fd<0)continue;
        long wrote=call6(1,fd,(long)code_page,4096,0,0,0);call6(3,fd,0,0,0,0,0);
        output("{\"code_page_captured\":");p=number(line,page);*p=0;output(line);output(",\"bytes\":");p=number(line,wrote>0?wrote:0);*p=0;output(line);output("}\n");
    }
}
static U now(void){U ts[2]={0,0};call6(228,1,(long)ts,0,0,0,0);return ts[0];}
static U decimal(const char *a){U v=0;for(;*a;a++){if(*a<'0'||*a>'9')finish(2);v=v*10+*a-'0';}return v;}
static void field(const char *key,U value){char *p=text(line,"\"");p=text(p,key);p=text(p,"\":");p=number(p,value);*p=0;output(line);}
static void add(U tid,U event){
    for(U i=0;i<slots;i++)if(ids[i]==tid)return;
    if(slots==512)return;
    U index=slots++;ids[index]=tid;descriptors[index]=-1;
    attr[0]=2|((U)112<<32);attr[1]=event;attr[2]=1;attr[3]=2|4|4096|8192;
    attr[5]=1UL<<6;attr[6]=1;attr[10]=511;attr[11]=2048;
    long fd=call6(298,(long)attr,tid,-1,-1,8,0);
    if(fd<0){if(!failures_open){output("{");field("perf_open_errno",(U)-fd);output("}\n");}failures_open++;return;}
    if(filter_abort&&call6(16,fd,0x40082406,(long)"sig == 6",0,0,0)<0){call6(3,fd,0,0,0,0,0);failures_open++;return;}
    long mapped=call6(9,0,8192,3,1,fd,0);
    if(mapped<0&&mapped>=-4095){call6(3,fd,0,0,0,0,0);failures_open++;return;}
    descriptors[index]=fd;buffers[index]=(U)mapped;
}
static void discover(U pid,U event){
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/task");*p=0;
    long fd=call6(257,-100,(long)path,65536,0,0,0);if(fd<0)return;
    long n;while((n=call6(217,fd,(long)entries,sizeof(entries),0,0,0))>0){
        for(U off=0;off+19<(U)n;){U size=(U)entries[off+16]|((U)entries[off+17]<<8);if(size<20||off+size>(U)n)break;
            char *name=(char*)entries+off+19;U tid=0;while(*name>='0'&&*name<='9')tid=tid*10+*name++-'0';
            if(!*name&&tid>=pid)add(tid,event);off+=size;}
    }call6(3,fd,0,0,0,0,0);
}
static void drain(U pid){
    static const char digits[]="0123456789abcdef";
    for(U i=0;i<slots;i++)if(descriptors[i]>=0){
        volatile U *meta=(volatile U*)buffers[i];U head=meta[1024/8],tail=meta[1032/8];__asm__ volatile("lfence":::"memory");
        U offset=meta[1040/8],size=meta[1048/8];if(offset!=4096||size!=4096||head-tail>size)continue;
        while(head-tail>=8){
            unsigned char *data=(unsigned char*)(buffers[i]+offset);
            for(U j=0;j<8;j++)record[j]=data[(tail+j)%size];
            U length=(U)record[6]|((U)record[7]<<8);if(length<8||length>sizeof(record)||length>head-tail)break;
            for(U j=8;j<length;j++)record[j]=data[(tail+j)%size];
            if(filter_abort)capture_code(pid,length);
            for(U j=0;j<length;j++){encoded[2*j]=digits[record[j]>>4];encoded[2*j+1]=digits[record[j]&15];}encoded[2*length]=0;
            output("{");field("target_pid",pid);output(",");field("observed_tid",ids[i]);
            output(",\"record_hex\":\"");output(encoded);output("\"}\n");tail+=length;
        }
        __asm__ volatile("mfence":::"memory");meta[1032/8]=tail;
    }
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=3&&argc!=4)finish(2);
    if(argc==4){if(!equal(argv[3],"--only-sigabrt"))finish(2);filter_abort=1;}
    U event=decimal(argv[2]);if(!event||event>65535)finish(2);
    int self=equal(argv[1],"--self-test");U pid=0;
    if(self){
        long child=call6(57,0,0,0,0,0,0);if(child<0)finish(3);
        if(!child){U pause[2]={1,0};call6(35,(long)pause,0,0,0,0,0);call6(231,17,0,0,0,0,0);finish(17);}pid=child;
    }else{
        pid=decimal(argv[1]);if(pid<100)finish(2);
        char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
        long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
        long n=call6(0,fd,(long)entries,512,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);entries[n]=0;
        if(!equal((char*)entries,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    }
    if(!self&&filter_abort)prepare_code(pid);
    discover(pid,event);output("{");field("initial_threads",slots);output(",");field("open_failures",failures_open);
    output(",\"ptrace_used\":false,\"game_memory_writes\":false}\n");
    U beginning=now(),last=beginning;
    while(now()-beginning<(self?3UL:180UL)){
        drain(pid);
        if(now()!=last){discover(pid,event);last=now();}
        if(self){int status=0;long got=call6(61,pid,(long)&status,1,0,0,0);if(got==(long)pid){drain(pid);break;}}
        else if(call6(62,pid,0,0,0,0,0)<0){drain(pid);break;}
        U pause[2]={0,10000000};call6(35,(long)pause,0,0,0,0,0);
    }
    for(U i=0;i<slots;i++)if(descriptors[i]>=0){call6(11,buffers[i],8192,0,0,0,0);call6(3,descriptors[i],0,0,0,0,0);}
    if(code_mem>=0)call6(3,code_mem,0,0,0,0,0);
    output("{\"observer_finished\":true}\n");finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
