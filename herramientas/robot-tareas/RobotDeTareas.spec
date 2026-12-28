# pyinstaller RobotDeTareas.spec
a = Analysis(['arranque.py'], pathex=['.'], datas=[('robot_tareas/panel.html', 'robot_tareas'), ('robot_tareas/icono.png', 'robot_tareas')],
             hiddenimports=['robot_tareas.driver_windows', 'robot_tareas.grabadora', 'robot_tareas.panel', 'robot_tareas.colas.local', 'robot_tareas.colas.supabase',
                            'robot_tareas.colas.sheets', 'pynput.keyboard._win32', 'pynput.mouse._win32', 'pystray._win32', 'keyring.backends.Windows',
                            'comtypes.stream', 'win32timezone'],
             excludes=['tkinter', 'pytest', 'numpy'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name='RobotDeTareas', icon='robot_tareas/icono.ico', console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name='RobotDeTareas', upx=False)
