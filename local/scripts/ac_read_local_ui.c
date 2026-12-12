/* Read UI locks, popup types and tutorial status from the isolated local client.
 * Outputs only built-in type names, counters and completion status. No writes.
 */
#define AF_STATE_HELPER_LIBRARY
#include "ac_observe_client_error_state.c"
#include "local_unity_object_layout_signature.h"
static void num(U v){char *p=number(line,v);*p=0;output(line);}
static void field(long mem,U obj,U off,U width,const char *key){
    U value=0;if(!readmem(mem,obj+off,&value,width))finish(5);
    output(",\"");output(key);output("\":");num(value);
}
static void pointer_state(long mem,U ui){
    U array=0,bounds=0,length=0;W rows=0,columns=0;
    if(!readq(mem,ui+0x88,&array)||array<4096||!readq(mem,array+0x10,&bounds)||bounds<4096
       ||!readq(mem,array+0x18,&length)||length>256
       ||!readmem(mem,bounds,&rows,4)||rows>8
       ||!readmem(mem,bounds+0x10,&columns,4)||columns<1||columns>32
       ||length!=(U)rows*columns)return;
    output(",\"pointer_samples\":[");
    for(W i=0;i<rows;i++){
        if(i)output(",");
        U item=array+0x20+(U)i*columns*0xc0,target=0,klass=0,name=0;
        char label[80]={0};
        output("{\"camera_index\":");num(i);
        /* POINTER_INFO is a value type: metadata offsets include a 16-byte
         * boxed header, absent in this inline 0xc0-byte array element. */
        field(mem,item,0x18,4,"event");
        field(mem,item,0x4c,4,"screen_x_f32_bits");
        field(mem,item,0x50,4,"screen_y_f32_bits");
        field(mem,item,0xb0,4,"layer_mask");
        field(mem,item,0xa4,4,"ray_depth_f32_bits");
        field(mem,item,0x44,4,"hit_collider_instance_id");
        U camera=0,native=0;
        if(readq(mem,item+8,&camera)&&camera>4096&&readq(mem,camera,&klass)
           &&named(mem,klass,"Camera")&&readq(mem,camera+0x10,&native)){
            output(",\"camera_native_alive\":");output(native?"true":"false");
        }
        field(mem,item,0x74,4,"ray_origin_x_f32_bits");
        field(mem,item,0x78,4,"ray_origin_y_f32_bits");
        field(mem,item,0x7c,4,"ray_origin_z_f32_bits");
        field(mem,item,0x80,4,"ray_direction_x_f32_bits");
        field(mem,item,0x84,4,"ray_direction_y_f32_bits");
        field(mem,item,0x88,4,"ray_direction_z_f32_bits");
        if(readq(mem,item+0xa8,&target)&&target>4096&&readq(mem,target,&klass)
           &&readq(mem,klass+0x10,&name)&&readmem(mem,name,label,79)){
            for(U j=0;j<79&&label[j];j++)if(!((label[j]>='A'&&label[j]<='Z')
                ||(label[j]>='a'&&label[j]<='z')||(label[j]>='0'&&label[j]<='9')
                ||label[j]=='_'||label[j]=='`'))label[j]='_';
            output(",\"target_type\":\"");output(label);output("\"");
        }
        output("}");
    }
    output("]");
}
static void aquarium_limits(long mem,U base){
    U var=0,klass=0,statics=0;
    if(!readq(mem,base+0x62c7b60,&var)||var!=base+0x6503f10
       ||!class_statics(mem,var,"AquariumInfo",&klass,&statics))return;
    U offsets[]={0x18,0x20};const char *keys[]={"aquarium_max_slots","aquarium_slot_increment"};
    for(U i=0;i<2;i++){
        U obj=0,storage=0,array=0,len=0;unsigned char generic=1,bytes[4];
        if(!readq(mem,statics+offsets[i],&obj)||obj<4096||!readq(mem,obj,&klass)||!named(mem,klass,"CHJOHDIGFNI")
           ||!readmem(mem,obj+0x20,&generic,1)||generic||!readq(mem,obj+0x18,&storage)||storage<4096
           ||!readq(mem,storage+0x20,&array)||array<4096||!readq(mem,array+0x18,&len)||len!=4
           ||!readmem(mem,array+0x20,bytes,4))continue;
        output(",\"");output(keys[i]);output("\":");
        num(((W)bytes[0]<<24)|((W)bytes[1]<<16)|((W)bytes[2]<<8)|bytes[3]);
    }
}
static void engine_identity_layout(long mem,U base){
    U var=0,klass=0,statics=0;W offset=0;
    /* Object.GetInstanceID 0x4af8dd4 reads this initialized engine-provided
     * offset before reading a native Unity object's ID. Do not guess it. */
    if(readq(mem,base+0x621fa90,&var)&&var==base+0x650c0a0
       &&class_statics(mem,var,"Object",&klass,&statics)
       &&readmem(mem,statics,&offset,4)&&offset>=4&&offset<=0x100){
        output(",\"native_object_instance_id_offset\":");num(offset);
    }
    U cache_offsets[]={0x67244b8,0x6724738,0x6724770,0x6724760};
    const char *keys[]={"component_gameobject_icall","instance_id_offset_icall","find_instance_icall","object_name_icall"};
    for(U i=0;i<4;i++)field(mem,base,cache_offsets[i],8,keys[i]);
}
static int engine_signature(long mem,U base,U rva,const unsigned char *bytes,U size){
    return size<=sizeof(savebuf)&&readmem(mem,base+rva,savebuf,size)&&samebytes(savebuf,bytes,size);
}
static U instance_hash_lookup(long mem,U unity,W key){
    U global=0,table=0,entries=0,again=0,entries_after=0;W mask=0,mask_after=0;
    if(!readq(mem,unity+0x10d7850,&global)||global<4096
       ||!readq(mem,global,&table)||table<4096||!readq(mem,table,&entries)||entries<4096
       ||!readmem(mem,table+8,&mask,4)||mask>0x7ffff8||(mask&7))return 0;
    U slots=((U)mask>>3)+1;
    if(slots&(slots-1))return 0;
    /* Original Unity lookup 0xffef0. All hash arithmetic is uint32. The
     * mask uses 8-byte index units; each slot occupies 24 bytes. */
    W h=key+(key<<12)+0x7ed55d16U;
    h^=h>>19;h^=0xc761c23cU;h+=h<<5;
    h=(h+0xe9f8cc1dU)^(0xaccf6200U+(h<<9));
    h+=h<<3;h+=0xfd7046c5U;h^=h>>16;h^=0xb55a4f09U;
    W index=h&mask,expected=h&0xfffffffcU,step=8;
    for(U i=0;i<256&&i<slots;i++){
        U entry=entries+3*(U)index,object=0;W flag=0,stored=0;
        if(!readmem(mem,entry,&flag,4))return 0;
        if(flag==expected&&readmem(mem,entry+8,&stored,4)&&stored==key){
            if(!readq(mem,entry+0x10,&object)||object<4096)return 0;
            if(!readq(mem,global,&again)||again!=table
               ||!readq(mem,table,&entries_after)||entries_after!=entries
               ||!readmem(mem,table+8,&mask_after,4)||mask_after!=mask)return 0;
            return object;
        }
        if(flag==0xffffffffU)return 0;
        index=(index+step)&mask;step+=8;
    }
    return 0;
}
static U native_wrapper(long mem,U native,const char *type){
    U managed=0,klass=0,cached=0;W kind=0;
    if(native<4096||!readmem(mem,native+0x20,&kind,4)||kind!=2
       ||!readq(mem,native+0x28,&managed)||managed<4096
       ||!readq(mem,managed,&klass)||!named(mem,klass,type)
       ||!readq(mem,managed+0x10,&cached)||cached!=native)return 0;
    return managed;
}
static void hit_owner_identity(long mem,U base,U ui){
    U component_call=0,find_call=0,unity=0,pointers=0,collider=0;
    if(!readq(mem,base+0x67244b8,&component_call)||component_call<UNITY_COMPONENT_GAMEOBJECT_RVA)return;
    unity=component_call-UNITY_COMPONENT_GAMEOBJECT_RVA;
    if(unity%4096||!readq(mem,base+0x6724770,&find_call)||find_call!=unity+UNITY_FIND_INSTANCE_RVA
       ||!engine_signature(mem,unity,UNITY_COMPONENT_GAMEOBJECT_RVA,unity_component_gameobject_signature,sizeof(unity_component_gameobject_signature))
       ||!engine_signature(mem,unity,UNITY_FIND_INSTANCE_RVA,unity_find_instance_signature,sizeof(unity_find_instance_signature))
       ||!engine_signature(mem,unity,UNITY_INSTANCE_LOOKUP_RVA,unity_instance_lookup_signature,sizeof(unity_instance_lookup_signature))
       ||!engine_signature(mem,unity,UNITY_NATIVE_WRAPPER_RVA,unity_native_wrapper_signature,sizeof(unity_native_wrapper_signature)))return;
    W id=0;
    if(!readq(mem,ui+0x88,&pointers)||pointers<4096||!readmem(mem,pointers+0x20+0x44,&id,4)||!id)return;
    output(",\"engine_object_lookup_code_verified\":true");
    collider=instance_hash_lookup(mem,unity,id);
    if(!collider){output(",\"hit_instance_lookup_found\":false");return;}
    output(",\"hit_instance_lookup_found\":true");
    const char *collider_types[]={"BoxCollider","MeshCollider","SphereCollider","CapsuleCollider"};
    int typed=0;
    for(U i=0;i<4;i++)if(native_wrapper(mem,collider,collider_types[i])){
        output(",\"hit_collider_type\":\"");output(collider_types[i]);output("\"");typed=1;break;
    }
    if(!typed)return;
    U owner=0;
    /* Original Component.get_gameObject native body loads component+0x30. */
    if(!readq(mem,collider+0x30,&owner)||!native_wrapper(mem,owner,"GameObject"))return;
    output(",\"hit_owner_gameobject_verified\":true");
    U var=0,klass=0,statics=0,map=0,touch=0,touch_native=0,touch_owner=0;
    if(!readq(mem,base+0x621b0a8,&var)||var!=base+0x6510090
       ||!class_statics(mem,var,"WorldMapUI",&klass,&statics)
       ||!readq(mem,statics+0x10,&map)||map<4096
       ||!readq(mem,map+0x20,&touch)||touch<4096||!readq(mem,touch,&klass))return;
    U label_ptr=0;char label[80]={0};
    if(readq(mem,klass+0x10,&label_ptr)&&readmem(mem,label_ptr,label,79)){
        for(U j=0;j<79&&label[j];j++)if(!((label[j]>='A'&&label[j]<='Z')
            ||(label[j]>='a'&&label[j]<='z')||(label[j]>='0'&&label[j]<='9')||label[j]=='_'))label[j]='_';
        output(",\"worldmap_touch_lock_component_type\":\"");output(label);output("\"");
    }
    if((!named(mem,klass,"SimpleSprite")&&!named(mem,klass,"Sprite")&&!named(mem,klass,"UIButton"))
       ||!readq(mem,touch+0x10,&touch_native)||touch_native<4096
       ||!readq(mem,touch_native+0x30,&touch_owner)||touch_owner<4096)return;
    output(",\"hit_owner_is_worldmap_touch_lock\":");output(owner==touch_owner?"true":"false");
    field(mem,touch,0x209,1,"worldmap_touch_lock_hidden");
    if(named(mem,klass,"UIButton"))field(mem,touch,0x428,1,"worldmap_touch_lock_control_enabled");
}
static void worldmap_state(long mem,U base,U ui){
    U var=0,klass=0,statics=0,obj=0;
    /* WorldMapUI.Awake 0x45b90a0 assigns static Instance at +0x10.
     * Native metadata field offsets and class usage are independently pinned. */
    if(!readq(mem,base+0x621b0a8,&var)||var!=base+0x6510090
       ||!class_statics(mem,var,"WorldMapUI",&klass,&statics)
       ||!readq(mem,statics+0x10,&obj)||obj<4096||!readq(mem,obj,&klass)
       ||!named(mem,klass,"WorldMapUI"))return;
    field(mem,obj,0xa4,1,"worldmap_guide_mode");
    field(mem,obj,0xa5,1,"worldmap_valid_input");
    field(mem,obj,0xd8,1,"worldmap_init_complete");
    field(mem,obj,0x130,4,"worldmap_page_state");
    U camera=0,native=0,pointers=0,input_camera=0;
    if(readq(mem,obj+0x80,&camera)&&camera>4096&&readq(mem,camera,&klass)
       &&named(mem,klass,"Camera")&&readq(mem,camera+0x10,&native)){
        output(",\"worldmap_camera_native_alive\":");output(native?"true":"false");
        if(readq(mem,ui+0x88,&pointers)&&pointers>4096&&readq(mem,pointers+0x28,&input_camera)){
            output(",\"worldmap_camera_matches_first_input_camera\":");output(camera==input_camera?"true":"false");
        }
    }
}
static void tutorial_state(long mem,U base){
    U var=0,klass=0,statics=0,obj=0,str=0;W len=0;unsigned short chars[17]={0};
    if(readq(mem,base+0x6263f60,&var)&&var==base+0x650f408
       &&class_statics(mem,var,"TutorialRewardInfo",&klass,&statics)
       &&readq(mem,statics,&obj)&&obj>4096&&readq(mem,obj,&klass)&&named(mem,klass,"TutorialRewardInfo")
       &&readq(mem,obj+0x18,&str)&&str>4096&&readmem(mem,str+0x10,&len,4)&&len<=17
       &&readmem(mem,str+0x14,chars,len*2)){
        const char *done="Tut_Step_complete";int complete=len==17;
        for(W i=0;i<len;i++)if(chars[i]!=(unsigned char)done[i])complete=0;
        output(",\"tutorial_reward_complete\":");output(complete?"true":"false");
        output(",\"tutorial_id_length\":");num(len);
    }
    if(readq(mem,base+0x62e3e68,&var)&&var==base+0x650fb00
       &&class_statics(mem,var,"UserInfo",&klass,&statics)&&readq(mem,statics+0x3d0,&obj)
       &&obj>4096&&readq(mem,obj,&klass)&&named(mem,klass,"CHJOHDIGFNI")){
        unsigned char generic=1,bytes[4];U storage=0,array=0,array_len=0;
        if(readmem(mem,obj+0x20,&generic,1)&&!generic&&readq(mem,obj+0x18,&storage)
           &&storage>4096&&readq(mem,storage+0x20,&array)&&array>4096
           &&readq(mem,array+0x18,&array_len)&&array_len==4&&readmem(mem,array+0x20,bytes,4)){
            output(",\"current_in_game_tutorial\":");
            num(((W)bytes[0]<<24)|((W)bytes[1]<<16)|((W)bytes[2]<<8)|bytes[3]);
        }
    }
    if(readq(mem,base+0x624fdc0,&var)&&var==base+0x650cf40
       &&class_statics(mem,var,"PopupQuickMenuCamera",&klass,&statics)
       &&readq(mem,statics,&obj)&&obj>4096&&readq(mem,obj,&klass)&&named(mem,klass,"PopupQuickMenuCamera")){
        field(mem,obj,0xc8,4,"quick_menu_scene");
        field(mem,obj,0xe0,4,"quick_menu_tutorial_sequence");
        field(mem,obj,0xe4,4,"quick_menu_tutorial_step");
    }
}
static void npc_dialog_state(long mem,U base){
    U var=0,klass=0,statics=0,obj=0,native=0;
    /* NPC_Dialog.Awake 0x2573e34 publishes Instance at static offset 0.
     * Field offsets are checked against the restored metadata registration. */
    U npc_stage=0;
    if(readq(mem,base+0x6239770,&var)&&var==base+0x650bcf0){
        npc_stage=1;
        if(class_statics(mem,var,"NPC_Dialog",&klass,&statics)){
            npc_stage=2;
            if(readq(mem,statics,&obj)&&obj>4096)npc_stage=3;
        }
    }
    output(",\"npc_observation_stage\":");num(npc_stage);
    if(readq(mem,base+0x6239770,&var)&&var==base+0x650bcf0
       &&class_statics(mem,var,"NPC_Dialog",&klass,&statics)
       &&readq(mem,statics,&obj)&&obj>4096&&readq(mem,obj,&klass)){
        U name=0;char label[80]={0};
        if(readq(mem,klass+0x10,&name)&&readmem(mem,name,label,79)){
            for(U j=0;j<79&&label[j];j++)if(!((label[j]>='A'&&label[j]<='Z')
                ||(label[j]>='a'&&label[j]<='z')||(label[j]>='0'&&label[j]<='9')||label[j]=='_'))label[j]='_';
            output(",\"npc_instance_type\":\"");output(label);output("\"");
        }
        if(!named(mem,klass,"NPC_Dialog")||!readq(mem,obj+0x10,&native)||!native)return;
        field(mem,obj,0x18,4,"npc_input_type");
        field(mem,obj,0x208,4,"npc_dialog_mode");
        field(mem,obj,0x220,4,"npc_description_index");
        field(mem,obj,0x224,1,"npc_initialized");
        field(mem,obj,0x230,4,"npc_input_lock_time_f32_bits");
        field(mem,obj,0x234,4,"npc_elapsed_time_f32_bits");
        field(mem,obj,0x23c,1,"npc_input_blocked");
        field(mem,obj,0x23d,1,"npc_uses_unscaled_time");
        field(mem,obj,0x258,1,"npc_dialog_shown");
        field(mem,obj,0x259,1,"npc_hide_called");
        field(mem,obj,0x25a,1,"npc_hiding");
        U callback=0,method=0;
        if(readq(mem,obj+0x288,&callback)&&callback>4096
           &&readq(mem,callback+0x18,&method)&&method>=base&&method<base+0x5000000){
            output(",\"npc_hide_callback_rva\":");num(method-base);
        }
        if(readq(mem,obj+0x290,&callback)&&callback>4096&&readq(mem,callback,&klass)
           &&named(mem,klass,"DelegateCommand")&&readq(mem,callback+0x10,&method)
           &&method>=base&&method<base+0x5000000){
            output(",\"npc_command_callback_rva\":");num(method-base);
        }
    }
    if(!readq(mem,base+0x62e3e68,&var)||var!=base+0x650fb00
       ||!class_statics(mem,var,"UserInfo",&klass,&statics))return;
    U offsets[]={0x3e0,0x3e8,0x3f0,0x3f8,0x400,0x408};
    const char *keys[]={"tutorial_casting_step","tutorial_reeling_step","tutorial_equipment_step",
        "tutorial_jerking_step","tutorial_powerzone_step","tutorial_stun_step"};
    for(U i=0;i<6;i++){
        U storage=0,array=0,len=0;unsigned char generic=1,bytes[4];
        if(!readq(mem,statics+offsets[i],&obj)||obj<4096||!readq(mem,obj,&klass)||!named(mem,klass,"CHJOHDIGFNI")
           ||!readmem(mem,obj+0x20,&generic,1)||generic||!readq(mem,obj+0x18,&storage)||storage<4096
           ||!readq(mem,storage+0x20,&array)||array<4096||!readq(mem,array+0x18,&len)||len!=4
           ||!readmem(mem,array+0x20,bytes,4))continue;
        output(",\"");output(keys[i]);output("\":");
        num(((W)bytes[0]<<24)|((W)bytes[1]<<16)|((W)bytes[2]<<8)|bytes[3]);
    }
}
static void popup_stack(long mem,U base){
    U var=0,klass=0,statics=0,list=0,array=0;W count=0;
    if(!readq(mem,base+0x625fb40,&var)||var!=base+0x650c8f0
       ||!class_statics(mem,var,"PopupCameraManager",&klass,&statics)
       ||!readq(mem,statics+8,&list)||list<4096||!readmem(mem,list+0x18,&count,4)
       ||count>16||!readq(mem,list+0x10,&array)||array<4096)return;
    output(",\"popup_stack\":[");
    for(W i=0;i<count;i++){
        U item=0,popup=0,name=0;char label[96]={0};
        if(i)output(",");
        if(!readq(mem,array+0x20+i*8,&item)||item<4096||!readq(mem,item+0x20,&popup)
           ||popup<4096||!readq(mem,popup,&klass)||!readq(mem,klass+0x10,&name)
           ||!readmem(mem,name,label,95)){output("null");continue;}
        for(U j=0;j<95&&label[j];j++)if(!((label[j]>='A'&&label[j]<='Z')||(label[j]>='a'&&label[j]<='z')
            ||(label[j]>='0'&&label[j]<='9')||label[j]=='_'||label[j]=='`'))label[j]='_';
        output("\"");output(label);output("\"");
    }
    output("]");
}
__attribute__((used,noreturn)) void probe_main(U *stack){
    U argc=stack[0];char **argv=(char **)(stack+1);if(argc!=2)finish(2);
    U pid=0;for(char *a=argv[1];*a;a++){if(*a<'0'||*a>'9')finish(2);pid=pid*10+*a-'0';}if(pid<100)finish(2);
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)finish(3);long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);
    if(n<10||!contains((char*)savebuf,(char*)savebuf+n,"ace-local-"))finish(4);
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)finish(3);
    n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)finish(3);savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))finish(4);
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    long mem=call6(257,-100,(long)path,0,0,0,0);if(mem<0)finish(3);
    U base=discover_base(mem,pid),var=0,klass=0,statics=0,ui=0,ui_class=0;
    if(!base||!readq(mem,base+0x62ba5a0,&var)||var!=base+0x650f648
       ||!class_statics(mem,var,"UIManager",&klass,&statics)||!readq(mem,statics,&ui)
       ||ui<4096||!readq(mem,ui,&ui_class)||!named(mem,ui_class,"UIManager"))finish(5);
    output("{\"local_only\":true,\"read_only\":true");
    field(mem,ui,0x58,1,"blocked");field(mem,ui,0x1cc,4,"lock_count");
    field(mem,ui,0x228,1,"only_target_active");field(mem,ui,0x210,1,"touch_input_flag");
    field(mem,ui,0x211,1,"mouse_input_flag");field(mem,ui,0x24c,4,"touch_count");
    field(mem,ui,0xc0,4,"active_pointer_count");field(mem,ui,0x18,4,"pointer_type");
    U targets=0,target_class=0;
    if(readq(mem,ui+0x220,&targets)&&targets>4096&&readq(mem,targets,&target_class)
       &&named(mem,target_class,"Dictionary`2"))field(mem,targets,0x20,4,"target_dictionary_count");
    U cameras=0;if(readq(mem,ui+0x200,&cameras)&&cameras>4096)field(mem,cameras,0x18,4,"intercept_camera_count");
    popup_stack(mem,base);
    tutorial_state(mem,base);
    npc_dialog_state(mem,base);
    pointer_state(mem,ui);
    worldmap_state(mem,base,ui);
    engine_identity_layout(mem,base);
    hit_owner_identity(mem,base,ui);
    aquarium_limits(mem,base);
    output("}\n");call6(3,mem,0,0,0,0,0);finish(0);
}
__attribute__((naked,noreturn)) void _start(void){__asm__("mov %rsp,%rdi\nand $-16,%rsp\ncall probe_main\n");}
