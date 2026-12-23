#!/usr/bin/env bash
cd /home/gijs/rang-data/outputs/20261222-g7-wsc-tune
bash /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scripts/g7-nash/wsc-tune/setup.sh >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/setup.log 2>&1 || { echo SETUP-FAILED >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/setup.log; exit 1; }
if diff -q /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/bin/cal.ms.sha256 /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/g7-nash-cal.ms.sha256; then echo "cal.ms EQUAL to g7-nash" ; else echo "cal.ms DIFFERS from g7-nash"; fi >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/setup.log
bash /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/scripts/g7-nash/wsc-tune/screen.sh >> /home/gijs/rang-data/outputs/20261222-g7-wsc-tune/screen.log 2>&1
