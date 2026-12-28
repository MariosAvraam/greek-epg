"""Builds a custom EPG whose channel IDs/names match the IPTV provider's channel names.
Usage: python build_epg.py  (downloads sources)   or   python build_epg.py --local  (uses local .gz files)
"""
import csv, datetime, gzip, io, sys, urllib.request, collections, re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

SOURCES = {
    'greektv': ('https://ext.greektv.app/epg/epg.xml.gz', 'greektv.xml.gz'),
    'gr1': ('https://epgshare01.online/epgshare01/epg_ripper_GR1.xml.gz', 'gr1.xml.gz'),
    'cy1': ('https://epgshare01.online/epgshare01/epg_ripper_CY1.xml.gz', 'cy1.xml.gz'),
}
LOCAL = '--local' in sys.argv

# Used only when the main source has no programmes for a channel.
# Each pair was checked: both sources list the same schedule.
FALLBACK = {('greektv', a): ('gr1', b) for a, b in {
    'alpha': 'ALPHA.gr', 'smile': 'SMILE.gr', 'ant1': 'ANT1.gr', 'mega': 'MEGA.HD.gr',
    'skai': 'SKAI.gr', 'open': 'OPEN.BEYOND.gr', 'star': 'STAR.gr', 'ert1': 'ΕΡΤ1.HD.gr',
    'ert3': 'ΕΡΤ3.HD.gr', 'Eurosport1': 'Eurosport.1.HD.gr', 'Eurosport2': 'Eurosport.2.HD.gr',
    'NatGeoWild': 'Nat.Geo.Wild.gr', 'novalife': 'Novalife.gr',
    **{'novasports%d' % i: 'Novasports%d.gr' % i for i in range(1, 7)},
    **{'novacinema%d' % i: 'Novacinema%d.gr' % i for i in range(1, 5)},
    **{'magenta_sport_%d' % i: 'Magenta.Sport.%d.gr' % i for i in (1, 2, 3, 4, 5, 6, 9)},
    **{'magenta_cinema_%d' % i: 'Magenta.Cinema.%d.HD.gr' % i for i in (1, 2, 3)},
}.items()}

def load(name):
    url, fn = SOURCES[name]
    if LOCAL:
        raw = open(fn, 'rb').read()
    else:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        raw = urllib.request.urlopen(req, timeout=120).read()
    return gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw

all_rows = list(csv.DictReader(open('channel_mapping.csv', encoding='utf-8-sig')))
rows = [r for r in all_rows if r['guide_channel_id']]
needed = collections.defaultdict(set)
for r in rows:
    key = (r['guide_source'], r['guide_channel_id'])
    for src, c in (key, FALLBACK.get(key, key)): needed[src].add(c)

progs = collections.defaultdict(list)   # (source, channel) -> [programme xml without channel attr]
loaded = set()
for src, ids in needed.items():
    try:
        data = load(src)
        loaded.add(src)
    except Exception as e:
        print('WARNING could not load', src, e); continue
    for ev, el in ET.iterparse(io.BytesIO(data), events=('end',)):
        if el.tag == 'programme':
            c = el.get('channel')
            if c in ids:
                el.attrib.pop('channel')
                progs[(src, c)].append(ET.tostring(el, encoding='unicode').strip())
            el.clear()
        elif el.tag == 'channel':
            el.clear()

for key, backup in FALLBACK.items():
    if not progs.get(key) and progs.get(backup):
        print('using backup for', key, '->', backup)
        progs[key] = progs[backup]

# output ids: provider channel name always; provider EPG id too when it is unambiguous
targets = collections.OrderedDict()   # output channel id -> (source, channel)
pid_map = collections.defaultdict(set)
for r in rows: 
    if r['provider_epg_id'] and r['provider_epg_id'] != 'TS':
        pid_map[r['provider_epg_id']].add((r['guide_source'], r['guide_channel_id']))
for r in rows:
    key = (r['guide_source'], r['guide_channel_id'])
    if not progs.get(key): continue
    targets.setdefault(r['provider_channel'], key)
    pid = r['provider_epg_id']
    if pid and pid != 'TS' and len(pid_map[pid]) == 1:
        targets.setdefault(pid, key)

# Channels with a provider ID but no real guide would otherwise show another
# channel's programmes from the provider's own EPG, so give them a neutral placeholder.
blank = []
for r in all_rows:
    name = r['provider_channel']
    pid = r['provider_epg_id']
    if pid and name not in targets and name not in blank:
        if not r['guide_channel_id'] or (pid == 'TS' and r['guide_source'] in loaded):
            blank.append(name)

out = io.StringIO()
out.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="marios-custom-epg">\n')
for cid in targets:
    out.write('<channel id=%s><display-name>%s</display-name></channel>\n' % (quoteattr(cid), escape(cid)))
for cid in blank:
    out.write('<channel id=%s><display-name>%s</display-name></channel>\n' % (quoteattr(cid), escape(cid)))
for cid, key in targets.items():
    a = ' channel=%s' % quoteattr(cid)
    for p in progs[key]:
        out.write(p.replace('<programme', '<programme' + a, 1) + '\n')
start = datetime.datetime.now(datetime.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
for cid in blank:
    for i in range(-6, 30):   # 4-hour blocks, yesterday to 5 days ahead
        a, b = (start + datetime.timedelta(hours=4 * j) for j in (i, i + 1))
        out.write('<programme start="%s +0000" stop="%s +0000" channel=%s><title>No guide available</title></programme>\n'
                  % (a.strftime('%Y%m%d%H%M%S'), b.strftime('%Y%m%d%H%M%S'), quoteattr(cid)))
out.write('</tv>\n')
with gzip.open('epg.xml.gz', 'wt', encoding='utf-8') as f: f.write(out.getvalue())
print('channels written:', len(targets), '| placeholders:', len(blank), '| sources with data:', len(progs))
