"""Skan lokalny bez publikacji. --sync wysyła wyłącznie migawkę własnego węzła."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scanner.engine7 import run

REPO='https://github.com/bezsnu1/perelki.git'
TRAILER='Co-authored-by: OpenBot <335604065+openbotgit[bot]@users.noreply.github.com>'


def publish(src, repo=REPO, tries=5):
    # Osobny klon + bezkonfliktowy commit na wierzchu FETCH_HEAD (bez rebase w katalogu roboczym).
    import random
    src=Path(src)
    rel='data/feeds7/'+src.name
    raw=src.read_bytes()
    local_stamp=int(json.loads(raw).get('stamp') or 0)
    msg='Perełki v9 · '+src.stem+'\n\n'+TRAILER+'\n'
    with tempfile.TemporaryDirectory(prefix='perelki-sync-') as tmp:
        def git(*args,data=None,env=None,check=True):
            proc=subprocess.run(['git','-c','user.name=Perelki','-c','user.email=bot@perelki.local',*args],
                                cwd=tmp,input=data,capture_output=True,timeout=120,
                                env=dict(os.environ,GIT_TERMINAL_PROMPT='0',**(env or {})))
            if check and proc.returncode:
                raise RuntimeError('Nie udał się etap Git '+args[0]+'. Sprawdź dostęp do repozytorium.')
            return proc
        git('clone','-q','--depth=1','--single-branch','--branch','main','--filter=blob:none','--sparse',repo,'.')
        git('sparse-checkout','set','data/feeds7')
        for i in range(tries):
            if i:
                time.sleep(1.5+1.5*i+random.uniform(0.2,1.0))
                git('fetch','-q','--depth=1','origin','main')
            head=git('rev-parse','FETCH_HEAD' if i else 'HEAD').stdout.decode('utf-8','replace').strip()
            rem=git('show',head+':'+rel,check=False)
            if rem.returncode==0 and rem.stdout:
                try:
                    if int(json.loads(rem.stdout).get('stamp') or 0)>=local_stamp:
                        return False
                except ValueError:
                    pass
            with tempfile.TemporaryDirectory(prefix='perelki-idx-') as idxt:
                env={'GIT_INDEX_FILE':str(Path(idxt)/'index')}
                git('read-tree',head,env=env)
                blob=git('hash-object','-w','--stdin',data=raw).stdout.decode('utf-8','replace').strip()
                git('update-index','--add','--cacheinfo','100644,'+blob+','+rel,env=env)
                tree=git('write-tree',env=env).stdout.decode('utf-8','replace').strip()
            commit=git('commit-tree',tree,'-p',head,data=msg.encode('utf-8')).stdout.decode('utf-8','replace').strip()
            if git('push','-q','origin',commit+':refs/heads/main',check=False).returncode==0:
                return True
        raise RuntimeError(f'Nie udało się opublikować migawki po {tries} próbach')


def main(sync=False):
    ap=argparse.ArgumentParser()
    ap.add_argument('--node',choices=('server','laptop'),default='laptop' if os.name=='nt' else 'server')
    ap.add_argument('--fast',action='store_true')
    ap.add_argument('--once',action='store_true')
    ap.add_argument('--sync',action='store_true')
    ap.add_argument('--dry-run',action='store_true')
    args=ap.parse_args()
    out=ROOT/'data'/'runtime7'
    name=args.node+('-fast' if args.fast else '-full')
    report=run(ROOT,out,out/('site-'+name),args.node,fast=args.fast,dry=args.dry_run)
    print(json.dumps(report,ensure_ascii=False),flush=True)
    if not report['stores_ok']:
        return 2
    if (sync or args.sync) and not args.dry_run:
        sent=publish(out/'feeds7'/(name+'.json'))
        print(json.dumps(dict(pushed=sent,stores_ok=report['stores_ok'],offers=report['offers'])))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
