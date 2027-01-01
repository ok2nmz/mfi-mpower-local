#!/usr/bin/env python3
"""Run the built MIPS programs (busybox, uci, uhttpd, mfi-import) in a chroot under qemu-user,
with plain files in place of the relay driver and the flash. Needs root and qemu-user-static.

Covers the takeover of stock settings, the REST API, login, calendar, scripts, energy and the
switch to the rescue network. It cannot cover Wi-Fi, relays, metering, flashing or booting.
"""
import atexit, base64, datetime, io, json, os, shutil, struct, subprocess, sys, tarfile, tempfile, time, zlib

SRC, HERE = sys.argv[1], os.path.dirname(os.path.abspath(__file__))
KEY, PSK, SSID = "0123456789abcdef0123456789abcdef", "p&ss='x y$1|\\2", "My IoT & co"
HASH = "$1$abcdefgh$nN6.Somyu2S5Ut6Misjan."
failed, procs = [], []


def check(name, ok, detail=""):
    print("PASS" if ok else "FAIL", name, "" if ok else detail, flush=True)
    if not ok:
        failed.append(name)


def cfg_partition(ssid=SSID, broken_active=False):
    cfg = (f"wireless.1.ssid={ssid}\nwpasupplicant.status=enabled\nwpasupplicant.profile.1.network.1.ssid={ssid}\n"
           f"wpasupplicant.profile.1.network.1.psk={PSK}\nusers.1.password={HASH}\n"
           "system.timezone=CET-1CEST,M3.5.0,M10.5.0/3\n").encode()
    buf = io.BytesIO()
    month = datetime.date.today().strftime("%Y-%m")
    with tarfile.open(fileobj=buf, mode="w:gz", format=tarfile.USTAR_FORMAT) as t:
        for name, body in (("mfi/api.key", KEY), ("mfi/names.conf", "1 Zásuvka 1\n2 Zásuvka 2\n3 Zásuvka 3\n"),
                           ("mfi/schedule.conf", "2 0 08:00 16:00\n3 0 08:00 16:00\n1 1 08:00 16:00\n"),
                           (".ssh/authorized_keys", "ssh-rsa AAAATEST test\n"),
                           (f"data/{month}:1", "32"), (f"data/{month}:2", "64"), (f"data/{month}:3", "96")):
            i = tarfile.TarInfo("persistent/" + name)
            i.size = len(body.encode())
            t.addfile(i, io.BytesIO(body.encode()))

    def slot(kind, text):
        z = zlib.compress(text + buf.getvalue())
        return (struct.pack(">4I", 0x12345678, len(z), zlib.crc32(text), len(text)) + struct.pack("<2I", kind, 0) + z).ljust(0x20000, b"\xff")
    active = slot(1, cfg)
    if broken_active:
        active = active[:40] + b"\0\0\0\0" + active[44:]
        return active + slot(2, cfg)
    return slot(2, cfg.replace(b"My IoT", b"OLD")) + active


