@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.14 -m venv .venv
if not exist ".venv\Scripts\python.exe" goto error
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto error
ollama pull qwen3:1.7b || goto error
echo Ready. Run start.cmd
pause
exit /b 0
:error
echo Check Python 3.14, Ollama, and your network.
pause
exit /b 1
