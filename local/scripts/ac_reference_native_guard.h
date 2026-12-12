/* Shared ownership and original-account entry checks for bounded VM1 trials. */
#include "reference-owned-identity.private.h"
#include "local_bootstrap_entry_signature.h"
static int reference_identity(void){
    long fd=call6(257,-100,(long)"/data/local/tmp/acefishing-fast-probe/lab-identity",0,0,0,0);
    if(fd<0)return 0;
    long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);
    U size=sizeof(reference_owned_identity)-1;
    return (n==(long)size||(n==(long)size+1&&savebuf[size]=='\n'))
        &&samebytes(savebuf,(const unsigned char*)reference_owned_identity,size);
}
static int reference_entry(long mem,U base){
    unsigned char entry[LOCAL_ENTRY_SIZE],auth[sizeof(local_auth_original)];
    return readmem(mem,base+LOCAL_ENTRY_RVA,entry,sizeof(entry))
        &&samebytes(entry,local_entry_original,sizeof(entry))
        &&readmem(mem,base+LOCAL_AUTH_RVA,auth,sizeof(auth))
        &&samebytes(auth,local_auth_original,sizeof(auth));
}
static long reference_mem(U pid,int writing){
    if(pid<100||!reference_identity())return -1;
    char *p=text(path,"/proc/");p=number(p,pid);p=text(p,"/cmdline");*p=0;
    long fd=call6(257,-100,(long)path,0,0,0,0);if(fd<0)return -1;
    long n=call6(0,fd,(long)savebuf,256,0,0,0);call6(3,fd,0,0,0,0,0);if(n<1)return -1;savebuf[n]=0;
    if(!equal((char*)savebuf,"com.com2us.acefishing.normal.freefull.google.global.android.common"))return -1;
    p=text(path,"/proc/");p=number(p,pid);p=text(p,"/mem");*p=0;
    return call6(257,-100,(long)path,writing?2:0,0,0,0);
}
