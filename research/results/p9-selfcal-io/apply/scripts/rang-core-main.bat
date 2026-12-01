@echo off
set PYTHONPATH=D:\rang\tmp\20261201-p9apply\oracle-src
"C:\Users\gijsm\Github\rang\.venv\Scripts\python.exe" -c "import sys; from rang.core_cli import main; sys.exit(main())" %*
