# mfi-mpower-local

Bring an abandoned **Ubiquiti mFi mPower** power strip back to life without the mFi controller, without the cloud and **without flashing anything**.

You get, on the original firmware:

- a small web page to switch each outlet and see its power draw (English and Czech)
- a local REST API for Home Assistant, Node-RED or your own scripts
- on/off schedules that run inside the strip, so they keep working when the Wi-Fi is down

The stock firmware runs `/etc/persistent/rc.poststart` about three minutes after boot. This project puts a few shell scripts there and nothing else. A factory reset removes them.

## Is it dead, or just lost?

A strip that only blinks amber is usually looking for a Wi-Fi network that no longer exists. Seen on an EU 3-port unit:

| LED | Meaning |
|---|---|
| Blinking amber | Looking for its configured Wi-Fi |
| Faster blinking after a long press on reset | Reset done, setup network is up |
| Steady blue | Connected |

## Tested on

| Model | Firmware | Status |
|---|---|---|
| mPower 3-port EU (`P3E`) | MF.v2.1.11 | Works |
| mPower 3-port US (`P3U`) | MF.v2.1.x | Should work, not tested |
| 1, 6 and 8-port models | | Refused by the installer; the scripts assume three outlets |

## Before you start

- Unplug everything that must not lose power. The relays can click during a restart.
- **Never open the strip while it is plugged in.** Nothing here requires opening it.
- You need Python 3.8+ and the OpenSSH client. Both are available on Windows, macOS and Linux.

## 1. Reset

Hold the reset button until the LED goes out, then release it. The strip opens an unprotected network called `mFi XXXXXX`.

## 2. Connect to it

Join that network. If your computer gets no address, set one by hand: `192.168.2.50`, mask `255.255.255.0`. The strip is `192.168.2.20`, user `ubnt`, password `ubnt`.

While the strip is in this state, anyone nearby can control it. Do not leave it like that.

## 3. Back up the flash

```
python mfi.py backup --host 192.168.2.20 my-backup
```

Reads all 8 MB and verifies them against checksums made on the strip. Keep the backup private: it contains your configuration and Ubiquiti's firmware.

## 4. Move it to your Wi-Fi

The strip supports 2.4 GHz and WPA2 only. Check the Wi-Fi password on another device first, because with a wrong one you have to start again from the reset.

```
python mfi.py wifi --ssid MyIoT --tz "CET-1CEST,M3.5.0,M10.5.0/3"
```

