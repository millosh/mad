#include <sys/prctl.h>
#include <signal.h>
#include <sys/types.h>
#include <arpa/inet.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <rump/rump.h>
#include <rump/rump_syscalls.h>
#include <rump/netconfig.h>
#define NEED(expr) do {if(!(expr)){fprintf(stderr,"failed line %d\n",__LINE__);return 2;}} while(0)
static int transfer(int fd,char *buf,int writeop){
    int used=0;
    while(used<8){
        int n=writeop?rump_sys_write(fd,buf+used,8-used):rump_sys_read(fd,buf+used,8-used);
        if(n<=0) return 0;
        used+=n;
    }
    return 1;
}
int main(int argc,char **argv){
    NEED(argc==4);
    NEED(prctl(PR_SET_PDEATHSIG,SIGTERM)==0 && getppid()==atoi(argv[3]));
    int server=strcmp(argv[1],"server")==0;
    setbuf(stdout,NULL);
    NEED(rump_init()==0);
    NEED(!rump_pub_netconfig_ifcreate("shmif0"));
    NEED(!rump_pub_netconfig_ifsetlinkstr("shmif0",argv[2]));
    NEED(!rump_pub_netconfig_ipv4_ifaddr("shmif0",server?"192.0.2.1":"192.0.2.2","255.255.255.0"));
    struct sockaddr_in sa={0};
    sa.sin_family=RUMP_AF_INET;
    sa.sin_port=htons(4201);
    sa.sin_addr.s_addr=inet_addr("192.0.2.1");
    int s=rump_sys_socket(RUMP_PF_INET,RUMP_SOCK_STREAM,0);
    NEED(s>=0);
    char buf[8];
    if(server){
        NEED(!rump_sys_bind(s,(struct sockaddr*)&sa,sizeof(sa)));
        NEED(!rump_sys_listen(s,4));
        puts("ready");
        int f=rump_sys_accept(s,NULL,NULL);
        NEED(f>=0);
        while(transfer(f,buf,0)) NEED(transfer(f,buf,1));
        rump_sys_close(f);
    }else{
        NEED(!rump_sys_connect(s,(struct sockaddr*)&sa,sizeof(sa)));
        puts("ready");
        while(fread(buf,1,8,stdin)==8){
            NEED(transfer(s,buf,1) && transfer(s,buf,0));
            NEED(fwrite(buf,1,8,stdout)==8);
        }
    }
    rump_sys_close(s);
    return 0;
}
