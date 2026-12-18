#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <unistd.h>
#include <string.h>
#include <sys/wait.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
typedef struct json_object json;
extern json *json_tokener_parse(const char *);
extern json *json_object_object_get(json *,const char *);
extern int json_object_get_int(json *);
extern int json_object_put(json *);
static void sendall(int fd,char *buf){
    int n=strlen(buf);
    while(n>0){ssize_t sz=write(fd,buf,n);if(sz<=0)exit(81);buf+=sz;n-=sz;}
}
static char *message(int fd,char *buf){
    int have=0;
    while(have<2047){
        int nr=read(fd,buf+have,2047-have);
        if(nr<=0)exit(82);
        have+=nr; buf[have]=0;
        char *body=strstr(buf,"\r\n\r\n");
        if(body){
            char *len=strstr(buf,"Content-Length: ");
            if(!len)exit(83);
            body+=4;
            if(have>=body-buf+atoi(len+16))return body;
        }
    }
    exit(84);
}
int main(int argc,char **argv){
    int n=atoi(argv[1]),server=socket(AF_INET,SOCK_STREAM,0);
    struct sockaddr_in addr={.sin_family=AF_INET,.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
    socklen_t len=sizeof(addr);
    if(bind(server,(void*)&addr,len)||listen(server,16)||getsockname(server,(void*)&addr,&len))return 85;
    char buf[2048],data[80];
    int pid=fork();
    if(pid<0)return 86;
    if(!pid) {
        for(int i=0;i<n;i++){
            int peer=accept(server,NULL,NULL);
            char *body=message(peer,buf);
            if(strncmp(buf,"POST / ",7))return 87;
            json *obj=json_tokener_parse(body);
            if(!obj)return 88;
            int v=json_object_get_int(json_object_object_get(obj,"value"));
            json_object_put(obj);
            snprintf(data,sizeof data,"%d",v);
            snprintf(buf,sizeof buf,"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n%s",strlen(data),data);
            sendall(peer,buf);
            close(peer);
        }
        close(server);
        return 0;
    }
    close(server);
    int sum=0;
    for(int i=1;i<=n;i++){
        int fd=socket(AF_INET,SOCK_STREAM,0);
        if(connect(fd,(void*)&addr,len))return 89;
        snprintf(data,sizeof data,"{\"value\":%d}",i);
        snprintf(buf,sizeof buf,"POST / HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\nContent-Length: %zu\r\nConnection: close\r\n\r\n%s",ntohs(addr.sin_port),strlen(data),data);
        sendall(fd,buf);
        int got=atoi(message(fd,buf));
        if(strncmp(buf,"HTTP/1.1 200 ",13)||got!=i)return 90;
        sum+=got;close(fd);
    }
    int status;
    if(waitpid(pid,&status,0)!=pid||status)return 91;
    printf("%d\n",sum);
}
