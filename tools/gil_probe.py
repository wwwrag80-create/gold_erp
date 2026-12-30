"""هل يجوع خيط الواجهة خلف خيطٍ يقرأ القاعدة؟"""
import sys, time, threading, sqlite3, os, json, re
now=time.perf_counter
if sys.platform=="win32":
    import ctypes
    ctypes.windll.winmm.timeBeginPeriod(1)
    k=ctypes.WinDLL("kernel32"); k.GetCurrentThread.restype=ctypes.c_void_p
    k.SetThreadPriority.argtypes=[ctypes.c_void_p,ctypes.c_int]; k.SetThreadPriority(k.GetCurrentThread(),1)
    sys.setswitchinterval(0.001)
else: sys.setswitchinterval(0.0001)
P=os.path.join(os.path.dirname(os.path.abspath(__file__)),"t.db")
c=sqlite3.connect(P); c.execute("PRAGMA journal_mode=WAL"); c.execute("DROP TABLE IF EXISTS t"); c.execute("CREATE TABLE t(a INTEGER PRIMARY KEY,b,c)")
c.executemany("INSERT INTO t(b,c) VALUES(?,?)",[(i,"x"*60) for i in range(60000)]); c.commit(); c.close()
def rows(stop,n):
    c=sqlite3.connect(P)
    while not stop[0]:
        for r in c.execute("SELECT * FROM t"):
            n[0]+=1
            if stop[0]: break
def small(stop,n):
    c=sqlite3.connect(P); i=0
    while not stop[0]:
        i=(i*7+13)%60000
        c.execute("SELECT b,c FROM t WHERE a=?",(i,)).fetchone(); n[0]+=1
def burn(stop,n):
    while not stop[0]:
        s=0
        for i in range(2000): s+=i
        n[0]+=1
def ui(k=2000):
    for _ in range(k):
        s=0
        for i in range(60): s+=i
        time.sleep(0)
print(sys.platform,sys.version[:7],os.cpu_count(),flush=True)
for name,fn in (("none",None),("burn",burn),("rows",rows),("small",small)):
    for k in ((0,) if fn is None else (1,2,3)):
        stop,n=[0],[0]; ts=[threading.Thread(target=fn,args=(stop,n),daemon=True) for _ in range(k)]
        [t.start() for t in ts]; time.sleep(.05); t=now(); ui(); d=now()-t; stop[0]=1; [t.join() for t in ts]
        print(f"{name:6} x{k}: {d*1000:7.0f} ms  bg {n[0]/max(d,1e-9):9.0f}/s",flush=True)
os.remove(P)
