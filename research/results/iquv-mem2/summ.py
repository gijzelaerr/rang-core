# SPDX-License-Identifier: MIT
"""research/iquv-mem2.md: one line per run of q.sh on nash (peak RSS, wall,
hash of the sorted hash list, the report's seconds, the heap's highest point).

    summ.py TAG ...   -> receipts/nash/summary.txt
"""

import json, os, re, hashlib, sys
R=os.path.expanduser('~/rang-data/outputs/20261205-iquv-mem2-32')
for t in sys.argv[1:]:
    d=f'{R}/{t}'
    if not os.path.exists(f'{d}/time.txt'): print(t,'missing'); continue
    tt=open(f'{d}/time.txt').read()
    rss=int(re.search(r'Maximum resident set size \(kbytes\): (\d+)',tt).group(1))
    el=re.search(r'Elapsed.*: ([\d:.]+)',tt).group(1)
    h=hashlib.sha256(''.join(sorted(open(f'{d}/fits.sha256').readlines())).encode()).hexdigest()[:12]
    n=len(open(f'{d}/fits.sha256').readlines())
    line=f'{t} rss_kB={rss} elapsed={el} files={n} hash={h}'
    rp=f'{d}/image-report.json'
    if os.path.exists(rp):
        u=json.load(open(rp))['runs'][0]
        s=u['seconds']; line+=' '+' '.join(f'{k}={v:.0f}' for k,v in s.items())
        log=open(f'{d}/log.txt').read()
        m=re.search(r'heap at its highest: ([\d.]+) GB, during the phase ended by "([^"]+)"',log)
        if m: line+=f' heap={m.group(1)} at "{m.group(2)}"'
        mm=re.findall(r'cycle \d+: minor\s+held\s+[\d.]+\s+most\s+([\d.]+)',log)
        bb=re.findall(r'psf and beam\s+held\s+[\d.]+\s+most\s+([\d.]+)',log)
        if mm and bb: line+=f' minor_most={max(map(float,mm))} build_most={max(map(float,bb))}'
    print(line)
