# SPDX-License-Identifier: MIT
set -e
cp -a /home/gijs/rang-data/outputs/uhf-gate-20261126/D/cfg /home/gijs/rang-data/outputs/20261209-profile-full/D/
cp -a /home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms.flagversions /home/gijs/rang-data/outputs/20261209-profile-full/D/
cp -a /home/gijs/rang-data/outputs/uhf-gate-20261126/D/1752418159.ms /home/gijs/rang-data/outputs/20261209-profile-full/D/
du -sh /home/gijs/rang-data/outputs/20261209-profile-full/D
echo COPY_DONE
