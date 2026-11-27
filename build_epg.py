"""Builds a custom EPG whose channel IDs/names match the IPTV provider's channel names.
Usage: python build_epg.py  (downloads sources)   or   python build_epg.py --local  (uses local .gz files)
"""
import csv, gzip, io, sys, urllib.request, collections, re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

SOURCES = {
    'greektv': ('https://ext.greektv.app/epg/epg.xml.gz', 'greektv.xml.gz'),
    'gr1': ('https://epgshare01.online/epgshare01/epg_ripper_GR1.xml.gz', 'gr1.xml.gz'),
    'cy1': ('https://epgshare01.online/epgshare01/epg_ripper_CY1.xml.gz', 'cy1.xml.gz'),
}
LOCAL = '--local' in sys.argv

def load(name):
    url, fn = SOURCES[name]
    if LOCAL:
        raw = open(fn, 'rb').read()
    else:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        raw = urllib.request.urlopen(req, timeout=120).read()
    return gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw

rows = list(csv.DictReader(open('channel_mapping.csv', encoding='utf-8-sig')))
rows = [r for r in rows if r['guide_channel_id']]
needed = collections.defaultdict(set)
for r in rows: needed[r['guide_source']].add(r['guide_channel_id'])

progs = collections.defaultdict(list)   # (source, channel) -> [programme xml without channel attr]
for src, ids in needed.items():
    try:
        data = load(src)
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

out = io.StringIO()
out.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv generator-info-name="marios-custom-epg">\n')
for cid in targets:
    out.write('<channel id=%s><display-name>%s</display-name></channel>\n' % (quoteattr(cid), escape(cid)))
for cid, key in targets.items():
    a = ' channel=%s' % quoteattr(cid)
    for p in progs[key]:
        out.write(p.replace('<programme', '<programme' + a, 1) + '\n')
out.write('</tv>\n')
with gzip.open('epg.xml.gz', 'wt', encoding='utf-8') as f: f.write(out.getvalue())
print('channels written:', len(targets), '| sources with data:', len(progs))
