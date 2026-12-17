"""P2S Windows 설치. Python 3.11+, uv, Git for Windows."""
import argparse, hashlib, io, json, os, re, shutil, subprocess as sp, sys
import tempfile, tomllib, urllib.request, uuid, zipfile
from pathlib import Path

H='p2s-hangul'
C='p2s-agent-coordinator'
repos={H:'p2s-hangul-docs', C:'P2S-Agent-Coordinator'}
pin='cb5f25b6557b47b0339398d3b5d45a57bdcb4b28'
def require(ok,message):
    if not ok: raise RuntimeError(message)
def sha(data): return hashlib.sha256(data).hexdigest()
def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'P2S-Windows'})
    with urllib.request.urlopen(req,timeout=45) as res:
        b=res.read(25000001)
        require(len(b)<=25000000,'파일 크기 초과')
        return b
def latest(key):
    repo='sjh5637/'+repos[key]
    data=json.loads(fetch('https://api.github.com/repos/'+repo+'/releases/latest'))
    tag=data['tag_name']
    require(not data['draft'] and not data['prerelease'] and re.fullmatch(r'v\d+\.\d+\.\d+',tag),tag)
    name=key+'.zip'
    asset=next(x for x in data['assets'] if x['name']==name)
    url='https://github.com/'+repo+'/releases/download/'+tag+'/'+name
    require(asset['browser_download_url']==url and re.fullmatch('sha256:[0-9a-f]{64}',asset['digest']),'배포 정보 오류')
    return tag[1:],asset['digest'][7:],url
def extract(data,expected,target):
    require(sha(data)==expected,'SHA256 불일치')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        require(sum(i.file_size for i in z.infolist())<80000000,'압축 크기 초과')
        for f in z.namelist():
            require(not any(c in f for c in ':\\') and all(a not in ('','.','..') for a in f.split('/')),'경로 오류')
            require((target/f).resolve().is_relative_to(target.resolve()),f)
        z.extractall(target)
def plain(p):
    if os.path.lexists(p):
        require(not p.lstat().st_file_attributes & 1024 and not (p.is_file() and p.stat().st_nlink>1),'링크 확인 필요 '+str(p))
def write(p,b):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name(uuid.uuid4().hex)
    t.write_bytes(b)
    os.replace(t,p)
def run(*cmd,**kw):
    sp.run([str(x) for x in cmd],check=True,env=env,**kw)
def link(src,dest):
    if os.path.lexists(dest):
        require(dest.resolve()==src.resolve(),'기존 경로 보존 '+str(dest))
        return
    dest.parent.mkdir(parents=True,exist_ok=True)
    sp.run(['powershell.exe','-NoProfile','-Command',"$ErrorActionPreference='Stop';New-Item -ItemType Junction -Path $env:LINK_TO -Target $env:LINK_FROM | Out-Null"],env=dict(env,LINK_TO=str(dest),LINK_FROM=str(src)),check=True)
def external(root):
    skill=root/'.claude/skills/hwpx'
    plain(skill)
    if not skill.exists():
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            run('git','clone','--quiet','--no-checkout','https://github.com/Canine89/hwpxskill.git',tmp)
            run('git','-C',tmp,'checkout','--quiet','--detach',pin)
            shutil.copytree(tmp,skill,ignore=shutil.ignore_patterns('.git'))
    require((skill/'SKILL.md').is_file(),'hwpx 설치 확인 필요')
    link(skill,root/'.agents/skills/hwpx')
