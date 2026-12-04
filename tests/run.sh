#!/bin/bash
# запуск одного теста: bash tests/run.sh t16.py
# Данные — во временной папке (APPDATA подменяется), настоящие настройки не трогаются.
D=$(mktemp -d)
export PYTHONUSERBASE="${PYTHONUSERBASE:-$APPDATA/Python}"
W=$D; command -v cygpath >/dev/null && W=$(cygpath -w "$D")
APPDATA="$W" QT_QPA_PLATFORM=${QPA-} PYTHONIOENCODING=utf-8 python -u tests/$1 . "${@:2}"
E=$?; rm -rf "$D"; exit $E
