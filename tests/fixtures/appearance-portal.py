import subprocess,os,sys,select
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from pentad_tools.gui import Window
app=QApplication(['isolated-portal-test']);app.setQuitOnLastWindowClosed(False)
assert os.environ.get('PENTAD_APPEARANCE_TEST_PRIVATE_BUS')=='1', 'Run only within an explicitly isolated synthetic session bus.'
service=subprocess.Popen([sys.argv[1]],stdout=subprocess.PIPE,text=True)
try:
 assert select.select([service.stdout],[],[],3)[0], 'Private fixture did not acquire its bus name'
 assert service.stdout.readline().strip()=='READY'
 w=Window();w.show();a=w.appearance
 for i in range(40):
  QTest.qWait(50)
  if len(a.portal.values)==3:break
 print('initial portal',a.portal.values,'source',a.current.source,'scheme',a.current.scheme,flush=True)
 assert a.portal.values=={'color-scheme':'dark','contrast':False,'accent-color':'#3366CC'},a.portal.values
 assert a.current.scheme=='dark' and not a.current.high_contrast
 subprocess.run(['gdbus','call','--session','--dest','org.freedesktop.portal.Desktop','--object-path','/org/freedesktop/portal/desktop','--method','org.freedesktop.portal.Settings.EmitChanges'],check=True,timeout=3)
 for i in range(40):
  QTest.qWait(50)
  if a.portal.values.get('accent-color')=='#E61A33':break
 print('changed portal',a.portal.values,'source',a.current.source,'scheme',a.current.scheme,'contrast',a.current.high_contrast,flush=True)
 assert a.current.scheme=='light' and a.current.high_contrast
 assert a.portal.values['accent-color']=='#E61A33',a.portal.values
 w.use_theme('dark');assert a.current.scheme=='dark' and not a.current.high_contrast
 service.terminate();service.wait(timeout=3)
 for i in range(40):
  QTest.qWait(50)
  if not a.portal.values:break
 assert not a.portal.values
 assert a.mode=='dark' and a.current.scheme=='dark'
 w.use_theme('system');print('owner lost fallback',a.current.source,a.current.scheme,flush=True)
 w.close();print('PORTAL_PRIVATE_BUS_WIRE_ROUNDTRIP_PASS',flush=True)
finally:
 if service.poll() is None:service.terminate();service.wait(timeout=3)