def prepare(key,rec):
    v,h,url=rec
    path=base/(key+'-'+v)
    plain(path)
    existed=path.exists()
    if not existed:
        with tempfile.TemporaryDirectory(dir=base) as tmp:
            stage=Path(tmp)/'package'
            extract(fetch(url),h,stage)
            write(stage/'.release',h.encode())
            stage.rename(path)
    require((path/'.release').read_text()==h,'같은 버전으로 변경된 파일')
    data=fetch(url) if existed else None
    if data is not None:
        require(sha(data)==h,'SHA256 불일치')
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                require((path/name).resolve().is_relative_to(path.resolve()) and (path/name).read_bytes()==z.read(name),'설치 파일 변경 '+name)
    python=path/'.venv/Scripts/python.exe'
    if key==H:
        if not python.exists():run('uv','--no-config','venv','--python','3.11',path/'.venv')
        run('uv','--no-config','pip','install','--python',python,'--only-binary',':all:','--require-hashes','-r',path/'locked.txt')
        run('uv','--no-config','pip','check','--python',python)
    else:
        run('powershell.exe','-NoProfile','-File',path/'setup.ps1','prepare')
    return path
def config(plan,root):
    changes={}
    for file,section in [('.mcp.json','mcpServers'),('opencode.json','mcp'),('.codex/config.toml','mcp_servers')]:
        p=root/file
        plain(p)
        tom=file.endswith('.toml')
        before=p.read_bytes() if p.exists() else None
        text=before.decode('utf-8-sig') if before else ''
        doc=(tomllib.loads(text) if tom else json.loads(text,object_pairs_hook=unique)) if text else {}
        servers=doc.setdefault(section,{})
        for key,path in plan.items():
            server='launch.py' if key==H else 'server/p2s_job.py'
            old='p2sjob' if key==C and 'p2sjob' in servers else key
            require(old==key or key not in servers,'중복된 서버 이름')
            item=servers.pop(old,None)
            if item is not None:
                cmd=item.get('command')
                line=cmd if isinstance(cmd,list) else [cmd,*item.get('args',[])]
                require(any(isinstance(x,str) and x.replace(chr(92),'/').endswith('/'+server) for x in line),'기존 사용자 설정 보존 '+key)
            rel=Path(os.path.relpath(path,root)).as_posix()
            cmd=rel+'/.venv/Scripts/python.exe'
            args=['-B','-I','-X','utf8',rel+'/'+server] if key==H else ['-B','-X','utf8',rel+'/'+server,'--project','.']
            new=dict(item or {})
            if section=='mcp':new.update(type='local',command=[cmd,*args]);new.setdefault('enabled',True)
            else:new.update(command=cmd,args=args)
            if tom:
                if key==H and item is None:new['tool_timeout_sec']=600
                hdr='[mcp_servers.'+key+']'
                if item is None:
                    text+='\n'+hdr+'\n'+''.join(k+' = '+json.dumps(v,ensure_ascii=False)+'\n' for k,v in new.items())
                else:
                    def replace(m):
                        return hdr+re.sub(r'(?m)^(command|args)\s*=.*$',lambda z:z[1]+' = '+json.dumps(new[z[1]],ensure_ascii=False),m[1])
                    text=re.sub(r'(?ms)^\[mcp_servers\.'+re.escape(old)+r'\](.*?)(?=^\[|\Z)',replace,text)
            servers[key]=new
        if tom:require(tomllib.loads(text)==doc,'기존 TOML을 유지할 수 없습니다')
        else:text=json.dumps(doc,ensure_ascii=False,indent=2)+'\n'
        changes[p]=(before,text.encode())
    return changes
def unique(pairs):
    require(len(pairs)==len(dict(pairs)),'중복 JSON 키')
    return dict(pairs)
