/* Read only known numeric fight fields from the isolated local game. */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
static void num(U v){char *p=number(line,v);*p=0;output(line);}
static void report_metrics(long mem,U base){
    U var=0,klass=0,statics=0,report=0,list=0,array=0;W count=0;unsigned char active=0;
    if(!readq(mem,base+0x62c2be0,&var)||var!=base+0x6505430
       ||!class_statics(mem,var,"DamageReportV2",&klass,&statics)
       ||!readmem(mem,statics+8,&active,1)||!readq(mem,statics,&report)||report<4096
       ||!readq(mem,report,&klass)||!named(mem,klass,"DamageReportV2"))return;
    output(",\"damage_report\":{\"active\":");output(active?"true":"false");
    U total_bits=0;if(readq(mem,report+0x28,&total_bits)){output(",\"total_fighting_bits\":");num(total_bits);}
    if(active&&readq(mem,report+0x10,&list)&&list>4096&&readmem(mem,list+0x18,&count,4)
       &&count<=20000&&readq(mem,list+0x10,&array)&&array>4096){
        union {double d;U bits;} damage={0},skill={0},buff={0},base_damage_sum={0},other_components={0},
            ordinary_damage={0},ordinary_default={0},ordinary_other={0};int valid=1;W ordinary_count=0,excluded_count=0;
        for(W i=0;i<count;i++){
            U item=0;double applied=0,critical=0,jerk=0,power=0;float raw=0,buff_damage=0,default_damage=0,rod=0,reel=0,badge=0;
            if(!readq(mem,array+0x20+i*8,&item)||item<4096||!readq(mem,item,&klass)
               ||!named(mem,klass,"DamageReportData")||!readmem(mem,item+0x28,&applied,8)
               ||!readmem(mem,item+0x168,&raw,4)||!readmem(mem,item+0xe4,&buff_damage,4)
               ||!readmem(mem,item+0x1c,&default_damage,4)||!readmem(mem,item+0x64,&rod,4)
               ||!readmem(mem,item+0x90,&reel,4)||!readmem(mem,item+0xbc,&badge,4)
               ||!readmem(mem,item+0x180,&critical,8)||!readmem(mem,item+0x1e8,&jerk,8)
               ||!readmem(mem,item+0x278,&power,8)){valid=0;break;}
            damage.d+=applied;skill.d+=(double)raw;buff.d+=(double)buff_damage;
            base_damage_sum.d+=(double)default_damage;
            other_components.d+=(double)rod+(double)reel+(double)badge+(double)buff_damage+(double)raw;
            if(critical==0&&jerk==0&&power==0){
                ordinary_count++;ordinary_damage.d+=applied;ordinary_default.d+=(double)default_damage;
                ordinary_other.d+=(double)rod+(double)reel+(double)badge+(double)buff_damage+(double)raw;
            }else excluded_count++;
        }
        if(valid){output(",\"records\":");num(count);output(",\"recorded_total_damage_bits\":");num(damage.bits);
            output(",\"unscaled_skill_bonus_bits\":");num(skill.bits);
            output(",\"unscaled_buff_bonus_bits\":");num(buff.bits);
            output(",\"unscaled_default_damage_bits\":");num(base_damage_sum.bits);
            output(",\"unscaled_other_components_bits\":");num(other_components.bits);
            output(",\"ordinary_comparison\":{\"records\":");num(ordinary_count);
            output(",\"excluded_critical_jerk_power_records\":");num(excluded_count);
            output(",\"actual_damage_bits\":");num(ordinary_damage.bits);
            output(",\"default_damage_bits\":");num(ordinary_default.bits);
            output(",\"other_components_bits\":");num(ordinary_other.bits);output("}");}
        if(valid&&count){
            output(",\"chart_samples\":[");
            W emitted=0;
            for(W i=0;i<count&&emitted<3;i++){
                U item=0,applied=0;W raw=0,frame_count=0,default_damage=0,fixed=0,base_damage=0;
                if(!readq(mem,array+0x20+i*8,&item)||!readq(mem,item+0x28,&applied)
                   ||!readmem(mem,item+0x168,&raw,4)||!readmem(mem,item+0x30,&frame_count,4)
                   ||!readmem(mem,item+0x1c,&default_damage,4)||!readmem(mem,item+0x20,&fixed,4)
                   ||!readmem(mem,item+0xe4,&base_damage,4))break;
                if(!applied)continue;
                if(emitted++)output(",");
                output("{\"applied_bits\":");num(applied);output(",\"skill_result_bits\":");num(raw);
                output(",\"default_damage_bits\":");num(default_damage);output(",\"fixed_bits\":");num(fixed);
                output(",\"buff_bonus_bits\":");num(base_damage);
                output(",\"frame_count\":");num(frame_count);output("}");
            }
            output("]");
        }
    }
    output("}");
}
static void scalar(long mem,U fields,U offset,U width){
    U obj=0,klass=0,storage=0,array=0,length=0;unsigned char generic=2,bytes[8];
    if(!readq(mem,fields+offset,&obj)||obj<4096||!readq(mem,obj,&klass)
       ||!named(mem,klass,width==8?"FFHOGPLEPPL":"NOFLLCBHKAL")
       ||!readmem(mem,obj+0x20,&generic,1))return;
    output(",\"s");num(offset);output("\":{");
    if(generic){output("\"generic\":true}");return;}
    if(!readq(mem,obj+0x18,&storage)||storage<4096||!readq(mem,storage,&klass)
       ||!named(mem,klass,"EOHGCEJNOAI")||!readq(mem,storage+0x20,&array)||array<4096
       ||!readq(mem,array+0x18,&length)||length!=width||!readmem(mem,array+0x20,bytes,width)){
        output("\"available\":false}");return;
    }
    /* Exact native ELDPCJHJCGD transform reverses the byte array in place.
       Reverse a private copy here; do not modify the running client. */
    U bits=0;for(U i=0;i<width;i++)bits|=(U)bytes[width-1-i]<<(8*i);
    output("\"width\":");num(width);output(",\"bits\":");num(bits);output("}");
}
#ifndef AF_FIGHT_METRICS_LIBRARY
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=2&&argc!=3)finish(2);
    U seconds=0;if(argc==3){for(char *a=argv[2];*a;a++){if(*a<'0'||*a>'9')finish(2);seconds=seconds*10+*a-'0';}if(seconds<1||seconds>55)finish(2);}
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)finish(3);long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);
    if(n<10||!contains((char*)savebuf,(char*)savebuf+n,"ace-local-"))finish(4);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,0,0,0,0);if(mem<0)finish(3);
    U base=discover_base(mem,pid),variable=0,klass=0,fields=0;
    if(!base||!readq(mem,base+0x62e49e0,&variable)||variable!=base+0x650b000
       ||!class_statics(mem,variable,"KAKPHCFOFOE",&klass,&fields))finish(5);
    U deadline=monotonic_ns()+seconds*1000000000UL;
    do {
    output("{\"local_only\":true,\"read_only\":true,\"sample_ns\":");num(monotonic_ns());
    scalar(mem,fields,0xb8,8);scalar(mem,fields,0xc0,8);
    U offsets[]={0x18,0x20,0x28,0x70,0x78,0x80,0x90,0xc8,0xd0,0xd8,0xe0,0xe8,0xf0,0x100,0x108,0x110,0x118,0x120,0x128,0x138,0x140};
    for(U i=0;i<sizeof(offsets)/sizeof(offsets[0]);i++)scalar(mem,fields,offsets[i],4);
    U stats=0,stats_class=0;
    if(readq(mem,fields+0x1d8,&stats)&&stats>4096&&readq(mem,stats,&stats_class)&&named(mem,stats_class,"Season2StatusUser")){
        output(",\"user_stats\":{\"present\":true");
        scalar(mem,stats,0x10,4);scalar(mem,stats,0x18,4);scalar(mem,stats,0x20,4);scalar(mem,stats,0x28,4);output("}");
    }
    report_metrics(mem,base);
    output("}\n");
    if(!seconds||monotonic_ns()>=deadline)break;
    U pause[2]={0,200000000};call6(35,(long)pause,0,0,0,0,0);
    } while(monotonic_ns()<deadline);
    call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
#endif
