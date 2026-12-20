from pathlib import Path
import plistlib,subprocess as sp,os
s=Path(__file__).parent
label="it.andreadesign.jarvis-mark.posta"
app=Path.home()/"Applications/Jarvis Mark.app"
job=Path.home()/"Library/LaunchAgents"/(label+".plist")
assert not app.exists() and not job.exists()
exe=app/"Contents/MacOS/JarvisMark"
exe.parent.mkdir(parents=True)
info=dict(CFBundleName="Jarvis Mark",CFBundleDisplayName="Jarvis Mark",CFBundleExecutable=exe.name,CFBundleIdentifier=label,CFBundlePackageType="APPL",CFBundleVersion="1",CFBundleShortVersionString="1.0",LSUIElement=True,LSMinimumSystemVersion="13.0",NSHighResolutionCapable=True)
(app/"Contents/Info.plist").write_bytes(plistlib.dumps(info))
sp.run(['clang','-fobjc-arc','-Wall','-O2','-framework','Cocoa','-lsqlite3',str(s/'Mark.m'),'-o',str(exe)],check=True)
sp.run(['codesign','--force','--sign','-','--options','runtime',str(app)],check=True)
sp.run(['codesign','--verify','--strict','--verbose=2',str(app)],check=True)
conf=dict(Label=label,ProgramArguments=[str(exe),'--servizio'],RunAtLoad=True,KeepAlive=True,ThrottleInterval=20,Umask=63,ProcessType="Background")
job.write_bytes(plistlib.dumps(conf))
sp.run(['plutil','-lint',str(job)],check=True)
sp.run(['launchctl','bootstrap','gui/'+str(os.getuid()),str(job)],check=True)