This also sets a new password for the strip and turns telnet off. Schedules use this time zone. The format is a [POSIX TZ string](https://www.gnu.org/software/libc/manual/html_node/TZ-Variable.html), so summer time works.

Optional: `--pubkey ~/.ssh/mfi_rsa.pub` installs an SSH key. It has to be `ssh-rsa` (`ssh-keygen -t rsa -b 2048`).

## 5. Install the page and API

Find the strip's new address in your router and reserve it there, then:

```
python mfi.py install --host 192.168.1.50
python mfi.py test --host 192.168.1.50
```

The installer prints a link that stores the API key in your browser. Running it again updates the scripts and keeps your key, names and schedules.

Outlet names are in `/etc/persistent/mfi/names.conf` on the strip. After editing it, run `cfgmtd -w -p /etc` to save it to flash.

## REST API

| | |
|---|---|
| `GET /api/status` | Everything: outlets, power, energy, schedules, clock |
| `GET /api/outlets/1` | One outlet |
| `PUT /api/outlets/1` | `{"on":true}` or `{"on":false}` |
| `PUT /api/outlets/1/schedule` | `{"enabled":true,"on":"08:00","off":"16:00"}` |

Writes need the `X-Api-Key` header. Reads are open to your network.

```
curl -X PUT -H "X-Api-Key: YOUR_KEY" -d '{"on":true}' http://192.168.1.50:8081/api/outlets/1
```

## Good to know

- A schedule acts at its on and off times and once after a restart. Switching by hand in between stays in effect until the next scheduled change.
- After a power cut all outlets are **on** until the scripts start, about three to four minutes.
- Schedules wait until the clock is set over NTP. If you block the strip from the internet, still allow NTP (UDP 123).
- Small loads read as 0 W. A small pump did. Use `on` to tell whether an outlet is on, not the power.
- `energy_since_boot_kwh` starts again at zero after a restart. `energy_month_kwh` is updated by the stock firmware once an hour and has not been verified over a longer period.
- Saving a schedule writes to flash. Do not do it in a loop.
- Polling every 10 seconds or slower is plenty for this CPU.

## Security

The strip still runs Linux 2.6.32 and an SSH server from 2008, and nobody patches them. This project does not change that. Keep the strip on a separate IoT network and never expose it to the internet. The API is plain HTTP, so anyone who can capture traffic on that network can read the key.

## Newer system: OpenWrt (experimental)

> **Tested on one strip: EU 3-port mPower (P3E, board 0xe653) with stock firmware 2.1.11.** It booted from flash, joined the Wi-Fi, took over the settings, switched and metered all three outlets and kept everything over a restart. It has only run for hours so far, not months. The US 3-port and other models are untested. The 3-port has no Ethernet, so if Wi-Fi does not come up, the only way back is to open the strip and use UART or SPI. Do the trial start from RAM first.

[`openwrt/`](openwrt) builds OpenWrt 25.12.6 (Linux 6.12) for the 3-port mPower with a bigger version of the page and API above: a calendar, a power-on state, a password and your own scripts. Images are under [Releases](https://github.com/ok2nmz/mfi-mpower-local/releases). v0.2.0 has everything below except the `.local` name and port 80, but that image has only been tested against a simulated strip, not flashed to a real one. v0.1.0 was flashed and tested on a real strip and is older than the features below. GitHub Actions also builds every change and runs its programs against a simulated strip.
- On first boot it takes over the Wi-Fi, password, SSH key, names, schedules and API key from the stock settings partition, which it never writes. The image itself contains no credentials.
- If the Wi-Fi is gone for about ten minutes, it opens the network `mFi rescue XXXX` for ten minutes at a time. The password is your API key and the strip is at `192.168.2.20`.
- If no stock settings are found, the rescue password, the API key and the root password are the Wi-Fi MAC address: 12 lowercase characters without colons. Anyone nearby can see that address, so change them right away.
- Out of the box all outlets are switched on after a restart and the calendar is empty.
- Do not touch the reset button while plugging the strip in. The bootloader then erases the stock settings, and with them the Wi-Fi that the new system would take over.
- There is no over-current protection in software.
- SSH login is `root` instead of `ubnt`.

### What it can do

Everything is set on the page at `http://ADDRESS` and stays on the strip. The strip also answers to its name, `http://mfi-XXXXXX.local` with the last six characters of its MAC address. Choose a better one under System, for example `mpower` for `http://mpower.local`. Port 8081 works too, as on the stock system.

- **Calendar**: up to 12 time windows per outlet, each with its own weekdays and, if you like, a date range. A window may run over midnight; it belongs to the day it starts on. The outlet is on inside any window and off outside. Switching by hand lasts until the next change.
- **Timers**: on or off for 30 minutes, an hour or three, then back to the calendar. Without a calendar it goes back to the state before.
- **Power chart** of the last 24 hours. It is kept in RAM and starts again after a restart.
- **After a power cut**: on, off, or as before. `As before` needs about ten seconds to notice a change. Once the clock is set, the calendar takes over.
- **Scripts** in Lua 5.4 (`.lua`), ucode (`.uc`) or shell (`.sh`), edited, started and stopped on the page, optionally started after power-on. Each may use 5 MB of address space and runs at low priority; about 10 MB are free in total, so several greedy scripts can still bring the strip to a restart. If the strip restarts within three minutes of starting them, they stay off the next time, so a bad script cannot lock you out.

```lua
-- switch outlet 2 off when it has drawn less than 5 W for ten minutes
local mfi = require "mfi"
local low = 0
while true do
  low = (mfi.is_on(2) and mfi.power(2) < 5) and low + 1 or 0
  if low >= 10 then mfi.off(2); mfi.log("outlet 2 off"); low = 0 end
  mfi.sleep(60)
end
```

The `mfi` module has `on(i)`, `off(i)`, `set(i, bool)`, `is_on(i)`, `power(i)`, `voltage(i)`, `current(i)`, `sleep(seconds)`, `log(...)` and `http(url [, body])`. HTTP only, no HTTPS.

### Control from a home automation system

Let the strip carry out the plan and let the other system only ask for exceptions, each with a time limit:

```
curl -X PUT -H "X-Api-Key: YOUR_KEY" -d '{"on":true,"minutes":15,"by":"home"}' http://ADDRESS/api/outlets/1
```

Repeat it every few minutes while it should last. If the other system dies, the command runs out and the strip goes back to its own calendar, or to the state before. `hold` in the status shows who asked and how long it still lasts. If `hold` disappears early, somebody switched by hand or the strip restarted. `DELETE /api/outlets/1/hold` ends it at once.

### Password and API

The strip serves its own API documentation with ready-made examples at `http://ADDRESS/docs.html`.

Reading the state is open to your network. Everything that changes something needs HTTP Basic login (any user name) or the API key. **Set a password on the page first.** Until then the API key works as the password. Five wrong attempts lock that address out for a minute.

The API key may switch outlets and change their settings, nothing else. Scripts run as root, so they always need the password. It travels unencrypted, so do not reuse one.

| | | Needs |
|---|---|---|
| `GET /api/status`, `/api/outlets/1`, `/api/system` | State | nothing |
| `GET /api/history` | Average power every 5 minutes, 24 hours | nothing |
| `PUT /api/outlets/1` | `{"on":true}`, optionally `minutes` (1 to 1440) and `by` | key or password |
| `DELETE /api/outlets/1/hold` | Ends a timed command | key or password |
| `PUT /api/outlets/1/config` | any of `name`, `boot` (`on`, `off`, `last`), `rules` | key or password |
| `PUT /api/outlets/1/schedule` | `{"enabled":true,"on":"08:00","off":"16:00"}`, replaces all rules by one | key or password |
| `GET /api/scripts`, `GET` `PUT` `DELETE /api/scripts/x.lua` | `{"code":"...","autostart":false}` | password |
| `POST /api/scripts/x.lua/start`, `/stop` | | password |
| `PUT /api/system` | `{"timezone":"CET-1CEST,M3.5.0,M10.5.0/3"}`, `{"hostname":"mpower"}` | password |
| `PUT /api/system/password` | `{"password":"..."}` | password |
| `GET /api/system/log`, `POST /api/system/reboot` | | password |

```
curl -u mfi -X PUT -H "Content-Type: application/json" http://ADDRESS/api/outlets/1/config \
  -d '{"boot":"off","rules":[{"enabled":true,"days":[1,2,3,4,5],"on":"08:00","off":"16:00"}]}'
```

Days are 1 (Monday) to 7 (Sunday).

### Trial start from RAM

[`ramboot`](openwrt/trial/ramboot.c) starts a trial variant from the running stock firmware **without writing to flash**. All of flash is read-only in the trial system, and any restart or power cycle returns to the stock firmware. If the trial finds no Wi-Fi within about five minutes it is meant to restart by itself; that part is not proven on hardware. If nothing happens for ten minutes, unplug the strip for a few seconds.

`ramboot check` loads and verifies the image and changes nothing. `ramboot go` starts it. Both take the kernel size and checksum, the root file system size and checksum (32-bit FNV-1a, hexadecimal), and read both files from standard input, kernel first.

### Writing it to flash

1. Make a full backup (step 3 above) and keep it on your computer.
2. Move anything important to another socket. Use power that will not fail.
3. Copy `...-squashfs-factory.bin` to `/tmp/fwupdate.bin` on the strip and compare its checksum.
4. Run `/sbin/fwupdate.real -c; echo $?`. It only checks the file and must print `0`.
5. Start the stock upgrade routine detached, because it stops the Wi-Fi: `/usr/etc/syswrapper.sh upgrade2 </dev/null >/dev/null 2>&1 &`
6. Do not touch the strip for ten minutes. It took under three minutes here.

Use `syswrapper.sh upgrade2`, not `fwupdate -m`: on 2.1.11 that script only sets a marker that nothing reads, and restarts.
The board support and relay driver come from [siujacky/unifi-mfi-socket](https://github.com/siujacky/unifi-mfi-socket), whose documentation records hardware tests only on the 8-port US model. Everything in `openwrt/` is GPL-2.0. Lua is downloaded from lua.org during the build and is MIT licensed.

## Related projects

- [magcode/mpower-tools](https://github.com/magcode/mpower-tools): MQTT client and boot state for the stock firmware
- [cracauer/mFI-mPower-updated-sshd](https://github.com/cracauer/mFI-mPower-updated-sshd): newer SSH server
- [feiglein74/mpower](https://github.com/feiglein74/mpower): control over the stock HTTP API, tested on the EU 3-port

## License

MIT, see [LICENSE](LICENSE), except the [`openwrt/`](openwrt) folder, which is [GPL-2.0](openwrt/LICENSE). Not affiliated with Ubiquiti. No Ubiquiti code or firmware is included. Use at your own risk.
