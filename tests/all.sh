#!/bin/bash
# полный набор: bash tests/all.sh
for t in t14 t15 t16 t17 t18 t19 t20 t21 t22 t23 t24 t25 t26 t27 t28 t29 t30 t31 t32 t33 t34; do [ -f tests/$t.py ] && { printf "$t "; bash tests/run.sh $t.py 2>&1 | grep -E "^FAIL|провалов|Error|ОШИБКА" | tr '\n' ' '; echo; }; done
printf "t22 с двойником "; TWIN=1 bash tests/run.sh t22.py 2>&1 | grep -E "^FAIL|провалов|Error|ОШИБКА" | tr '\n' ' '; echo
printf "окно "; bash tests/run.sh ui16.py 2>/dev/null | grep -c "^OK"; printf "окно 2.9 "; bash tests/run.sh ui27.py 2>/dev/null | grep -c "^OK"; printf "окно 2.6 "; bash tests/run.sh ui26.py 2>/dev/null | grep -c "^OK"; printf "окно 2.5 "; bash tests/run.sh ui25.py 2>/dev/null | grep -c "^OK"; printf "окно 2.4 "; bash tests/run.sh ui24.py 2>/dev/null | grep -c "^OK"; printf "окно 2.3 "; bash tests/run.sh ui23.py 2>/dev/null | grep -c "^OK"; printf "окно 2.2 "; bash tests/run.sh ui22.py 2>/dev/null | grep -c "^OK"; printf "окно 2.1 "; bash tests/run.sh ui21.py 2>/dev/null | grep -c "^OK"
