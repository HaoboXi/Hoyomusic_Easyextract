"""Schema-free manifest evidence, reused from the verified wire investigation."""
from pathlib import Path
from hoyo_audio_studio.extraction.protobuf_wire import wire
from hoyo_audio_studio.application.export_service import file_hash


def read_manifest(path):
    path=Path(path);raw=path.read_bytes()
    result={'path':str(path),'sha256':file_hash(path),'size':len(raw),'status':'recognized_protobuf','entries':[],'versions':[]}
    try:
        fields=wire(raw)
        def visit(items,language='global/sfx',trail=''):
            labels=[r.get('text') for r in items if r['field']==1 and r.get('text') and not r['text'].endswith(('.pck','.bin'))]
            if labels and labels[0] in ['Chinese(ZH)','English(US)','Japanese(JA)','Korean(KR)']:language=labels[0]
            scalars={r['field']:r['value'] for r in items if r['wire_type']==0}
            for row in items:
                text=row.get('text','');location=trail+'/'+str(row['field'])
                if text.endswith(('.pck','.bin')):
                    result['entries'].append({'name':text,'manifest_id':result['sha256'],'manifest_path':str(path),'offset':row.get('data_offset'),'field_path':location,'language':language,'declared_size':scalars.get(2),'content_hash64':str(scalars.get(3,'')),'type':Path(text).suffix[1:]})
                elif text and text[0].isdigit() and len(text.split('.'))==3 and all(p.isdigit() for p in text.split('.')):
                    result['versions'].append({'value':text,'field':row['field'],'offset':row.get('data_offset')})
                if 'fields' in row:visit(row['fields'],language,location)
        visit(fields)
    except (ValueError,IndexError,UnicodeError) as exc:
        result.update(status='unsupported_manifest',error=str(exc))
    return result
