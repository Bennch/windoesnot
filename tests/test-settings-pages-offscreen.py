from pathlib import Path
import os,re,shutil,signal,subprocess,tempfile
root=Path(__file__).resolve().parents[1]; base=root/'desktop/config/quickshell/default'
pages=['DesktopCategory','MonitorsCategory','BackgroundCategory','AppearanceCategory','AlignmentCategory','InputCategory','AccessibilityCategory','PowerCategory','AppsCategory','MaintenanceCategory','AccountCategory','KernelCategory','DiagnoseCategory','BackupsCategory','SecurityCenterCategory','UpdateCategory','InfoCategory']
settings=(base/'Settings.qml').read_text()
for dark in (True,False):
 with tempfile.TemporaryDirectory(prefix='wdn-pages-',dir=root/'build') as temp:
  d=Path(temp); profile=d/'profile'; shutil.copytree(base,profile,ignore=shutil.ignore_patterns('img','extras','terminalmodule','tools'))
  (profile/'img').symlink_to(base/'img'); runtime=d/'run'; runtime.mkdir(mode=0o700)
  props={}
  for page in pages:
   source=(base/'settings'/f'{page}.qml').read_text()
   for name in re.findall(r'settingsMenu\.([A-Za-z_]\w*)',source): props[name]=None
  decl=[]
  for name in sorted(props):
   if re.search(r'\bfunction\s+'+name+r'\s*\(',settings): decl.append(f'function {name}() {{}}');continue
   m=re.search(r'^\s*property\s+(\w+)\s+'+name+r':\s*(.+)$',settings,re.M)
   kind,val=m.groups() if m else ('var','null')
   if name=='darkMode': val='true' if dark else 'false'
   elif name=='uiLanguage': val='"en"'
   elif kind=='alias': kind,val='var','null'
   elif kind=='var': val='null'
   elif kind=='string': val='""'
   elif kind=='bool': val='false'
   elif kind in ('int','real','double'): val='0'
   elif kind=='color': val='"#000000"'
   decl.append(f'property {kind} {name}: {val}')
  loaders='\n'.join(f'Loader {{ id: p{i}; Component.onCompleted: setSource("settings/{page}.qml", {{"settingsMenu": prefs}}) }}' for i,page in enumerate(pages))
  checks='\n'.join(f'if (p{i}.status !== Loader.Ready) console.log("PAGE_FAIL {page} " + p{i}.status); else console.log("PAGE_OK {page}")' for i,page in enumerate(pages))
  (profile/'shell.qml').write_text('import Quickshell\nimport QtQuick\nimport QtQuick.Window\nShellRoot { Window {visible:true;width:900;height:720; QtObject {id:prefs; '+ '\n'.join(decl)+'}\n'+loaders+'\nTimer {interval:1800;running:true;onTriggered:{'+checks+'\nQt.quit()}} }}')
  env={**os.environ,'HOME':temp,'XDG_CONFIG_HOME':temp+'/config','XDG_CACHE_HOME':temp+'/cache','XDG_RUNTIME_DIR':str(runtime),'QT_QPA_PLATFORM':'offscreen','QT_QUICK_BACKEND':'software','DBUS_SESSION_BUS_ADDRESS':'unix:path='+str(runtime/'none'),'HYPRLAND_INSTANCE_SIGNATURE':'regression-isolated','LANG':'C.UTF-8'}
  env.pop('WAYLAND_DISPLAY',None);env.pop('DISPLAY',None)
  p=subprocess.Popen(['quickshell','--no-color','--path',str(profile/'shell.qml')],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True)
  try: out=p.communicate(timeout=12)[0]
  except subprocess.TimeoutExpired:
   os.killpg(p.pid,signal.SIGTERM);out=p.communicate()[0]
  assert p.returncode == 0, out
  for page in pages:
   assert 'PAGE_OK '+page in out, (page,out)
  warnings=[line for line in out.splitlines() if any(term in line for term in ('ReferenceError','TypeError','Cannot assign','is not a type','Failed to load'))]
  assert not warnings, '\n'.join(warnings)
print('PASS: all settings pages load without QML warnings in dark and light mode')
