# args: <dir> <log>
D=$1
L=$2
cd "$D" || exit 1
if command -v nohup >/dev/null 2>&1; then
  nohup ./timer_songyuan fake-shell < stage.sh > $L 2>&1 &
elif command -v setsid >/dev/null 2>&1; then
  setsid ./timer_songyuan fake-shell < stage.sh > $L 2>&1 &
else
  ./timer_songyuan fake-shell < stage.sh > $L 2>&1 &
fi
echo STARTED
