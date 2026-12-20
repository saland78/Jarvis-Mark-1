#import <Cocoa/Cocoa.h>
#import <sqlite3.h>
#import <sys/socket.h>
#import <sys/stat.h>
#import <sys/un.h>
#import <unistd.h>
#import <pwd.h>
#import "Letture.h"

static NSString *home(void){ return @(getpwuid(getuid())->pw_dir); }
static BOOL matches(NSString *s,NSString *expr){
    return [s rangeOfString:expr options:NSRegularExpressionSearch].location!=NSNotFound;
}
static BOOL normale(NSString *p){
    struct stat st;
    return [p isEqual:p.stringByResolvingSymlinksInPath] &&
        !lstat(p.fileSystemRepresentation,&st) && S_ISREG(st.st_mode) && st.st_uid==getuid();
}
static NSString *archivio(BOOL account){
    NSString *base=[home() stringByAppendingPathComponent:account?@"Library/Accounts":@"Library/Mail"];
    NSFileManager *fm=NSFileManager.defaultManager;
    NSString *path=nil;
    double max=-1;
    for(NSString *s in [fm contentsOfDirectoryAtPath:base error:nil]){
        if(!matches(s,account?@"^Accounts[0-9]+[.]sqlite$":@"^V[0-9]+$"))continue;
        NSString *p=[base stringByAppendingPathComponent:s];
        if(!account)p=[p stringByAppendingPathComponent:@"MailData/Envelope Index"];
        if(!normale(p))continue;
        double score=account?[[[fm attributesOfItemAtPath:p error:nil] fileModificationDate] timeIntervalSince1970]:[s substringFromIndex:1].integerValue;
        if(score>max){path=p;max=score;}
    }
    return path;
}
static NSArray *leggi(NSString *sql,NSArray *args){
    if(![sql isKindOfClass:NSString.class] || ![args isKindOfClass:NSArray.class] || sql.length>64000)return nil;
    NSString *key=[sql stringByReplacingOccurrencesOfString:@"[?](?:,[?])+" withString:@"?" options:NSRegularExpressionSearch range:NSMakeRange(0,sql.length)];
    NSString *tipo=letture()[key];
    if(!tipo)return nil;
    NSString *file=archivio([tipo isEqual:@"account"]);
    if(!file)return nil;
    sqlite3 *db=NULL;
    sqlite3_stmt *st=NULL;
    NSMutableArray *righe=[NSMutableArray array];
    BOOL ok=NO;
    if(sqlite3_open_v2(file.fileSystemRepresentation,&db,SQLITE_OPEN_READONLY|SQLITE_OPEN_NOFOLLOW,NULL)==SQLITE_OK){
        sqlite3_busy_timeout(db,2000);
        sqlite3_db_config(db,SQLITE_DBCONFIG_TRUSTED_SCHEMA,0,NULL);
        if(sqlite3_prepare_v2(db,sql.UTF8String,-1,&st,NULL)==SQLITE_OK &&
            sqlite3_stmt_readonly(st) && sqlite3_bind_parameter_count(st)==(int)args.count){
            ok=YES;
            int k=0;
            for(id x in args){
                int rc;
                if([x isKindOfClass:NSString.class])rc=sqlite3_bind_text(st,++k,[x UTF8String],-1,SQLITE_TRANSIENT);
                else if([x isKindOfClass:NSNumber.class])rc=sqlite3_bind_double(st,++k,[x doubleValue]);
                else {ok=NO;break;}
                if(rc!=SQLITE_OK){ok=NO;break;}
            }
            int rc=0;
            while(ok && (rc=sqlite3_step(st))==SQLITE_ROW){
                @autoreleasepool {
                    NSMutableArray *r=[NSMutableArray array];
                    for(int i=0;i<sqlite3_column_count(st);i++){
                        id x=nil;
                        switch(sqlite3_column_type(st,i)){
                            case SQLITE_INTEGER:x=@(sqlite3_column_int64(st,i));break;
                            case SQLITE_FLOAT:x=@(sqlite3_column_double(st,i));break;
                            case SQLITE_TEXT:x=[NSString stringWithUTF8String:(const char*)sqlite3_column_text(st,i)];break;
                        }
                        [r addObject:x?:NSNull.null];
                    }
                    [righe addObject:r];
                }
            }
            ok=ok && rc==SQLITE_DONE;
        }
    }
    if(st)sqlite3_finalize(st);
    if(db)sqlite3_close(db);
    return ok?righe:nil;
}
static NSString *originale(NSNumber *numero){
    if(![numero isKindOfClass:NSNumber.class]||numero.longLongValue<=0)return nil;
    NSString *indice=archivio(NO);
    if(!indice)return nil;
    NSString *radice=indice.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent;
    NSString *fine=[NSString stringWithFormat:@"/Messages/%lld.emlx",numero.longLongValue];
    // Gli allegati possono essere ancora da scaricare mentre il testo è già locale.
    NSString *parziale=[NSString stringWithFormat:@"/Messages/%lld.partial.emlx",numero.longLongValue];
    for(NSString *f in [NSFileManager.defaultManager enumeratorAtPath:radice]){
        if(![f hasSuffix:fine] && ![f hasSuffix:parziale])continue;
        NSString *p=[radice stringByAppendingPathComponent:f];
        if(!normale(p))continue;
        FILE *fp=fopen(p.fileSystemRepresentation,"rb");
        if(!fp)continue;
        char line[26];long n=fgets(line,sizeof(line),fp)?strtol(line,NULL,10):0;
        NSMutableData *d=nil;
        if(n>0&&n<=5000000){
            d=[NSMutableData dataWithLength:n];
            if(fread(d.mutableBytes,1,n,fp)!=(size_t)n)d=nil;
        }
        fclose(fp);
        if(d)return [d base64EncodedStringWithOptions:0];
    }
    return @"";
}
static BOOL client(int fd){
    pid_t pid=0;socklen_t sz=sizeof(pid);uid_t uid;gid_t gid;
    if(getpeereid(fd,&uid,&gid)||uid!=getuid()||getsockopt(fd,SOL_LOCAL,LOCAL_PEERPID,&pid,&sz)||pid<=1)return NO;
    NSTask *task=[NSTask new]; NSPipe *pipe=[NSPipe pipe];
    task.executableURL=[NSURL fileURLWithPath:@"/bin/launchctl"];
    task.arguments=@[@"list",@"it.andreadesign.jarvis-mark"];
    task.standardOutput=pipe;task.standardError=NSFileHandle.fileHandleWithNullDevice;
    if(![task launchAndReturnError:nil])return NO;
    NSData *data=pipe.fileHandleForReading.readDataToEndOfFile;
    [task waitUntilExit];
    NSString *text=[[NSString alloc]initWithData:data encoding:NSUTF8StringEncoding];
    return !task.terminationStatus && [text containsString:[NSString stringWithFormat:@"\"PID\" = %d;",pid]];
}
static void gestisci(int fd){
    struct timeval tv={8,0};
    setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv));
    setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof(tv));
    if(!client(fd))return;
    NSMutableData *data=[NSMutableData data];
    char block[8192];ssize_t n;
    while((n=read(fd,block,sizeof(block)))>0){
        [data appendBytes:block length:n];
        if(data.length>1048576)return;
    }
    if(n<0)return;
    id req=[NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
    if(![req isKindOfClass:NSDictionary.class])return;
    id result=nil;
    if([req[@"op"] isEqual:@"lettura"])result=leggi(req[@"sql"],req[@"args"]);
    if([req[@"op"] isEqual:@"originale"])result=originale(req[@"id"]);
    if([req[@"op"] isEqual:@"stato"])result=@(archivio(YES)!=nil && archivio(NO)!=nil);
    NSData *reply=[NSJSONSerialization dataWithJSONObject:@{@"esito":result?:NSNull.null} options:0 error:nil];
    for(size_t sent=0;sent<reply.length;sent+=n){
        n=write(fd,(const char*)reply.bytes+sent,reply.length-sent);
        if(n<=0)break;
    }
}
static int servizio(void){
    NSString *dir=[home() stringByAppendingPathComponent:@"Library/Application Support/JarvisMark"];
    struct stat st;
    if(lstat(dir.fileSystemRepresentation,&st)||!S_ISDIR(st.st_mode)||st.st_uid!=getuid()||(st.st_mode&077))return 2;
    NSString *path=[dir stringByAppendingPathComponent:@"posta.sock"];
    struct sockaddr_un addr={0};
    addr.sun_family=AF_UNIX;addr.sun_len=sizeof(addr);
    if(strlcpy(addr.sun_path,path.fileSystemRepresentation,sizeof(addr.sun_path))>=sizeof(addr.sun_path))return 3;
    int sock=socket(AF_UNIX,SOCK_STREAM,0);
    if(sock<0)return 4;
    if(!lstat(addr.sun_path,&st)){
        if(!S_ISSOCK(st.st_mode)||st.st_uid!=getuid()||!connect(sock,(void*)&addr,sizeof(addr)))return 5;
        unlink(addr.sun_path);
    }
    umask(077);signal(SIGPIPE,SIG_IGN);
    if(bind(sock,(void*)&addr,sizeof(addr))||listen(sock,16))return 6;
    for(;;)@autoreleasepool{
        int fd=accept(sock,NULL,NULL);
        if(fd<0){if(errno==EINTR)continue;return 7;}
        fcntl(fd,F_SETFD,FD_CLOEXEC);
        gestisci(fd);close(fd);
    }
}
int main(int argc,char **argv){@autoreleasepool{
    if(argc==2 && !strcmp(argv[1],"--servizio"))return servizio();
    BOOL ok=archivio(YES)&&archivio(NO);
    if(argc==2 && !strcmp(argv[1],"--verifica")){
        NSArray *r=leggi(@"SELECT count(*) FROM mailboxes WHERE lower(url) LIKE '%/inbox'",@[]);
        printf("Archivi accessibili: %s. Indice leggibile: %s.\n",ok?"si":"no",r.count?"si":"no");
        return ok&&r.count?0:1;
    }
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyAccessory];
    [NSApp activateIgnoringOtherApps:YES];
    NSAlert *alert=[NSAlert new];
    alert.messageText=ok?@"Jarvis Mark può leggere gli archivi di Mail":@"Autorizza Jarvis Mark a leggere Mail";
    alert.informativeText=ok?@"La posta rimane sul Mac.":@"In Privacy e sicurezza → Accesso completo al disco, aggiungi Jarvis Mark dalla cartella Applicazioni dell’utente. Il permesso è esteso al disco. Questa app apre solo gli archivi locali di Mail e Accounts in lettura. Non autorizzare Python.";
    [alert addButtonWithTitle:ok?@"Apri Mark":@"Apri Impostazioni"];
    [alert addButtonWithTitle:@"Chiudi"];
    if([alert runModal]==NSAlertFirstButtonReturn)
        [NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:ok?@"http://127.0.0.1:8773/":@"x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"]];
    return 0;
}}
