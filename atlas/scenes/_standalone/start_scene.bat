@echo off
cd /d "%~dp0"
set "AC_SCENE_PY=%USERPROFILE%\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
if exist "%AC_SCENE_PY%" (
  "%AC_SCENE_PY%" -c "import runpy,sys,threading,webbrowser;sys.argv=['serve.py','8792'];threading.Timer(1.0,lambda:webbrowser.open('http://127.0.0.1:8792/')).start();runpy.run_path('serve.py',run_name='__main__')"
) else (
  py -3 -c "import runpy,sys,threading,webbrowser;sys.argv=['serve.py','8792'];threading.Timer(1.0,lambda:webbrowser.open('http://127.0.0.1:8792/')).start();runpy.run_path('serve.py',run_name='__main__')"
)
pause
