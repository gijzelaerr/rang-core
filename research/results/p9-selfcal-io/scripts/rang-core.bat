@echo off
set PYTHONPATH=D:\rang\tmp\20261201-p9\oracle-src
"C:\Users\gijsm\Worktrees\rang\p9-selfcal-io\.venv\Scripts\python.exe" -c "import sys; from rang.core_cli import main; sys.exit(main())" %*
