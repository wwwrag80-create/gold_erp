/* يسجّل كل كتابةٍ على القرص وترتيبها، فيُعاد بناؤه كما يكون بعد انقطاع
   الكهرباء عند أي لحظة (tools/check_power_cut.py). و PC_EIO يجعل موضعاً من
   ملفٍ لا يُقرأ — كقطاعٍ تالف. للاختبار على لينكس وحده. */
#define _GNU_SOURCE
#include <errno.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <unistd.h>
static int lg = -2; static const char *dir; static size_t dl;
static pthread_mutex_t mu = PTHREAD_MUTEX_INITIALIZER;
static int on(void) {
  if (lg == -2) { const char *p = getenv("PC_LOG"); dir = getenv("PC_DIR");
    if (p && dir) { dl = strlen(dir); lg = syscall(SYS_openat, AT_FDCWD, p, O_WRONLY|O_CREAT|O_APPEND|O_CLOEXEC, 0600); } else lg = -1; }
  return lg >= 0; }
static int path_of(int fd, char *b) {
  char l[64]; snprintf(l, 64, "/proc/self/fd/%d", fd);
  ssize_t n = readlink(l, b, 4000); if (n <= 0) return 0; b[n] = 0;
  return !strncmp(b, dir, dl); }
static long long eo = -1, en; static const char *ep;
static int torn(int fd, long long o, long long n) {
  if (eo == -1) { const char *v = getenv("PC_EIO"); eo = -2;
    if (v) { ep = getenv("PC_EIO_FILE"); sscanf(v, "%lld:%lld", &eo, &en); } }
  if (eo < 0) return 0; char l[64], b[4096]; snprintf(l, 64, "/proc/self/fd/%d", fd);
  ssize_t k = readlink(l, b, 4000); if (k <= 0) return 0; b[k] = 0;
  return !strcmp(b, ep) && o < eo + en && o + n > eo; }
static void rec(char op, const char *p, const char *p2, int64_t off, const void *d, uint32_t n) {
  uint32_t a = strlen(p), b = p2 ? strlen(p2) : 0; uint32_t tot = 1+4+4+8+4+a+b+n;
  char *m = malloc(tot), *q = m; *q++ = op; memcpy(q,&a,4);q+=4; memcpy(q,&b,4);q+=4; memcpy(q,&off,8);q+=8; memcpy(q,&n,4);q+=4;
  memcpy(q,p,a);q+=a; if(b){memcpy(q,p2,b);q+=b;} if(n)memcpy(q,d,n);
  size_t w=0; while (w<tot){ssize_t r=syscall(SYS_write,lg,m+w,tot-w); if(r<=0)break; w+=r;} free(m); }
#define REAL(t,n,...) static t (*r)(__VA_ARGS__); if(!r) r = dlsym(RTLD_NEXT, n)
#define L pthread_mutex_lock(&mu)
#define U pthread_mutex_unlock(&mu)
ssize_t pwrite64(int fd, const void *d, size_t n, off64_t o) { REAL(ssize_t,"pwrite64",int,const void*,size_t,off64_t); char b[4096];
  if (!on() || !path_of(fd,b)) return r(fd,d,n,o); L; ssize_t x = r(fd,d,n,o); if (x>0) rec('W',b,0,o,d,x); U; return x; }
ssize_t pwrite(int fd, const void *d, size_t n, off_t o) { return pwrite64(fd,d,n,o); }
ssize_t write(int fd, const void *d, size_t n) { REAL(ssize_t,"write",int,const void*,size_t); char b[4096];
  if (!on() || !path_of(fd,b)) return r(fd,d,n); L; off_t o = lseek(fd,0,SEEK_CUR); if (fcntl(fd,F_GETFL)&O_APPEND) o = lseek(fd,0,SEEK_END); ssize_t x = r(fd,d,n); if (x>0) rec('W',b,0,o,d,x); U; return x; }
int ftruncate64(int fd, off64_t n) { REAL(int,"ftruncate64",int,off64_t); char b[4096];
  if (!on() || !path_of(fd,b)) return r(fd,n); L; int x = r(fd,n); if(!x) rec('T',b,0,n,0,0); U; return x; }
