#!/usr/bin/env python3
"""Revive a Ubiquiti mFi mPower strip on its stock firmware. Nothing is flashed.

  backup   read the whole 8 MB flash to a folder and verify it
  wifi     move the strip from its setup network to your Wi-Fi
  install  add the local web page, REST API and outlet schedules
  test     check the API (read-only unless --switch is given)

Needs Python 3.8+ and the OpenSSH client. No other packages.
"""
import argparse, getpass, hashlib, http.client, io, json, os, re, secrets, subprocess, sys, tarfile, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = (("u-boot", 0x40000), ("u-boot-env", 0x10000), ("kernel", 0x100000), ("rootfs", 0x660000),
         ("cfg", 0x40000), ("EEPROM", 0x10000))
MODELS = ("P3E", "P3U")


class Strip:
    """Commands on the strip over SSH. Its 2008 SSH server needs legacy algorithms."""

    def __init__(self, host, identity=None):
        self.host = host
        self.identity = identity
        self.password = None if identity else getpass.getpass(f"SSH password for ubnt@{host} (factory default: ubnt): ")

    def run(self, cmd, data=b"", timeout=60):
        args = ["ssh", "-T", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=10",
                "-o", "UserKnownHostsFile=" + "~/.ssh/known_hosts_mfi",
                "-o", "HostKeyAlgorithms=+ssh-rsa", "-o", "KexAlgorithms=+diffie-hellman-group1-sha1",
                "-o", "Ciphers=+aes128-cbc,3des-cbc", "-o", "MACs=+hmac-sha1"]
        env, ask = dict(os.environ), None
        if self.identity:
            args += ["-i", self.identity, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
                     "-o", "PubkeyAcceptedAlgorithms=+ssh-rsa"]
        else:
            # the password travels in this child's environment, never on a command line
            fd, ask = tempfile.mkstemp(suffix=".cmd" if os.name == "nt" else ".sh")
            code = "import os;print(os.environ['MFI_PW'])"
            with os.fdopen(fd, "w") as f:
                f.write(f'@"{sys.executable}" -c "{code}"\n' if os.name == "nt"
                        else f'#!/bin/sh\nexec "{sys.executable}" -c "{code}"\n')
            os.chmod(ask, 0o700)
            env.update(SSH_ASKPASS=ask, SSH_ASKPASS_REQUIRE="force", DISPLAY=env.get("DISPLAY", "x"), MFI_PW=self.password)
            args += ["-o", "PubkeyAuthentication=no", "-o", "NumberOfPasswordPrompts=1"]
        try:
            r = subprocess.run(args + ["ubnt@" + self.host, cmd], input=data, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=env, timeout=timeout)
        finally:
            if ask:
                os.remove(ask)
        if r.returncode:
            raise SystemExit(f"Command failed on the strip ({r.returncode}): {r.stderr.decode(errors='replace').strip()[:400]}")
        return r.stdout

    def text(self, cmd, data=b"", timeout=60):
        return self.run(cmd, data, timeout).decode(errors="replace")

    def check_model(self):
        info = self.text("cat /etc/board.info /etc/version")
        model = re.search(r"board\.shortname=(\S+)", info)
        model = model.group(1) if model else "unknown"
        if model not in MODELS:
            raise SystemExit(f"This is a {model}. Only the 3-port mPower ({', '.join(MODELS)}) is supported; nothing was changed.")
        if "MF.v2.1." not in info:
            raise SystemExit("Unexpected firmware version; nothing was changed.")
        return model


def edit_cfg(text, changes):
    """Replace or append key=value lines and keep every other line as it is."""
    left, out = dict(changes), []
    for line in text.replace("\r", "").splitlines():
        k = line.split("=", 1)[0]
        out.append(f"{k}={left.pop(k)}" if k in left else line)
    return "\n".join(out + [f"{k}={v}" for k, v in left.items()]) + "\n"


