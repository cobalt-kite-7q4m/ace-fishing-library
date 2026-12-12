/* Explicit package-local address-layout control. No target code writes.
 * Reserve unused virtual space using a non-fixed mmap hint. Never overwrite
 * existing mappings. The process releases this reservation when it exits.
 */
typedef unsigned long U;
static long sc(long n,long a,long b,long c,long d,long e,long f){
    register long r10 __asm__("r10")=d;
    register long r8 __asm__("r8")=e;
    register long r9 __asm__("r9")=f;
    long out;
    __asm__ volatile("syscall":"=a"(out):"a"(n),"D"(a),"S"(b),"d"(c),"r"(r10),"r"(r8),"r"(r9):"rcx","r11","memory");
    return out;
}
static U len(const char *s){U n=0;while(s[n])n++;return n;}
static int has(const char *p,U n,const char *s){U z=len(s);for(U i=0;i+z<=n;i++){U j=0;while(j<z&&p[i+j]==s[j])j++;if(j==z)return 1;}return 0;}
static char *txt(char *p,const char *s){while(*s)*p++=*s++;return p;}
static char *num(char *p,U n){char b[24];U z=0;do{b[z++]='0'+n%10;n/=10;}while(n);while(z)*p++=b[--z];return p;}
__attribute__((constructor)) static void reserve_address_control(void){
    char args[4096],path[256],line[512];
    long fd=sc(257,-100,(long)"/proc/self/cmdline",0,0,0,0);if(fd<0)return;
    long n=sc(0,fd,(long)args,sizeof(args),0,0,0);sc(3,fd,0,0,0,0,0);if(n<=0)return;
    int control=has(args,(U)n,"--af-address-reserve-control");
    int owned=has(args,(U)n,"--nice-name=com.com2us.acefishing.normal.freefull.google.global.android.common");
    if(!owned&&has(args,(U)n,"com.android.internal.os.WrapperInit")){
        char env[32768];
        fd=sc(257,-100,(long)"/proc/self/environ",0,0,0,0);
        if(fd>=0){long k=sc(0,fd,(long)env,sizeof(env),0,0,0);sc(3,fd,0,0,0,0,0);
            owned=k>0&&has(env,(U)k,"AF_LOCAL_ADDRESS_RESERVE=1");}
    }
    if(!control&&!owned)return;
    U base=0x09000000UL,size=0x07000000UL,pid=(U)sc(39,0,0,0,0,0,0);
    long mapped=sc(9,base,size,0,0x22,-1,0); /* hint only, MAP_PRIVATE|MAP_ANONYMOUS */
    int exact=mapped==(long)base;
    if(!exact&&mapped>0)sc(11,mapped,size,0,0,0,0);
    char *p=txt(path,control?"/data/local/tmp/acefishing-fast-probe/address-reserve-control.json":
        "/data/data/com.com2us.acefishing.normal.freefull.google.global.android.common/files/address-reserve-");
    if(!control){p=num(p,pid);p=txt(p,".json");}*p=0;
    p=txt(line,"{\"pid\":");p=num(p,pid);p=txt(p,",\"base\":150994944,\"bytes\":117440512,\"exact_reservation\":");
    p=txt(p,exact?"true":"false");p=txt(p,",\"mapping_error\":");p=num(p,mapped<0?(U)-mapped:0);
    p=txt(p,",\"existing_mapping_overwritten\":false,\"game_code_written\":false,\"control\":");
    p=txt(p,control?"true":"false");p=txt(p,"}\n");*p=0;
    fd=sc(257,-100,(long)path,1|64|512,0600,0,0);
    if(fd>=0){sc(1,fd,(long)line,p-line,0,0,0);sc(3,fd,0,0,0,0,0);}
}
