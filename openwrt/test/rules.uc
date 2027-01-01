// Calendar logic with fixed dates. Run with TZ=CET-1CEST,M3.5.0,M10.5.0/3
import { wanted, clean_rules } from 'mfi';
let bad = 0;
function at(y, mo, d, h, mi) { return timelocal({ year: y, mon: mo, mday: d, hour: h, min: mi, sec: 0, isdst: -1 }); }
function t(name, r, when, want) { let c = clean_rules(r), w = c ? wanted(c, when) : 'invalid'; if (w !== want) { bad++; print('FAIL ', name, ' got ', w, '\n'); } }
let day = [ { enabled: true, on: '08:00', off: '16:00' } ], night = [ { enabled: true, days: [ 7 ], on: '22:00', off: '06:00' } ];
t('before', day, at(2027,1,1,7,59), false); t('start', day, at(2027,1,1,8,0), true); t('end', day, at(2027,1,1,15,59), true); t('after', day, at(2027,1,1,16,0), false);
t('sunday evening', night, at(2027,1,3,23,0), true); t('monday morning', night, at(2027,1,4,5,59), true); t('monday 6', night, at(2027,1,4,6,0), false);
t('sunday morning', night, at(2027,1,3,5,0), false); t('monday evening', night, at(2027,1,4,23,0), false); t('saturday', night, at(2027,1,2,23,0), false);
let two = [ { enabled: true, on: '08:00', off: '11:00' }, { enabled: true, on: '13:00', off: '16:00' } ];
t('first', two, at(2027,1,1,10,0), true); t('gap', two, at(2027,1,1,12,0), false); t('second', two, at(2027,1,1,14,0), true);
let range = [ { enabled: true, on: '20:00', off: '02:00', from: '2027-02-27', to: '2027-02-28' } ];
t('range day 1', range, at(2027,2,27,21,0), true); t('day before', range, at(2027,2,26,21,0), false); t('night after last day', range, at(2027,3,1,1,0), true); t('next evening', range, at(2027,3,1,21,0), false);
t('none', [], at(2027,1,1,10,0), null); t('disabled', [ { enabled: false, on: '08:00', off: '16:00' } ], at(2027,1,1,10,0), null);
t('summer time day', day, at(2027,3,28,8,0), true); t('night into summer time', [ { enabled: true, days: [ 6 ], on: '22:00', off: '06:00' } ], at(2027,3,28,5,30), true);
t('night into winter time', [ { enabled: true, days: [ 6 ], on: '22:00', off: '06:00' } ], at(2027,10,31,5,30), true); t('late on the long day', [ { enabled: true, days: [ 6 ], on: '22:00', off: '23:59' } ], at(2027,10,31,23,30), false);
t('long day, night to monday', [ { enabled: true, days: [ 7 ], on: '22:00', off: '06:00' } ], at(2027,11,1,0,30), true); t('short day, night to monday', [ { enabled: true, days: [ 7 ], on: '22:00', off: '06:00' } ], at(2027,3,29,0,30), true);
print(bad ? 'FAILED\n' : 'calendar ALL OK\n');