def wifi_changes(ssid, psk, pw_hash, tz):
    n = "wpasupplicant.profile.1.network.1."
    c = {"wireless.1.ssid": ssid, "wireless.1.security": "none",
         "wpasupplicant.status": "enabled", "wpasupplicant.device.1.status": "enabled",
         "wpasupplicant.device.1.devname": "ath0", "wpasupplicant.device.1.driver": "madwifi",
         "wpasupplicant.device.1.profile": "WPA-PSK", "wpasupplicant.profile.1.status": "enabled",
         "wpasupplicant.profile.1.name": "WPA-PSK", n + "key_mgmt.1.name": "WPA-PSK", n + "proto.1.name": "RSN",
         n + "pairwise.1.name": "CCMP", n + "ssid": ssid, n + "psk": psk, n + "eap.1.status": "disabled",
         "ebtables.3.status": "enabled",
         "ebtables.3.cmd": "-t broute -A BROUTING --protocol 0x888e --in-interface ath0 -j DROP",
         "netconf.1.ip": "0.0.0.0", "radio.1.channel": "0", "telnetd.status": "disabled",
         "system.timezone": tz, "users.1.password": pw_hash}
    for k in ("wireless.2", "wireless.3", "radio.1.virtual.1", "radio.1.virtual.2", "bridge", "dhcpd", "dhcpd.1",
              "netconf.2", "netconf.3", "netconf.4", "dnsmasq", "iptables"):
        c[k + ".status"] = "disabled"
    return c


def ask_new(prompt, low, high):
    while True:
        a = getpass.getpass(prompt)
        if not (low <= len(a) <= high and a.isascii() and a.isprintable() and a == a.strip() and not set(a) & set('"\\')):
            print(f"  {low}-{high} plain ASCII characters, without quotes or backslashes.")
        elif a != getpass.getpass("Again: "):
            print("  They do not match.")
        else:
            return a


def cmd_backup(a):
    s = Strip(a.host, a.identity)
    print("Model", s.check_model())
    os.makedirs(a.folder, exist_ok=True)
    if os.listdir(a.folder):
        raise SystemExit("The backup folder is not empty.")
    print("Reading 8 MB, this can take a minute or two...")
    blob = s.run("cat " + " ".join(f"/dev/mtdblock{i}" for i in range(6)), timeout=600)
    sums = [l.split()[0] for l in s.text("for i in 0 1 2 3 4 5; do md5sum /dev/mtdblock$i; done", timeout=120).splitlines()]
    if len(blob) != sum(p[1] for p in PARTS):
        raise SystemExit(f"Unexpected size {len(blob)}; the backup was not written.")
    pos, good = 0, True
    for i, (name, size) in enumerate(PARTS):
        part = blob[pos:pos + size]
        pos += size
        ok = hashlib.md5(part).hexdigest() == sums[i]
        good &= ok
        with open(os.path.join(a.folder, f"mtd{i}-{name}.bin"), "wb") as f:
            f.write(part)
        print("OK      " if ok else "MISMATCH", name)
    if not good:
        raise SystemExit("Backup is NOT reliable, run it again into an empty folder.")
    print("Backup verified. Keep it private: it contains your configuration and keys.")


