"""Project-local updates from a trusted local release store. Windows, Python 3.11."""
import hashlib,json,os,sys,uuid,msvcrt,time,re
from pathlib import Path
from contextlib import contextmanager

HOME=Path(__file__).resolve().parent
def atomic(p,data):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name('.'+p.name+'.'+uuid.uuid4().hex)
    try:
        t.write_bytes(data)
        os.replace(t,p)
    finally:t.unlink(missing_ok=True)
def write(p,x):
    atomic(p,json.dumps(x,ensure_ascii=False,sort_keys=True).encode())
def read(p):
    return json.loads(p.read_bytes())
def digest(b):
    return hashlib.sha256(b).hexdigest()
def guard(p):
    try:s=p.lstat()
    except FileNotFoundError:return
    if s.st_file_attributes & 1024 or p.is_file() and s.st_nlink>1:
        raise ValueError('linked or shared path')
def checked(root,name):
    p=root
    for part in name.split('/'):
        if part in ('','.','..') or '\\' in part or ':' in part:raise ValueError('path')
        p/=part
        guard(p)
    return p
def verify(rec):
    v=rec['version']
    if not re.fullmatch(r'\d+\.\d+\.\d+',v):raise ValueError('version')
    folder=checked(HOME,'versions/'+v)
    raw=checked(folder,'manifest.json').read_bytes()
    if digest(raw)!=rec['sha256']:raise ValueError('manifest')
    inventory=json.loads(raw)
    actual={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()}
    if actual!=set(inventory)|{'manifest.json'}:raise ValueError('unexpected file')
    for name,h in inventory.items():
        if digest(checked(folder,name).read_bytes())!=h:raise ValueError(name)
    return folder,inventory
@contextmanager
def exclusive(p):
    with p.open('a+b') as f:
        for _ in range(150):
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError:time.sleep(.1)
        else:raise TimeoutError('update lock')
        try:yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
RENAMES={"p2s-select-job":"p2s-hangul-select-job","p2s-hwpx-verify":"p2s-hangul-verify","p2s-hwpx-diagram":"p2s-hangul-diagram","p2s-hwpx-collaboration-map":"p2s-hangul-collaboration-map","p2s-updating-yearly-hwp-docs":"p2s-hangul-update-yearly"}
@contextmanager
def migrate_names(root,state,prev,inventory,old):
    import subprocess
    moves=[]
    links=[]
    def archive(p):
        backup=checked(state,'archive/'+uuid.uuid4().hex+'/'+p.name)
        backup.parent.mkdir(parents=True,exist_ok=True)
        p.rename(backup)
        moves.append((p,backup))
    try:
        for a,b in RENAMES.items():
            prefix='skills/'+a+'/'
            if 'skills/'+b+'/SKILL.md' not in inventory:continue
            target=checked(root,'.claude/skills/'+b)
            agents=checked(root,'.agents/skills')
            if prefix+'SKILL.md' in prev:
                source=checked(root,'.claude/skills/'+a)
                for n in prev:
                    if not n.startswith(prefix):continue
                    f=checked(root,'.claude/'+n)
                    if f.read_bytes().replace(b'\r\n',b'\n')!=(HOME/'versions'/old['version']/n).read_bytes().replace(b'\r\n',b'\n'):
                        raise ValueError('수정된 스킬 보존 '+n)
                for f in source.rglob('*'):
                    guard(f)
                    if f.is_file() and f.suffix!='.pyc' and prefix+f.relative_to(source).as_posix() not in prev:raise ValueError('추가 파일 '+str(f))
                link=agents/a
                if os.path.lexists(link):
                    if not link.lstat().st_file_attributes & 1024 or link.resolve()!=source:raise ValueError('다른 연결 '+a)
                    archive(link)
                archive(source)
            for name in (b,'p2s-hangul-report'):
                link=agents/name
                dest=checked(root,'.claude/skills/'+name)
                if os.path.lexists(link):
                    if link.resolve()!=dest:raise ValueError('다른 연결 '+name)
                    continue
                agents.mkdir(parents=True,exist_ok=True)
                subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                    "$ErrorActionPreference='Stop';New-Item -ItemType Junction -Path $env:P2S_LINK -Target $env:P2S_DEST | Out-Null"],
                    env=dict(os.environ,P2S_LINK=str(link),P2S_DEST=str(dest)),check=True,creationflags=subprocess.CREATE_NO_WINDOW)
                links.append(link)
        yield
    except Exception:
        for link in reversed(links):link.rmdir()
        for p,backup in reversed(moves):backup.rename(p)
        raise

