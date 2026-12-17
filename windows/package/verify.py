import asyncio,json,sys,tomllib
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def test():
    for name in sys.argv[1:]:
        lines=[]
        for f,k in [('.mcp.json','mcpServers'),('opencode.json','mcp'),('.codex/config.toml','mcp_servers')]:
            text=Path(f).read_text(encoding='utf8')
            item=(tomllib.loads(text) if f.endswith('toml') else json.loads(text))[k][name]
            cmd=item['command']
            lines.append(cmd if isinstance(cmd,list) else [cmd,*item['args']])
        assert lines[0]==lines[1]==lines[2]
        p=StdioServerParameters(command=str(Path(lines[0][0]).resolve()),args=lines[0][1:],cwd=str(Path.cwd()))
        async with stdio_client(p) as (r,w),ClientSession(r,w) as c:
            init=await c.initialize()
            tools={t.name for t in (await c.list_tools()).tools}
            if name=='p2s-hangul':
                g=await c.call_tool('guide',{})
                assert not g.isError and 'hangul_verify' in tools
                data=g.structuredContent or json.loads(g.content[0].text)
                assert len([t for t in data['topics'] if t['name'].startswith('p2s-hangul-')])==6
                print('guide',data['version'],len(data['topics']))
            else:
                assert init.serverInfo.name==name and tools=={'resume_job','coordinate_files','save_handoff'}
            print(name,len(tools),'tools')
asyncio.run(asyncio.wait_for(test(),90))