def cmd_wifi(a):
    if not re.fullmatch(r'[\x20-\x7e]{1,32}', a.ssid) or set(a.ssid) & set('"\\'):
        raise SystemExit("The network name must be plain ASCII without quotes or backslashes.")
    if not re.fullmatch(r"[A-Za-z0-9<>+,./:-]{3,60}", a.tz):
        raise SystemExit("--tz must be a POSIX time zone such as CET-1CEST,M3.5.0,M10.5.0/3")
    s = Strip(a.host, a.identity)
    print("Model", s.check_model())
    print("Check the Wi-Fi password on another device first: with a wrong one the strip needs another reset.")
    psk = ask_new(f"Password of Wi-Fi {a.ssid}: ", 8, 63)
    pw = ask_new("NEW password for the strip (user ubnt): ", 10, 63)
    if a.pubkey:
        pub = open(a.pubkey, encoding="ascii").read().strip()
        if not pub.startswith("ssh-rsa "):
            raise SystemExit("The strip only accepts ssh-rsa keys (ssh-keygen -t rsa -b 2048).")
        s.run("umask 077; mkdir -p /etc/persistent/.ssh && cat > /etc/persistent/.ssh/authorized_keys", pub.encode() + b"\n")
    pw_hash = s.text("openssl passwd -1 -stdin", pw.encode() + b"\n").strip()
    if not re.fullmatch(r"\$1\$[./0-9A-Za-z]{1,8}\$[./0-9A-Za-z]{22}", pw_hash):
        raise SystemExit("Could not hash the password; nothing was changed.")
    old = s.text("cat /tmp/system.cfg")
    if "wireless.1.ssid=" not in old or "users.1.password=" not in old:
        raise SystemExit("Unexpected configuration; nothing was changed.")
    new = edit_cfg(old, wifi_changes(a.ssid, psk, pw_hash, a.tz)).encode("ascii")
    if s.text("umask 077; cat > /tmp/new.cfg && wc -c < /tmp/new.cfg", new).strip() != str(len(new)):
        raise SystemExit("Transfer failed; nothing was changed.")
    s.run("cp /tmp/new.cfg /tmp/system.cfg && rm /tmp/new.cfg && cfgmtd -w -p /etc")
    s.run("(sleep 2; reboot) >/dev/null 2>&1 </dev/null &")
    print(f"Saved. The strip restarts and should join {a.ssid} in about a minute (steady blue LED).")


