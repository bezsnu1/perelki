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


def publish(src):
    # Osobny klon, aby nigdy nie zatwierdzić lokalnych plików użytkownika.
    rel='data/feeds7/'+src.name
    with tempfile.TemporaryDirectory(prefix='perelki-sync-') as tmp:
        def git(*args,check=True):
            proc=subprocess.run(['git',*args],cwd=tmp,capture_output=True,timeout=120,
                                env=dict(os.environ,GIT_TERMINAL_PROMPT='0'))
            if check and proc.returncode:
                raise RuntimeError('Nie udał się etap Git '+args[0]+'. Sprawdź dostęp do repozytorium.')
            return proc
        git('clone','-q','--depth=1','--single-branch','--branch','main','--filter=blob:none','--sparse',REPO,'.')
        git('sparse-checkout','set','data/feeds7')
        path=Path(tmp)/rel
        path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists() and json.loads(path.read_bytes())['stamp']>=json.loads(src.read_bytes())['stamp']:
            return False
        shutil.copyfile(src,path)
        git('add','--',rel)
        git('-c','user.name=Perelki','-c','user.email=bot@perelki.local','commit','-m',
            'Perełki v7 · '+src.stem+' [skip ci]\n\n'+TRAILER,'--',rel)
        for i in range(3):
            if git('push','origin','HEAD:main',check=False).returncode==0:
                return True
            time.sleep(2+i)
            git('pull','--rebase','origin','main')
        raise RuntimeError('Nie udało się opublikować migawki po 3 próbach')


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
