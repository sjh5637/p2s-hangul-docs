import sys,json,re,os,tomllib
from pathlib import Path
store,r=map(lambda s:Path(s).resolve(),sys.argv[1:3])
sys.path.insert(0,str(store))
from launch import atomic,select,write,read,verify,guard
base=Path(os.path.relpath(store,r)).as_posix()
cmd=base+'/.venv/Scripts/python.exe'
args=['-B','-I','-X','utf8',base+'/launch.py']
migrate='--migrate' in sys.argv
if not migrate and any(r.iterdir()):raise ValueError('expected empty folder')
files={}
for file,key in [('.mcp.json','mcpServers'),('opencode.json','mcp')]:
    p=r/file
    x=read(p) if p.exists() else {}
    item=x.setdefault(key,{}).setdefault('p2s-hangul',{})
    if key=='mcp':item.update(type='local',enabled=True,command=[cmd,*args])
    else:item.update(command=cmd,args=args)
    files[p]=(json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
p=r/'.codex/config.toml'
s=p.read_text(encoding='utf8') if p.exists() else '[mcp_servers.p2s-hangul]\ncommand = ""\nargs = []\ntool_timeout_sec = 600\n'
head,body=s.split('[mcp_servers.p2s-hangul]')
for k,val in [('command',cmd),('args',args)]:
    body=re.sub('(?m)^'+k+' = .*',lambda m:k+' = '+json.dumps(val),body,count=1)
files[p]=(head+'[mcp_servers.p2s-hangul]'+body).encode()
assert tomllib.loads(files[p].decode())['mcp_servers']['p2s-hangul']['args']==args
state=r/'.runtime/hangul-install'
if state.exists():raise FileExistsError(state)
(r/'작업').mkdir(exist_ok=True)
(r/'.runtime/docs').mkdir(parents=True,exist_ok=True)
atomic(state/'enabled',b'local')
selected=select(r)
assert selected.name==read(store/'channel.json')['version']
for p,b in files.items():atomic(p,b)
print('installed',r,selected.name)