def package():
    """The device files as a plain ustar archive, which the strip's old tar understands."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, mode in (("mfi", 0o755), ("mfi/www", 0o755), ("mfi/daemon.sh", 0o755), ("mfi/lighttpd.conf", 0o644),
                           ("mfi/www/api.sh", 0o644), ("mfi/www/index.html", 0o644), ("rc.poststart", 0o755)):
            t = tarfile.TarInfo(name)
            t.mode, t.mtime = mode, int(time.time())
            if mode == 0o755 and name in ("mfi", "mfi/www"):
                t.type = tarfile.DIRTYPE
                tar.addfile(t)
                continue
            with open(os.path.join(HERE, "device", name), "rb") as f:
                body = f.read().replace(b"\r\n", b"\n")
            t.size = len(body)
            tar.addfile(t, io.BytesIO(body))
    return buf.getvalue()


def cmd_install(a):
    s = Strip(a.host, a.identity)
    print("Model", s.check_model())
    if s.text("cd /etc/persistent; [ -f rc.poststart ] && ! grep -q /etc/persistent/mfi/daemon.sh rc.poststart && echo other; true").strip():
        raise SystemExit("The strip already has a different /etc/persistent/rc.poststart; merge it by hand. Nothing was changed.")
    s.run("tar -xf - -C /etc/persistent", package())
    s.run("cd /etc/persistent/mfi; "
          "[ -f names.conf ] || for i in 1 2 3; do echo $i Outlet $i; done > names.conf; "
          "[ -f schedule.conf ] || for i in 1 2 3; do echo $i 0 08:00 16:00; done > schedule.conf")
    # only a missing key is created, so an update keeps existing clients working
    s.run("umask 077; cd /etc/persistent/mfi; if [ -s api.key ]; then cat > /dev/null; else cat > api.key; fi", secrets.token_hex(16).encode())
    s.run("for f in /etc/persistent/rc.poststart /etc/persistent/mfi/daemon.sh /etc/persistent/mfi/www/api.sh; do sh -n $f || exit 1; done")
    s.run("for p in daemon lighttpd; do kill -9 $(cat /var/run/mfi/$p.pid 2>/dev/null) 2>/dev/null; done; "
          "sh /etc/persistent/rc.poststart; cfgmtd -w -p /etc")
    key = s.text("cat /etc/persistent/mfi/api.key").strip()
    print(f"Installed and saved.\nPage (stores the key in that browser): http://{a.host}:8081/#key={key}\nAPI key: {key}")


def cmd_test(a):
    key = a.key or getpass.getpass("API key: ").strip()
    failed = []

    def req(method, path, body=None, k=None):
        c = http.client.HTTPConnection(a.host, 8081, timeout=20)
        c.request(method, path, body=body, headers={"X-Api-Key": k} if k else {})
        r = c.getresponse()
        t = r.read().decode("utf-8", "replace")
        try:
            return r.status, json.loads(t)
        except ValueError:
            return r.status, t

    def check(name, ok, detail=""):
        if not ok:
            failed.append(name)
        print("PASS" if ok else "FAIL", name, detail)

    code, st = req("GET", "/api/status")
    if code != 200 or not isinstance(st, dict):
        raise SystemExit(f"FAIL /api/status answered {code}")
    print(json.dumps(st, indent=1, ensure_ascii=False))
    check("three outlets", [o["id"] for o in st["outlets"]] == [1, 2, 3])
    check("clock is set", st["time_synced"])
    for path, want in (("/", 200), ("/api/outlets/2", 200), ("/api/outlets/4", 404), ("/api/x", 404), ("/api.sh?r=outlet&id=1;reboot", 404)):
        check(f"GET {path} -> {want}", req("GET", path)[0] == want)
    for path in ("/api.key", "/../api.key", "/%2e%2e/api.key", "/..%2fapi.key"):
        check(f"key not readable at {path}", key not in str(req("GET", path)[1]))
    check("no key -> 401", req("PUT", "/api/outlets/1", '{"on":true}')[0] == 401)
    check("wrong key -> 401", req("PUT", "/api/outlets/1", '{"on":true}', "0")[0] == 401)
    for body in ('{"on":2}', '{"on":true};reboot', "", "x" * 2000):
        check(f"bad body {body[:18]!r} -> 400", req("PUT", "/api/outlets/1", body, key)[0] == 400)
    if a.switch:
        path = f"/api/outlets/{a.switch}"
        orig = req("GET", path)[1]["on"]
        try:
            for v in (not orig, orig):
                code = req("PUT", path, json.dumps({"on": v}), key)[0]
                time.sleep(2)
                check(f"outlet {a.switch} -> {v}", code == 200 and req("GET", path)[1]["relay"] == v)
        finally:
            req("PUT", path, json.dumps({"on": orig}), key)
    else:
        now = [o["on"] for o in req("GET", "/api/status")[1]["outlets"]]
        check("nothing was switched", now == [o["on"] for o in st["outlets"]])
    print("FAILED: " + ", ".join(failed) if failed else "ALL OK")
    raise SystemExit(bool(failed))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, fn, host in (("backup", cmd_backup, None), ("wifi", cmd_wifi, "192.168.2.20"), ("install", cmd_install, None), ("test", cmd_test, None)):
        q = sub.add_parser(name)
        q.set_defaults(fn=fn)
        q.add_argument("--host", default=host, required=host is None, help="address of the strip")
        if name != "test":
            q.add_argument("-i", "--identity", help="ssh-rsa private key; without it the password is asked for")
        if name == "backup":
            q.add_argument("folder", help="new or empty folder for the backup")
        if name == "wifi":
            q.add_argument("--ssid", required=True, help="2.4 GHz WPA2 network")
            q.add_argument("--tz", default="UTC0", help="POSIX time zone, e.g. CET-1CEST,M3.5.0,M10.5.0/3")
            q.add_argument("--pubkey", help="ssh-rsa public key to install for later logins")
        if name == "test":
            q.add_argument("--key", help="API key; asked for when omitted")
            q.add_argument("--switch", type=int, choices=(1, 2, 3), help="also toggle this outlet and restore it")
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
