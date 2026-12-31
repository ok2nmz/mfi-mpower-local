#!/bin/sh
# Keeps the local web server running and applies the outlet schedules.
# A schedule acts only at its on/off time (and once after boot), so a manual
# switch in between stays in effect until the next scheduled change.
D=/etc/persistent/mfi
R=/var/run/mfi
trap '' HUP
mkdir -p $R
rmdir $R/lock 2>/dev/null
echo $$ > $R/daemon.pid

mins() { # HH:MM -> minutes; the leading 1 avoids octal 08/09
	h=${1%:*}; m=${1#*:}
	echo $(( (1$h - 100) * 60 + 1$m - 100 ))
}

while :; do
	pid=$(cat $R/lighttpd.pid 2>/dev/null)
	if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
		lighttpd -f $D/lighttpd.conf
	fi
	# without network time the clock says 1970: leave the outlets alone
	if [ "$(date +%Y)" -ge 2024 ]; then
		now=$(mins "$(date +%H:%M)")
		while read id en on off; do
			[ "$en" = 1 ] || continue
			a=$(mins $on); b=$(mins $off); want=0
			if [ $a -lt $b ]; then
				[ $now -ge $a ] && [ $now -lt $b ] && want=1
			else
				{ [ $now -ge $a ] || [ $now -lt $b ]; } && want=1
			fi
			if [ "$(cat $R/applied$id 2>/dev/null)" != $want ]; then
				echo $want > /proc/power/output$id
				echo $want > $R/applied$id
				logger -t mfi-sched "outlet $id -> $want"
			fi
		done < $D/schedule.conf
	fi
	sleep 10
done