int ftruncate(int fd, off_t n) { return ftruncate64(fd,n); }
int fsync(int fd) { REAL(int,"fsync",int); char b[4096]; if (!on() || !path_of(fd,b)) return r(fd); L; rec('S',b,0,0,0,0); U; return r(fd); }
int fdatasync(int fd) { REAL(int,"fdatasync",int); char b[4096]; if (!on() || !path_of(fd,b)) return r(fd); L; rec('S',b,0,0,0,0); U; return r(fd); }
static int full(int at, const char *p, char *b) { if (p[0]=='/') { strcpy(b,p); } else { if (at!=AT_FDCWD) return 0; if(!getcwd(b,3000)) return 0; strcat(b,"/"); strcat(b,p);} return !strncmp(b,dir,dl); }
int rename(const char *a, const char *c) { REAL(int,"rename",const char*,const char*); char b[4096],e[4096]; int k = on() && full(AT_FDCWD,a,b) && full(AT_FDCWD,c,e);
  if(!k) return r(a,c); L; int x=r(a,c); if(!x) rec('R',b,e,0,0,0); U; return x; }
int renameat(int f, const char *a, int t, const char *c) { REAL(int,"renameat",int,const char*,int,const char*); char b[4096],e[4096]; int k = on() && full(f,a,b) && full(t,c,e);
  if(!k) return r(f,a,t,c); L; int x=r(f,a,t,c); if(!x) rec('R',b,e,0,0,0); U; return x; }
int unlink(const char *a) { REAL(int,"unlink",const char*); char b[4096]; int k = on() && full(AT_FDCWD,a,b); if(!k) return r(a); L; int x=r(a); if(!x) rec('U',b,0,0,0,0); U; return x; }
int unlinkat(int f, const char *a, int fl) { REAL(int,"unlinkat",int,const char*,int); char b[4096]; int k = on() && !fl && full(f,a,b); if(!k) return r(f,a,fl); L; int x=r(f,a,fl); if(!x) rec('U',b,0,0,0,0); U; return x; }
static void opened(int fd, int fl) { char b[4096]; if (fd>=0 && on() && (fl&(O_CREAT|O_TRUNC)) && path_of(fd,b)) { L; rec((fl&O_TRUNC)?'O':'C',b,0,0,0,0); U; } }
#include <stdarg.h>
#define OPENF(name,real) int name(const char *p,int fl,...){REAL(int,real,const char*,int,...);int m=0;if(fl&(O_CREAT|O_TMPFILE)){va_list v;va_start(v,fl);m=va_arg(v,int);va_end(v);}int fd=r(p,fl,m);opened(fd,fl);return fd;}
OPENF(open64,"open64") OPENF(open,"open")
#define OPENA(name,real) int name(int at,const char *p,int fl,...){REAL(int,real,int,const char*,int,...);int m=0;if(fl&(O_CREAT|O_TMPFILE)){va_list v;va_start(v,fl);m=va_arg(v,int);va_end(v);}int fd=r(at,p,fl,m);opened(fd,fl);return fd;}
OPENA(openat64,"openat64") OPENA(openat,"openat")

ssize_t pread64(int fd, void *d, size_t n, off64_t o) { REAL(ssize_t,"pread64",int,void*,size_t,off64_t); if (torn(fd,o,n)) { errno = EIO; return -1; } return r(fd,d,n,o); }
ssize_t pread(int fd, void *d, size_t n, off_t o) { return pread64(fd,d,n,o); }
ssize_t read(int fd, void *d, size_t n) { REAL(ssize_t,"read",int,void*,size_t); off_t o = eo == -2 ? 0 : lseek(fd,0,SEEK_CUR); if (o >= 0 && torn(fd,o,n)) { errno = EIO; return -1; } return r(fd,d,n); }
ssize_t sendfile64(int a, int b, off64_t *o, size_t n) { errno = EINVAL; return -1; }
ssize_t sendfile(int a, int b, off_t *o, size_t n) { errno = EINVAL; return -1; }
ssize_t copy_file_range(int a, off64_t *x, int b, off64_t *y, size_t n, unsigned f) { errno = EINVAL; return -1; }
