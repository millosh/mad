/* Private shmif IPv4 stack. Requests come from one local, trusted parent. */
#include <sys/types.h>
#include <arpa/inet.h>
#include <sys/prctl.h>
#include <signal.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <rump/rump.h>
#include <rump/rump_syscalls.h>
#include <rump/netconfig.h>

int main(int argc,char **argv) {
    if(argc!=4 || prctl(PR_SET_PDEATHSIG,SIGTERM) || getppid()!=atoi(argv[3])) return 1;
    if(rump_init() || rump_pub_netconfig_ifcreate("shmif0") ||
       rump_pub_netconfig_ifsetlinkstr("shmif0",argv[1]) ||
       rump_pub_netconfig_ipv4_ifaddr("shmif0",argv[2],"255.255.255.0")) return 2;
    setbuf(stdout,NULL);
    puts("ready");
    char line[128], data[32768];
    int op,s,host,port,n;
    while(fgets(line,sizeof(line),stdin)) {
        if(sscanf(line,"%d %d %d %d %d",&op,&s,&host,&port,&n)!=5 ||
           n<0 || n>(int)sizeof(data) || host<1 || host>254 || port<1 || port>65535) return 3;
        struct sockaddr_in sa={0};
        sa.sin_family=RUMP_AF_INET;
        sa.sin_port=htons(port);
        sa.sin_addr.s_addr=htonl(0xc0000200u+host);
        struct sockaddr *addr=(struct sockaddr*)&sa;
        int rv=-1;
        switch(op) {
        case 1: rv=rump_sys_socket(RUMP_PF_INET,RUMP_SOCK_STREAM,0); break;
        case 2: rv=rump_sys_socket(RUMP_PF_INET,RUMP_SOCK_DGRAM,0); break;
        case 3: rv=rump_sys_bind(s,addr,sizeof(sa)); break;
        case 4: rv=rump_sys_connect(s,addr,sizeof(sa)); break;
        case 5: rv=rump_sys_listen(s,8); break;
        case 6: rv=rump_sys_accept(s,NULL,NULL); break;
        case 7:
            if(fread(data,1,n,stdin)!=(size_t)n)return 4;
            rv=rump_sys_write(s,data,n); break;
        case 8: rv=rump_sys_read(s,data,n); break;
        case 9: rv=rump_sys_close(s); break;
        case 10: rv=rump_sys_shutdown(s,1); break;
        default: return 5;
        }
        printf("%d %d\n",rv,rv<0?errno:0);
        if(op==8 && rv>0 && fwrite(data,1,rv,stdout)!=(size_t)rv) return 6;
    }
    return 0;
}