def select(root):
    state=checked(root,'.runtime/hangul-install')
    if not (state/'enabled').is_file():raise ValueError('project not installed')
    with exclusive(checked(state,'lock')):
        active=checked(state,'active.json')
        old=read(active) if active.exists() else None
        try:
            rec=read(HOME/'channel.json')
            if old and tuple(map(int,rec['version'].split('.')))<=tuple(map(int,old['version'].split('.'))):
                if rec!=old:raise ValueError('downgrade or same version replacement')
                return verify(old)[0]
            folder,inventory=verify(rec)
            prev=verify(old)[1] if old else {}
            changes=[]
            for name,h in inventory.items():
                if not name.startswith('skills/p2s-') or prev.get(name)==h:continue
                dest=checked(root,'.claude/'+name)
                before=dest.read_bytes() if dest.exists() else None
                def equivalent(path):
                    return before is not None and before.replace(b'\r\n',b'\n')==path.read_bytes().replace(b'\r\n',b'\n')
                if equivalent(folder/name):continue
                if before is not None and not (name in prev and equivalent(HOME/'versions'/old['version']/name)):raise ValueError('local changes '+name)
                if before is None and name in prev:raise ValueError('local deletion '+name)
                changes.append((dest,before,(folder/name).read_bytes()))
            done=[]
            try:
                for dest,before,data in changes:
                    if (dest.read_bytes() if dest.exists() else None)!=before:raise ValueError('concurrent change')
                    atomic(dest,data)
                    done.append((dest,before))
                with migrate_names(root,state,prev,inventory,old):
                    write(active,rec)
            except Exception:
                for p,b in reversed(done):
                    if b is None:p.unlink(missing_ok=True)
                    else:atomic(p,b)
                raise
            return folder
        except Exception as exc:
            if not old:raise
            print('Hangul update skipped:',str(exc),file=sys.stderr)
            return verify(old)[0]

def serve():
    root=Path.cwd().resolve()
    folder=select(root)
    sys.path.insert(0,str(folder))
    os.environ.update(PYTHONDONTWRITEBYTECODE='1',P2S_KIT_ROOT=str(root),P2S_RUNTIME_DIR=str(root/'.runtime'),
        P2S_JOBS_DIR=str(root/'작업'),P2S_DOCS_DIR=str(root/'.runtime/docs'),P2S_MCP_REQUIRE_KIT_CWD='1')
    from p2s_mcp.__main__ import main
    main()
def check_release():
    import threading, time, json, urllib.request, re, os, sys
    from pathlib import Path
    home=Path(__file__).resolve().parent
    if not (home/'.release').exists() or os.environ.get('P2S_NO_UPDATE_CHECK')=='1':return
    cache=home/'.latest.json'
    def notice(tag):
        if tuple(map(int,tag[1:].split('.')))>tuple(map(int,'0.2.1'.split('.'))):
            print('p2s-hangul-docs 새 버전 '+tag+' 사용 가능. 설치 명령을 다시 실행하세요.',file=sys.stderr)
    def check():
        try:
            if cache.is_file() and time.time()-cache.stat().st_mtime < 86400:
                notice(json.loads(cache.read_bytes())['tag'])
                return
            with urllib.request.urlopen('https://api.github.com/repos/sjh5637/p2s-hangul-docs/releases/latest',timeout=4) as f:
                tag=json.loads(f.read(1000000))['tag_name']
            if re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+',tag):
                tmp=home/('.latest-'+str(os.getpid()))
                tmp.write_text(json.dumps(dict(tag=tag)),encoding='utf8')
                os.replace(tmp,cache)
                notice(tag)
        except Exception:pass
    threading.Thread(target=check,daemon=True).start()
if __name__=='__main__':
    check_release()
    serve()

