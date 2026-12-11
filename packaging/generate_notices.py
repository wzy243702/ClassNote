"""Retain license files from the exact installed distributions used in the build."""
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import shutil

ROOT=Path(__file__).resolve().parent.parent
LICENSES=ROOT/'docs'/'licenses'

def main():
    LICENSES.mkdir(parents=True,exist_ok=True)
    items=[]
    for dist in sorted(metadata.distributions(),key=lambda d:d.metadata['Name'].lower()):
        name=dist.metadata['Name']
        if name.lower() in {'pip'}:continue
        target=LICENSES/(re.sub(r'[^A-Za-z0-9_.-]','_',name)+'-'+dist.version)
        retained=[]
        for entry in dist.files or []:
            rel=Path(str(entry))
            if '__pycache__' in rel.parts or rel.suffix in ('.py','.pyi','.pyc'):continue
            if not any(re.match(r'^(licenses?|copying|copyright|notice|thirdpartynotices)([._-]|$)',part,re.I) for part in rel.parts):continue
            source=Path(dist.locate_file(entry))
            if source.is_file():
                parts=rel.parts
                index=next(i for i,part in enumerate(parts) if re.match(r'^(licenses?|copying|copyright|notice|thirdpartynotices)([._-]|$)',part,re.I))
                destination=target.joinpath(*parts[index:])
                destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(source,destination)
                retained.append(str(destination.relative_to(ROOT)).replace('\\','/'))
        if target.exists():
            retained=sorted(set(retained)|{str(file.relative_to(ROOT)).replace('\\','/') for file in target.rglob('*') if file.is_file()})
        license_name=dist.metadata.get('License-Expression') or dist.metadata.get('License') or '未标明，需人工核对'
        items.append({'name':name,'version':dist.version,'declared_license':license_name,'retained_files':retained})
    (ROOT/'packaging'/'dependency-licenses.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Retained license files:',sum(len(d['retained_files']) for d in items))
    print('No license file:',[d['name'] for d in items if not d['retained_files']])

if __name__=='__main__':main()
