"""Exercise the actual UI handler against the HTTP backup response envelope."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.parametrize('confirmed', [False, True])
def test_restore_confirmation_uses_verified_backup_preview(confirmed):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is required to execute the browser handler')
    html = Path('src/meloshelf/presentation/web/index.html').read_text(encoding='utf-8')
    handler = html.split("$('backupRestoreCurrent').onclick=async()=>{", 1)[1].split('\n  };', 1)[0]
    code = r'''
const assert=require('node:assert/strict');
const elements={backupFile:{value:'F:\\Demo\\backup.zip'},backupStatus:{textContent:''}};
const $=id=>elements[id],num=String;
const T=(key,fallback,args={})=>fallback.replace(/\{(\w+)\}/g,(_,k)=>args[k]??'{'+k+'}');
const calls=[];let dialog;
const api=async(path,body)=>{
 calls.push({path,body});
 if(path.endsWith('preview-current'))return {backup:{current_tracks:7,restored_tracks:5,artwork_files:2,schema:32,archive_sha256:'verified-digest'}};
 return {backup:{recovery_backup:'F:\\Demo\\recovery.zip'}};
};
const UI={confirm:async options=>{dialog=options;return CONFIRMED}};
const report=error=>{throw error};
(async()=>{HANDLER})().then(()=>{
 assert.equal(dialog.lines[0],'Current: 7 songs. Backup: 5 songs and 2 pictures (schema 32).');
 assert.equal(calls.length,CONFIRMED?2:1);
 if(CONFIRMED){assert.equal(calls[1].body.archive_sha256,'verified-digest');assert.equal(calls[1].body.confirm,true)}
}).catch(error=>{console.error(error);process.exitCode=1});
'''.replace('CONFIRMED', json.dumps(confirmed)).replace('HANDLER', handler)
    result = subprocess.run([node, '-e', code], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
