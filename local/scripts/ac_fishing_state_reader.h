/* Exact 10.3.1 managed FSM traversal. All reads; no protected-value getter calls.
 * InGameProc.ChangeFishingState 0x1319c74 references Singleton<FishingManager>
 * at metadata slot 0x6220a28 and passes m_FishingState at +0x10.
 * FishingState.m_FSM is +0x10; FSM<object>.CurrentState (0x24f3348) is +0x18.
 */
static int fishing_fsm_state(long mem,U base,W *state){
    U slot=0,method=0,klass=0,rgctx=0,nested=0,statics=0,manager=0,owner=0,fsm=0,current=0;
    if(!readq(mem,base+0x6220a28,&slot)||slot!=base+0x654d9e0
       ||!readq(mem,slot,&method)||method<4096
       ||!readq(mem,method+0x20,&klass)||!named(mem,klass,"Singleton`1")
       /* Singleton<T>.get_Instance 0x20b1678 obtains its nested storage
        * class through rgctx[0], rather than its own fieldless class. */
       ||!readq(mem,klass+0xc0,&rgctx)||!readq(mem,rgctx,&nested)
       ||!readq(mem,nested+0xb8,&statics)||statics<4096
       ||!readq(mem,statics,&manager)||manager<4096||!readq(mem,manager,&klass)||!named(mem,klass,"FishingManager")
       ||!readq(mem,manager+0x10,&owner)||owner<4096||!readq(mem,owner,&klass)||!named(mem,klass,"FishingState")
       ||!readq(mem,owner+0x10,&fsm)||fsm<4096||!readq(mem,fsm,&klass)||!named(mem,klass,"FSM`1")
       ||!readq(mem,fsm+0x18,&current)||current<4096||!readq(mem,current,&klass))return 0;
    static const struct {const char *name;W value;} states[]={
        {"InitState",0},{"FirstReadyState",1},{"TutReadyState",2},{"ReadyState",3},
        {"CastingState",4},{"WaitingState",5},{"LoadingState",6},{"HookingState",7},
        {"TutBrakingState",8},{"BrakingState",9},{"TutFightingState",10},
        /* Case 11 of the original jump table at 0x4d31f24 selects this
         * obfuscated class at 0x131a30c, not a class named FightingState. */
        {"OCBHGLLBLBP",11},
        {"TutLandingState",12},{"LandingState",13},{"PostLandingState",14},
        {"LineBreakingState",15},{"LineBreakingNotiState",16},{"LooseTensionState",17},
        {"RetryState",18},{"NamedPreLineBreakingState",20}};
    for(U i=0;i<sizeof(states)/sizeof(states[0]);i++)if(named(mem,klass,states[i].name)){
        *state=states[i].value;return 1;
    }
    return 0;
}
