#!/bin/bash
# Быстрый уровень тестов (3.0): только то, что задели изменённые файлы, параллельно, цель — 3–4 минуты.
# bash tests/quick.sh            — сравнить с последним выпуском (папка .released, её пишет скрипт выпуска) и прогнать нужное
# bash tests/quick.sh full       — весь набор (tests/all.sh), по расписанию и перед крупными версиями
# Итог: строка «БЫСТРЫЕ ТЕСТЫ: ок» или «БЫСТРЫЕ ТЕСТЫ: ПРОВАЛ» (и какие).
[ "$1" = "full" ] && { bash tests/all.sh; exit $?; }
REL=${REL:-.released}
changed=()
for f in *.py; do
  if [ ! -f "$REL/$f" ] || ! cmp -s "$f" "$REL/$f"; then changed+=("${f%.py}"); fi
done
[ ! -d "$REL" ] && { echo "нет снимка прошлого выпуска: гоняю всё"; bash tests/all.sh; exit $?; }
echo "изменены: ${changed[*]:-ничего}"
# всегда: главный путь ответа, команды, устойчивость
sel="t15 t28 t31 t32 t33 t34"
for m in "${changed[@]}"; do
  case "$m" in
    guard|agent_core|agent_ops|agent_remote) sel="$sel t22 t30 t29";;     # защита и атаки
    app|pages*|widgets|theme) sel="$sel ui27 t18";;                     # окно
    twin) sel="$sel t30 t22";;
    media*) sel="$sel t20 t21";;
  esac
  for t in $(grep -l -E "(^|[ ,])(import|from) ([a-z_, ]*\b)?$m\b|\b$m\." tests/t[0-9]*.py 2>/dev/null); do sel="$sel $(basename "$t" .py)"; done
done
sel=$(echo $sel | tr ' ' '\n' | awk '!s[$0]++' | tr '\n' ' ')
echo "гоняю: $sel"
T0=$(date +%s); out=$(mktemp -d)
for t in $sel; do
  [ -f tests/$t.py ] || continue
  ( bash tests/run.sh $t.py > "$out/$t.txt" 2>&1 ) &
  while [ "$(jobs -rp | wc -l)" -ge 4 ]; do sleep 1; done       # не больше 4 сразу
done
wait
bad=""
for t in $sel; do
  [ -f "$out/$t.txt" ] || continue
  if [[ $t == ui* ]] || ! grep -q "провалов" "$out/$t.txt"; then   # окно и старые тесты (только строки OK/FAIL)
    [ "$(grep -c '^OK' "$out/$t.txt")" = 0 ] && bad="$bad $t"
    r="OK: $(grep -c '^OK' "$out/$t.txt"), FAIL: $(grep -c '^FAIL' "$out/$t.txt")"; grep -q "^FAIL\|Traceback" "$out/$t.txt" && bad="$bad $t"
  else
    r=$(grep -E "^FAIL|провалов|Error|ОШИБКА" "$out/$t.txt" | tr '\n' ' ')
    { [ -z "$r" ] || echo "$r" | grep -qE "FAIL|провалов [1-9]|Error|ОШИБКА"; } && bad="$bad $t"
  fi
  echo "$t $r"
done
rm -rf "$out"
echo "время: $(( $(date +%s) - T0 )) с"
[ -z "$bad" ] && { echo "БЫСТРЫЕ ТЕСТЫ: ок"; exit 0; }
echo "БЫСТРЫЕ ТЕСТЫ: ПРОВАЛ:$bad"; exit 1