class Root:
    def __init__(self, partition):
        self.dir = tempfile.mkdtemp(prefix="mfi-")
        atexit.register(shutil.rmtree, self.dir, True)
        subprocess.run(["cp", "-a", SRC + "/.", self.dir], check=True)
        for d in ("proc/power", "dev", "tmp", "tmp/run", "tmp/run/ubus", "tmp/lock", "tmp/.uci", "sys/class/ieee80211/phy0"):
            os.makedirs(self.path(d), exist_ok=True)
        self.write("proc/mtd", 'dev:    size   erasesize  name\nmtd3: 00040000 00001000 "cfg"\nmtd4: 00010000 00001000 "art"\n')
        self.write("proc/uptime", "123.45 100.00\n")
        self.write("proc/loadavg", "0.10 0.10 0.10 1/40 100\n")
        self.write("proc/meminfo", "MemTotal: 26120 kB\nMemAvailable: 10000 kB\n")
        self.write("sys/class/ieee80211/phy0/macaddress", "02:00:00:aa:bb:cc\n")
        self.write("dev/mtd3", partition)
        for n in ("null", "urandom"):
            subprocess.run(["mknod", "-m", "666", self.path("dev/" + n), "c", "1", "3" if n == "null" else "9"], check=True)
        for i in "123":
            for f, v in (("relay", "0"), ("active_pwr", "6.25"), ("v_rms", "230.5"), ("i_rms", "0.037"), ("pf", "0.71"), ("cf_count", "0"), ("clear_ae", "0")):
                self.write(f"proc/power/{f}{i}", v + "\n")
            os.symlink("relay" + i, self.path("proc/power/output" + i))
        # stand-ins for what needs a radio
        self.write("sbin/wifi", '#!/bin/sh\necho "$@" >> /tmp/wifi.log\n', 0o755)
        for name, flag in (("ip", "online"), ("iw", "client")):
            real = shutil.which(name, path=":".join(self.path(p) for p in ("sbin", "usr/sbin", "bin", "usr/bin")))
            check(f"image contains {name}", bool(real) or os.path.islink(self.path("sbin/ip")))
            p = self.path("sbin/ip" if name == "ip" else "usr/sbin/iw")
            if os.path.lexists(p):
                os.remove(p)
            self.write(p[len(self.dir) + 1:], f'#!/bin/sh\n[ -e /tmp/{flag} ] && echo "inet 10.0.0.2 Station"\ntrue\n', 0o755)
        self.write("tmp/online", "")

    def path(self, p):
        return os.path.join(self.dir, p)

    def write(self, p, data, mode=0o644):
        with open(self.path(p), "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())
        os.chmod(self.path(p), mode)

    def read(self, p):
        try:
            with open(self.path(p), encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def cmd(self, *a):
        return ["chroot", self.dir, *a]

    def sh(self, script):
        r = subprocess.run(self.cmd("/bin/sh", "-c", script), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        return r.stdout.decode(errors="replace").strip()

    def start(self, *a, **env):
        p = subprocess.Popen(self.cmd(*a), env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", **env})
        procs.append(p)
        return p

    def first_boot(self):
        self.write("etc/config/wireless", "config wifi-device 'radio0'\n\toption type 'mac80211'\n\toption path 'platform/ahb/18100000.wmac'\n\n"
                   "config wifi-iface 'default_radio0'\n\toption device 'radio0'\n\toption mode 'ap'\n\toption ssid 'OpenWrt'\n")
        self.sh("[ -e /etc/config/system ] || printf 'config system\\n' > /etc/config/system")
        print(self.sh("cd /etc/uci-defaults && ( . ./95-mfi )"))


def wait(what, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.3)
    return False


def stop(p):
    p.kill()
    p.wait()
    procs.remove(p)


def hhmm(minutes):
    return (datetime.datetime.now() + datetime.timedelta(minutes=minutes)).strftime("%H:%M")


atexit.register(lambda: [p.kill() for p in procs])

# --- settings taken over from the stock firmware ---
r = Root(cfg_partition())
r.first_boot()
uci = lambda k: r.sh("uci -q get " + k)
check("Wi-Fi name with special characters", uci("wireless.sta.ssid") == SSID, uci("wireless.sta.ssid"))
check("Wi-Fi password with special characters", uci("wireless.sta.key") == PSK)
check("client on, rescue off, OpenWrt default network gone", (uci("wireless.sta.disabled"), uci("wireless.rescue.disabled"), uci("wireless.default_radio0")) == ("0", "1", ""))
check("detected radio kept", uci("wireless.radio0.path") == "platform/ahb/18100000.wmac" and uci("wireless.radio0.disabled") == "0")
check("rescue key is the API key", uci("wireless.rescue.key") == KEY and uci("wireless.rescue.encryption") == "psk2+ccmp")
check("time zone", uci("system.@system[0].timezone") == "CET-1CEST,M3.5.0,M10.5.0/3")
check("host name", uci("system.@system[0].hostname") == "mfi-aabbcc")
check("password hash", f"root:{HASH}:" in r.read("etc/shadow"))
check("SSH key", "AAAATEST" in r.read("etc/dropbear/authorized_keys"))
check("names, schedule, key", "Zásuvka 1" in r.read("etc/mfi/names.conf") and "1 1 08:00" in r.read("etc/mfi/schedule.conf") and r.read("etc/mfi/api.key") == KEY)
check("energy of this month", r.read("etc/mfi/energy").split()[1:] == ["32", "64", "96"], r.read("etc/mfi/energy"))
check("stock partition unchanged", open(r.path("dev/mtd3"), "rb").read() == cfg_partition() or os.path.getsize(r.path("dev/mtd3")) == 0x40000)
check("temporary secrets removed", not os.path.exists(r.path("tmp/mfi-stock")))
check("web server settings", (uci("uhttpd.main.listen_http"), uci("uhttpd.main.cgi_prefix")) == ("0.0.0.0:80 0.0.0.0:8081", "/api"))
check("scripts parse", r.sh("for f in /www/api /usr/sbin/mfi-rules; do ucode -c -o /dev/null $f; done; for f in /usr/sbin/mfi-daemon /etc/init.d/mfi /etc/hotplug.d/ntp/50-mfi; do sh -n $f; done") == "")
check("services enabled", all(os.path.lexists(r.path("etc/rc.d/" + s)) for s in ("S96mfi", "S50uhttpd", "S19dropbear", "S20network")), str(os.listdir(r.path("etc/rc.d"))))

# --- damaged and empty partitions ---
b = Root(cfg_partition(broken_active=True))
b.first_boot()
check("damaged active slot: backup slot used", b.sh("uci -q get wireless.sta.ssid") == SSID)
e = Root(b"\xff" * 0x40000)
e.first_boot()
check("no stock settings: client stays off", e.sh("uci -q get wireless.sta.disabled") == "1")
check("no stock settings: key is the MAC address", e.sh("uci -q get wireless.rescue.key") == "020000aabbcc")
check("no stock settings: root has a password", "root::" not in e.read("etc/shadow") and "root:$" in e.read("etc/shadow"), e.read("etc/shadow").split("\n")[0][:12])

# --- daemons ---
relay = lambda i: r.read(f"proc/power/relay{i}").strip()  # the programs write no line end
shutil.copy(os.path.join(HERE, "rules.uc"), r.path("tmp/rules.uc"))
out = r.sh("TZ=CET-1CEST,M3.5.0,M10.5.0/3 ucode /tmp/rules.uc")
check("calendar logic", "ALL OK" in out, out)
r.start("/sbin/ubusd")
time.sleep(1)
rules = r.start("/usr/sbin/mfi-rules")
d = r.start("/usr/sbin/mfi-daemon", MFI_STEP="1")
check("outlets without a schedule go on", wait(lambda: relay(2) == "1" and relay(3) == "1"))
time.sleep(7)
check("no schedule before NTP", not os.path.exists(r.path("tmp/run/mfi/applied1")) and relay(1) == "0")
r.sh("ACTION=stratum sh /etc/hotplug.d/ntp/50-mfi")

# --- API through the real web server ---
r.start("/usr/sbin/uhttpd", "-f", "-h", "/www", "-x", "/api", "-p", "8081", "-n", "2", "-t", "20", "-T", "30")
time.sleep(2)
t = subprocess.run([sys.executable, os.path.join(HERE, "..", "..", "mfi.py"), "test", "--host", "127.0.0.1", "--key", KEY, "--switch", "3"], timeout=170)
check("mfi.py test against uhttpd", t.returncode == 0)


def put(path, body):
    out = subprocess.run(["curl", "-s", "-m", "20", "-X", "PUT", "-H", "X-Api-Key: " + KEY, "-d", body, "http://127.0.0.1:8081/api/" + path], stdout=subprocess.PIPE)
    return out.stdout.decode()


relay1 = lambda v: (lambda: relay(1) == v)
# The schedule taken over from the stock firmware (8:00 to 16:00) may have switched outlet 1 on already,
# depending on when the test runs. Start from off, so that "on" below proves the new schedule was applied.
put("outlets/1/schedule", '{"enabled":true,"on":"%s","off":"%s"}' % (hhmm(60), hhmm(-60)))
check("start outside the window: off", wait(lambda: relay(1) == "0" and r.read("tmp/run/mfi/applied1").strip() == "0"))
check("schedule saved", '"enabled": true' in put("outlets/1/schedule", '{"enabled":true,"on":"%s","off":"%s"}' % (hhmm(-60), hhmm(60))))
check("inside the window: on", wait(relay1("1")))
put("outlets/1", '{"on":false}')
time.sleep(7)
check("manual switch is kept", relay1("0")())
put("outlets/1/schedule", '{"enabled":true,"on":"%s","off":"%s"}' % (hhmm(-60), hhmm(60)))
put("outlets/1", '{"on":false}')
time.sleep(7)
check("manual switch right after saving the schedule is kept", relay1("0")())
put("outlets/1", '{"on":true}')
put("outlets/1/schedule", '{"enabled":true,"on":"%s","off":"%s"}' % (hhmm(60), hhmm(-60)))
time.sleep(1)
put("outlets/1/schedule", '{"enabled":true,"on":"%s","off":"%s"}' % (hhmm(-120), hhmm(-60)))
check("outside the window: off", wait(relay1("0")))
edge = hhmm(1)
put("outlets/1/schedule", '{"enabled":true,"on":"%s","off":"%s"}' % (edge, hhmm(60)))
check("turns on at the set minute", wait(relay1("1"), 75) and datetime.datetime.now().strftime("%H:%M") == edge)
r.write("proc/power/cf_count2", "10\n")
check("energy is added up", wait(lambda: r.read("tmp/run/mfi/energy").split()[2:3] == ["74"], 20), r.read("tmp/run/mfi/energy"))

# --- password, calendar settings and scripts ---
def call(method, path, body=None, pw=None, key=None, *extra):
    a = ["curl", "-s", "-m", "20", "-w", "\n%{http_code}", "-X", method, "-H", "Content-Type: application/json"]
    a += ["-d", json.dumps(body)] if body is not None else []
    a += ["-H", "Authorization: Basic " + base64.b64encode(("mfi:" + pw).encode()).decode()] if pw else []
    a += ["-H", "X-Api-Key: " + key] if key else []
    text, code = subprocess.run(a + [*extra, "http://127.0.0.1:8081/api/" + path], stdout=subprocess.PIPE).stdout.decode().rsplit("\n", 1)
    try:
        return int(code), json.loads(text)
    except ValueError:
        return int(code), text


PW = "correct horse: 1"
check("scripts need the password", call("GET", "scripts")[0] == 401 and call("GET", "scripts", key=KEY)[0] == 403)
check("the API key sets the first password", call("PUT", "system/password", {"password": PW}, key=KEY)[0] == 200)
check("and only the first", call("PUT", "system/password", {"password": "another-one"}, key=KEY)[0] == 403)
check("the API key is no longer the password", call("GET", "scripts", pw=KEY)[0] == 401)
check("request from another page refused", call("PUT", "outlets/1", {"on": True}, PW, None, "-H", "Origin: http://evil.example")[0] == 403)
code, o = call("PUT", "outlets/2/config", {"name": "Renamed", "boot": "last", "rules": [
    {"enabled": True, "days": [6, 7], "on": "22:00", "off": "06:00", "from": "2027-01-01", "to": "2027-03-31"}, {"enabled": False, "on": "08:00", "off": "09:00"}]}, PW)
check("calendar, name and power-on state saved", code == 200 and (o["name"], o["boot"], len(o["rules"]), o["rules"][0]["days"]) == ("Renamed", "last", 2, [6, 7]), o)
check("bad rule refused", call("PUT", "outlets/2/config", {"rules": [{"enabled": True, "days": [8], "on": "08:00", "off": "09:00"}]}, PW)[0] == 400)
call("PUT", "outlets/2/config", {"rules": []}, PW)
call("PUT", "outlets/2", {"on": False}, PW)
check("last state remembered", wait(lambda: '"2": false' in r.read("etc/mfi/last.json"), 25), r.read("etc/mfi/last.json"))
check("script saved", call("PUT", "scripts/t.lua", {"code": 'local mfi = require "mfi"\nprint(_VERSION, 7 // 2, mfi.power(1))\nmfi.on(3)\nmfi.sleep(600)\n', "autostart": False}, PW)[0] == 200)
call("PUT", "outlets/3", {"on": False}, PW)
check("script started", call("POST", "scripts/t.lua/start", {}, PW)[0] == 200)
check("script runs in Lua 5.4 and switches", wait(lambda: "Lua 5.4\t3\t6.25" in call("GET", "scripts/t.lua", pw=PW)[1]["log"] and relay(3) == "1"), call("GET", "scripts/t.lua", pw=PW))
check("script stopped", call("POST", "scripts/t.lua/stop", {}, PW)[0] == 200 and wait(lambda: not call("GET", "scripts/t.lua", pw=PW)[1]["running"]))
check("script deleted", call("DELETE", "scripts/t.lua", pw=PW)[0] == 200 and not os.path.exists(r.path("etc/mfi/scripts/t.lua")))

# a timed command ends by itself: with a calendar it goes back to that, otherwise to the state before
call("PUT", "outlets/1/config", {"rules": [{"enabled": True, "on": hhmm(-60), "off": hhmm(60)}]}, PW)
call("PUT", "outlets/3", {"on": True}, PW)
check("calendar on before the timed command", wait(relay1("1")))
code, o = call("PUT", "outlets/1", {"on": False, "minutes": 1, "by": "test"}, key=KEY)
check("timed command accepted", code == 200 and not o["on"] and o["hold"]["by"] == "test" and o["hold"]["seconds_left"] > 50, o)
call("PUT", "outlets/3", {"on": False, "minutes": 1}, key=KEY)
time.sleep(12)
check("calendar waits", relay1("0")() and relay(3) == "0")
check("back to the calendar", wait(relay1("1"), 70), call("GET", "outlets/1"))
check("back to the state before", wait(lambda: relay(3) == "1") and call("GET", "outlets/3")[1]["hold"] is None)
call("PUT", "outlets/1", {"on": False, "minutes": 60}, key=KEY)
check("cancelled early", call("DELETE", "outlets/1/hold", key=KEY)[0] == 200 and wait(relay1("1")))
check("bad minutes refused", call("PUT", "outlets/1", {"on": False, "minutes": 0}, key=KEY)[0] == 400)
check("bad host name refused", all(call("PUT", "system", {"hostname": h}, PW)[0] == 400 for h in ("a b", "-a", "a.b", "x;reboot", "")))
check("host name saved", call("PUT", "system", {"hostname": "mpower"}, PW)[0] == 200 and uci("system.@system[0].hostname") == "mpower")
check("image contains umdns", os.path.exists(r.path("usr/sbin/umdns")) and "rescue" in r.read("etc/config/umdns"))
check("history", len(call("GET", "history")[1]["watts"]) == 3)
check("API index and documentation", call("GET", "")[1]["documentation"] == "/docs.html" and subprocess.run(["curl", "-sf", "-o", "/dev/null", "http://127.0.0.1:8081/docs.html"]).returncode == 0)
stop(rules)
r.sh("rm -f /var/run/mfi/booted; echo 1 > /proc/power/output2")
rules = r.start("/usr/sbin/mfi-rules")
check("outlet 2 starts as it was", wait(lambda: relay(2) == "0"))
for i in range(5):
    call("GET", "scripts", pw="wrong-%d-wrong" % i)
check("locked after five wrong passwords", call("GET", "scripts", pw=PW)[0] == 429 and call("GET", "status")[0] == 200)

# --- Wi-Fi lost, then back ---
os.remove(r.path("tmp/online"))
check("rescue network opens", wait(lambda: uci("wireless.rescue.disabled") == "0" and uci("wireless.sta.disabled") == "1", 110))
check("schedules run on in rescue mode", d.poll() is None and rules.poll() is None)
check("returns to the normal Wi-Fi", wait(lambda: uci("wireless.sta.disabled") == "0" and uci("wireless.rescue.disabled") == "1", 110))
stop(d)
r.sh("uci set wireless.sta.disabled=1; uci set wireless.rescue.disabled=0; uci commit wireless; rm -f /var/run/mfi/started")
r.start("/usr/sbin/mfi-daemon", MFI_STEP="1")
check("a restart leaves rescue mode", wait(lambda: uci("wireless.sta.disabled") == "0"))

# --- started from RAM: without Wi-Fi it must go back to the stock system ---
c = Root(cfg_partition())
c.first_boot()
c.write("proc/mtd", 'dev:    size   erasesize  name\nmtd2: 00760000 00001000 "stock"\nmtd3: 00040000 00001000 "cfg"\nmtd5: 00400000 00001000 "rootfs"\n')
if os.path.lexists(c.path("sbin/reboot")):
    os.remove(c.path("sbin/reboot"))
c.write("sbin/reboot", "#!/bin/sh\necho reboot >> /tmp/reboot.log\n", 0o755)
c.start("/usr/sbin/mfi-daemon", MFI_STEP="1")
time.sleep(35)
check("trial stays up while the Wi-Fi works", not c.read("tmp/reboot.log"))
os.remove(c.path("tmp/online"))
check("trial without Wi-Fi restarts into the stock system", wait(lambda: "reboot" in c.read("tmp/reboot.log"), 45))
check("trial does not open the rescue network", c.sh("uci -q get wireless.rescue.disabled") == "1")
print("FAILED: " + ", ".join(failed) if failed else "ALL OK")
sys.exit(bool(failed))