def setup(plan):
    for key,path in plan.items():
        if key==C:
            action='update' if (root/'.git/p2s-job-handoff/installed.json').exists() else 'install'
            run('powershell.exe','-NoProfile','-File',path/'core/install.ps1',action,'-Project',root)
            run('powershell.exe','-NoProfile','-File',path/'core/install.ps1','check','-Project',root)
        else:
            state=root/'.runtime/hangul-install'
            plain(state)
            active=state/'active.json'
            if active.exists():
                prev=json.loads(active.read_bytes())['version']
                require(re.fullmatch(r'\d+\.\d+\.\d+',prev),'설치 정보 확인 필요')
                dest=path/'versions'/prev
                if not dest.exists():
                    previous=base/(H+'-'+prev)/'versions'/prev
                    require(previous.is_dir(),'기존 로컬 전용 설치입니다. 기존 버전 보존 후 별도 이전이 필요합니다.')
                    shutil.copytree(previous,dest)
            (root/'작업').mkdir(exist_ok=True)
            (root/'.runtime/docs').mkdir(parents=True,exist_ok=True)
            for file in ['AGENTS.md','CLAUDE.md']:
                if not (root/file).exists():write(root/file,(path/'templates'/file).read_bytes())
            external(root)
            if not os.path.lexists(root/'.venv'):link(path/'.venv',root/'.venv')
            write(state/'enabled',b'local')
            run(path/'.venv/Scripts/python.exe','-B','-I','-c',
                "import sys,pathlib;sys.path.insert(0,sys.argv[1]);import launch;assert launch.select(pathlib.Path.cwd()).name==launch.read(launch.HOME/'channel.json')['version']",path,cwd=root)
def main():
    global root,base,env
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',type=Path,required=True)
    parser.add_argument('--product',choices=['both','hangul','coordinator'],required=True)
    parser.add_argument('--check',action='store_true')
    a=parser.parse_args()
    root=a.project.resolve(strict=True)
    require(root.is_dir() and root!=root.parent,'프로젝트 폴더를 지정하세요')
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('P2S_','GIT_','PYTHON'))}
    base=root.parent/'P2S-Tools'/sha(str(root).casefold().encode())[:12]
    for p in [base.parent,base,*[root/n for n in ['.git','.codex','.claude','.agents','.opencode','.runtime','.claude/skills','.agents/skills','.opencode/skills','작업']]]:plain(p)
    keys={'both':[H,C],'hangul':[H],'coordinator':[C]}[a.product]
    records={k:latest(k) for k in keys}
    for k,(v,h,_) in records.items():print(k,'GitHub',v,'SHA256',h,flush=True)
    if a.check:return
    require(shutil.which('git') and shutil.which('uv'),'Git for Windows와 uv가 필요합니다.')
    base.mkdir(parents=True,exist_ok=True)
    changes=config({k:base/(k+'-'+records[k][0]) for k in keys},root)
    plan={k:prepare(k,records[k]) for k in keys}
    if C in plan and not (root/'.git').exists():
        require(sp.run(['git','-C',root,'rev-parse','--is-inside-work-tree'],env=env,capture_output=True).returncode!=0,'상위 Git 저장소 내부입니다.')
        run('git','init','-q',root)
    if H in plan:
        ignore=root/'.gitignore'
        plain(ignore)
        prior=ignore.read_bytes() if ignore.exists() else b''
        missing=[s for s in ('/.runtime/','/.venv/','/.agents/','/작업/') if s not in prior.decode('utf8').splitlines()]
        if missing:write(ignore,prior+('\n'+'\n'.join(missing)+'\n').encode())
    backup=base/('backup-'+uuid.uuid4().hex)
    for p,(before,after) in changes.items():
        if before is not None:write(backup/p.relative_to(root),before)
    setup(plan)
    done=[]
    try:
        for p,(before,after) in changes.items():
            require((p.read_bytes() if p.exists() else None)==before,'설정 변경 감지')
            if before!=after:write(p,after);done.append(p)
        python=next(iter(plan.values()))/'.venv/Scripts/python.exe'
        run(python,'-B','-I','-X','utf8',next(iter(plan.values()))/'verify.py',*keys,cwd=root)
    except Exception:
        for p in reversed(done):
            before,after=changes[p]
            if p.read_bytes()==after:
                if before is None:p.unlink()
                else:write(p,before)
        raise
    print('설치 확인 완료',root,'실행 폴더',base)
if __name__=='__main__':main()
