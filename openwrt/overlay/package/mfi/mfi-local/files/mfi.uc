// SPDX-License-Identifier: GPL-2.0-or-later
// Shared by the web API and the rules daemon.
'use strict';
import { readfile, open, rename, unlink } from 'fs';

export const C = '/etc/mfi', P = '/proc/power', R = '/var/run/mfi';

// write a file so that a power cut leaves the old or the new version, never half of it
export function save(path, text) {
	let f = open(path + '.new', 'w', 0600);
	if (!f || f.write(text) != length(text) || !f.close() || !rename(path + '.new', path)) {
		unlink(path + '.new');
		return false;
	}
	return true;
};

// A timed command: { on, until (seconds since boot), back (state before), by }.
// It lives in RAM and ends by itself, so the strip never depends on whoever sent it.
export function load_hold(i) {
	try { return json(readfile(R + '/hold' + i)); } catch (e) { return null; }
};

export function mins(s) {
	return int(substr(s, 0, 2), 10) * 60 + int(substr(s, 3, 2), 10);
};

function is_time(s) {
	return type(s) == 'string' && match(s, /^([01][0-9]|2[0-3]):[0-5][0-9]$/) != null;
}

function is_date(s) {
	return type(s) == 'string' && match(s, /^20[0-9][0-9]-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$/) != null;
}

// a checked copy of the rules, or null
export function clean_rules(list) {
	if (type(list) != 'array' || length(list) > 12)
		return null;
	let out = [];
	for (let r in list) {
		if (type(r) != 'object' || type(r.enabled) != 'bool' || !is_time(r.on) || !is_time(r.off) || r.on == r.off)
			return null;
		let days = [];
		if (type(r.days ?? [ 1 ]) != 'array')
			return null;
		for (let d = 1; d <= 7; d++)
			if (r.days == null || index(r.days, d) >= 0)
				push(days, d);
		if (!length(days) || (r.days != null && length(days) != length(r.days)))
			return null;
		let c = { enabled: r.enabled, days, on: r.on, off: r.off };
		if (r.from != null || r.to != null) {
			if (!is_date(r.from) || !is_date(r.to) || r.from > r.to)
				return null;
			c.from = r.from;
			c.to = r.to;
		}
		push(out, c);
	}
	return out;
};

function day_ok(r, t) {
	if (index(r.days, t.wday) < 0)
		return false;
	let d = sprintf('%04d-%02d-%02d', t.year, t.mon, t.mday);
	return r.from == null || (d >= r.from && d <= r.to);
}

// true or false as the rules say, null without an active rule.
// A window over midnight belongs to the day it starts on.
export function wanted(rules, now) {
	let today = localtime(now), m = today.hour * 60 + today.min, res = null;
	// around noon of the day before, right also when that day had 23 or 25 hours
	let before = localtime(now - m * 60 - 43200);
	for (let r in rules) {
		if (!r.enabled)
			continue;
		let a = mins(r.on), b = mins(r.off);
		if (a < b ? (day_ok(r, today) && m >= a && m < b)
			  : ((day_ok(r, today) && m >= a) || (day_ok(r, before) && m < b)))
			return true;
		res = false;
	}
	return res;
};

// settings of all outlets; taken over from schedule.conf the first time
export function load_outlets() {
	let all = null;
	try { all = json(readfile(C + '/outlets.json')); } catch (e) { }
	let old = {};
	if (type(all) != 'object') {
		all = {};
		for (let line in split(readfile(C + '/schedule.conf') ?? '', '\n')) {
			let f = split(trim(line), ' ');
			if (length(f) == 4 && f[1] == '1')
				old[f[0]] = { enabled: true, on: f[2], off: f[3] };
		}
	}
	for (let i in [ '1', '2', '3' ]) {
		let o = all[i] ?? {}, s = old[i];
		o.rules = clean_rules(o.rules ?? (s ? [ s ] : [])) ?? [];
		if (index([ 'on', 'off', 'last' ], o.boot) < 0)
			o.boot = s?.enabled ? 'off' : 'on';
		all[i] = o;
	}
	return all;
};