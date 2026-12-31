#!/bin/sh
# Local REST API. Reads are open on the LAN, writes need the X-Api-Key header.
D=/etc/persistent/mfi
P=/proc/power
R=/var/run/mfi

reply() {
	printf 'Status: %s\r\nContent-Type: application/json\r\nCache-Control: no-store\r\n\r\n%s\n' "$1" "$2"
	exit 0
}

outlet() {
	i=$1
	name=$(sed -n "s/^$i //p" $D/names.conf)
	set -- $(grep "^$i " $D/schedule.conf)
	m=$(cat "/etc/persistent/data/$(date +%Y-%m):$i" 2>/dev/null)
	awk -v i="$i" -v name="$name" -v en="${2:-0}" -v on="${3:-08:00}" -v off="${4:-16:00}" -v m="${m:-0}" \
		-v o="$(cat $P/output$i)" -v r="$(cat $P/relay$i)" -v w="$(cat $P/active_pwr$i)" \
		-v v="$(cat $P/v_rms$i)" -v a="$(cat $P/i_rms$i)" -v pf="$(cat $P/pf$i)" -v c="$(cat $P/cf_count$i)" 'BEGIN {
		printf "{\"id\":%d,\"name\":\"%s\",\"on\":%s,\"relay\":%s,", i, name, (o+0 ? "true" : "false"), (r+0 ? "true" : "false")
		printf "\"power_w\":%.1f,\"voltage_v\":%.1f,\"current_a\":%.3f,\"power_factor\":%.2f,", w, v, a, pf
		printf "\"energy_since_boot_kwh\":%.4f,\"energy_month_kwh\":%.4f,", c*0.0003125, m*0.0003125
		printf "\"schedule\":{\"enabled\":%s,\"on\":\"%s\",\"off\":\"%s\"}}", (en+0 ? "true" : "false"), on, off }'
}

id=$(echo "$QUERY_STRING" | sed -n 's/^r=[a-z]*&id=\([1-3]\)$/\1/p')
r=$(echo "$QUERY_STRING" | sed -n 's/^r=\([a-z]*\).*$/\1/p')

case "$REQUEST_METHOD $r" in
"GET status")
	synced=false
	[ "$(date +%Y)" -ge 2024 ] && synced=true
	up=$(cut -d. -f1 /proc/uptime)
	reply "200 OK" "{\"device\":\"mFi mPower\",\"time\":\"$(date +%Y-%m-%dT%H:%M:%S)\",\"timezone\":\"$(date +%Z)\",\"time_synced\":$synced,\"uptime_s\":$up,\"outlets\":[$(outlet 1),$(outlet 2),$(outlet 3)]}"
	;;
"GET outlet")
	[ -n "$id" ] || reply "404 Not Found" '{"error":"unknown outlet"}'
	reply "200 OK" "$(outlet $id)"
	;;
"PUT outlet"|"POST outlet"|"PUT schedule"|"POST schedule")
	;;
*)
	reply "404 Not Found" '{"error":"not found"}'
	;;
esac

# --- writes ---
key=$(cat $D/api.key)
[ -n "$key" ] && [ "$HTTP_X_API_KEY" = "$key" ] || reply "401 Unauthorized" '{"error":"missing or wrong X-Api-Key"}'
[ -n "$id" ] || reply "404 Not Found" '{"error":"unknown outlet"}'
case "$CONTENT_LENGTH" in
''|*[!0-9]*|????*) reply "400 Bad Request" '{"error":"body required, at most 999 bytes"}' ;;
esac
body=$(dd bs=1 count="$CONTENT_LENGTH" 2>/dev/null | tr -d ' \t\r\n')

if [ "$r" = outlet ]; then
	case "$body" in
	'{"on":true}') v=1 ;;
	'{"on":false}') v=0 ;;
	*) reply "400 Bad Request" '{"error":"expected {\"on\":true} or {\"on\":false}"}' ;;
	esac
	echo $v > $P/output$id
	logger -t mfi-api "outlet $id set to $v by $REMOTE_ADDR"
	reply "200 OK" "$(outlet $id)"
fi

en=$(echo "$body" | sed -n 's/^{.*"enabled":\(true\|false\)[,}].*$/\1/p')
on=$(echo "$body" | sed -n 's/^{.*"on":"\([0-2][0-9]:[0-5][0-9]\)"[,}].*$/\1/p')
off=$(echo "$body" | sed -n 's/^{.*"off":"\([0-2][0-9]:[0-5][0-9]\)"[,}].*$/\1/p')
case "$on$off" in *2[4-9]:*) on= ;; esac
[ -n "$en" ] && [ -n "$on" ] && [ -n "$off" ] && [ "$on" != "$off" ] || \
	reply "400 Bad Request" '{"error":"expected {\"enabled\":true,\"on\":\"08:00\",\"off\":\"16:00\"}"}'
[ $en = true ] && e=1 || e=0
mkdir $R/lock 2>/dev/null || reply "409 Conflict" '{"error":"another change is being saved, retry"}'
{ grep -v "^$id " $D/schedule.conf; echo "$id $e $on $off"; } > $R/schedule.new
cp $R/schedule.new $D/schedule.conf
rm -f $R/applied$id
cfgmtd -w -p /etc >/dev/null 2>&1
rc=$?
rmdir $R/lock
[ $rc = 0 ] || reply "500 Internal Server Error" '{"error":"schedule is active but could not be saved to flash"}'
logger -t mfi-api "schedule $id: $e $on $off by $REMOTE_ADDR"
reply "200 OK" "$(outlet $id)"
