"""Parameterised version of the validated wwiser XML/event traversal."""
import collections
import functools
import xml.etree.ElementTree as ET
from pathlib import Path


def parse_objects(path):
    parser=ET.XMLPullParser(['end']);parser.feed('<banks>');objects=[]
    def take():
        for _,root in parser.read_events():
            if root.tag!='root':continue
            bid=int(Path(root.get('filename')).stem)
            for obj in root.findall('.//list[@name="listLoadedItem"]/object'):
                ident=obj.find('./field[@name="ulID"]')
                if ident is None:continue
                fields=collections.defaultdict(list);names={}
                for field in obj.findall('.//field'):
                    key,value=field.get('name'),field.get('value')
                    try:
                        if field.get('type') in ['tid','sid'] or key in ['StreamType','ulPluginID','fDuration','fLookAheadTime','ulNumSamples','ulSampleRate']:
                            fields[key].append(float(value) if '.' in str(value) else int(value))
                    except (TypeError,ValueError):pass
                    if field.get('hashname'):names[key]=field.get('hashname')
                objects.append({'id':int(ident.get('value')),'bank_id':bid,'type':obj.get('name'),'fields':dict(fields),'names':names})
            root.clear()
    with Path(path).open('rb') as stream:
        while chunk:=stream.read(1024*1024):parser.feed(chunk);take()
    parser.feed('</banks>');take();parser.close()
    return objects


def map_events(objects,media):
    by_id=collections.defaultdict(list);by_key={}
    for obj in objects:by_id[obj['id']].append(obj);by_key[obj['bank_id'],obj['id']]=obj
    @functools.lru_cache(None)
    def direct(key):
        obj=by_key[key];target_bank=obj['fields'].get('bankID',[obj['bank_id']])[0];children=[]
        for field in ['ulActionID','idExt','ulChildID','SegmentID','segmentID','audioNodeId','ulPlayID']:
            for ident in obj['fields'].get(field,[]):
                hits=by_id.get(ident,[])
                hits=[o for o in hits if o['bank_id']==target_bank] or [o for o in hits if o['bank_id']==obj['bank_id']] or hits
                children.extend((o['bank_id'],o['id']) for o in hits)
        return set(children)
    @functools.lru_cache(None)
    def leaves(key):
        queue=[key];seen=set();result=set()
        while queue:
            current=queue.pop()
            if current in seen:continue
            seen.add(current);obj=by_key[current]
            if obj['type'] in ['CAkSound','CAkMusicTrack']:
                result.update((current[0],current[1],mid) for mid in obj['fields'].get('sourceID',[]) if mid)
            queue.extend(direct(current))
        return sorted(result)
    media_ids={int(r['media_id']) for r in media};rows=[]
    for event in objects:
        if event['type']!='CAkEvent':continue
        for aid in event['fields'].get('ulActionID',[]):
            actions=[o for o in by_id.get(aid,[]) if o['bank_id']==event['bank_id']] or by_id.get(aid,[])
            for action in actions:
                for bank_id,oid,mid in leaves((action['bank_id'],action['id'])):
                    source=by_key[bank_id,oid];plugin=source['fields'].get('ulPluginID',[0])[0]
                    kind='runtime_external_cookie' if plugin==0x00080001 else 'procedural_silence' if plugin==0x00650002 else 'file_media'
                    rows.append({'source_kind':kind,'plugin_id':plugin,'raw_source_id':mid,'event_id':event['id'],'event_name':event['names'].get('ulID',''),'event_bank_id':event['bank_id'],'action_id':aid,'source_object_id':oid,'source_type':source['type'],'source_bank_id':bank_id,'music_segment_ids':';'.join(map(str,source['fields'].get('DirectParentID',[]))) if source['type']=='CAkMusicTrack' else '','media_id':mid if kind=='file_media' else '','media_present':mid in media_ids if kind=='file_media' else '', 'eventlt_bank_ids':''})
    return rows
