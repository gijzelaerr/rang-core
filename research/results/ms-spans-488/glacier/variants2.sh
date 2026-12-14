R=/c/Users/gijsm/Build/tmp/20261212-ms-spans-488
for rep in 1 2 3; do for m in 0 4; do for cfg in 3 1; do
[ $cfg = 1 ] && [ $rep != 1 ] && continue
mkdir -p $R/var2/m$m-t$cfg-$rep
RANG_PROBE488=$m $R/bin/gemclean-variants2.exe -name $R/var2/m$m-t$cfg-$rep/img -size 2048 2048 -scale 1.5asec -weight briggs 0.5 -niter 1000000 -mgain 0.9 -auto-threshold $cfg -data-column DATA -no-update-model-required -j 4 -pol I -multiscale $R/h5.ms > $R/var2/m$m-t$cfg-$rep/gemclean.log 2>&1
python -c "
import json,sys,hashlib,glob
r=json.load(open(sys.argv[1]+'/img-report.json'))
h=hashlib.sha256(b''.join(open(f,'rb').read() for f in sorted(glob.glob(sys.argv[1]+'/img*.fits')))).hexdigest()[:12]
print(sys.argv[1][-10:], 'components s %.2f'%r['multiscale']['seconds']['components'], 'wall %.1f'%r['seconds']['wall'], h)" C:/Users/gijsm/Build/tmp/20261212-ms-spans-488/var2/m$m-t$cfg-$rep
done; done; done
