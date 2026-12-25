from pathlib import Path
import subprocess,sys,shutil
base=Path(sys.argv[1])
src=base/'RundeUhr'
patch=Path(__file__).resolve().parent
def rep(file,left,right):
 s=file.read_text()
 assert s.count(left)==1,(file,left)
 file.write_text(s.replace(left,right))
for f in ['FleetCors.h','RundeUhr.ino']:
 rep(src/f,'"3.2.0-rc34"','firmwareVersion')
rep(src/'RundeUhr.ino','SET_LOOP_TASK_STACK_SIZE(12288);','#include "studio_https_health.h"\nSET_LOOP_TASK_STACK_SIZE(12288);\nconstexpr char firmwareVersion[] = "3.2.0-rc37-local-status";')
rep(src/'RundeUhr.ino','wasConnected=online;','wasConnected=online;\n studioHealthTick();')
for f in ['app.js','index.html']:
 rep(base/'web'/f,'3.2.0-rc34','3.2.0-rc37')
for f in ['LocalBundle.cpp','studio_https_health.h','TramliWatch.h']:
 shutil.copy(patch/f,src/f)
subprocess.run([sys.executable,base/'tools'/'build_web.py'],check=True)
