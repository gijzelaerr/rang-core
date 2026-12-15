#!/bin/bash
# SPDX-License-Identifier: MIT
for r in 3 4; do for v in base v3; do echo -n "$v $r: "; /home/user/bench479.sh $v $r 2>/dev/null | head -1; rm -rf /home/user/bench479/$v-$r/a1-small.ms; done; done
echo finished
