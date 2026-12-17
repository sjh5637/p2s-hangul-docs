import sys,json,asyncio
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
r=Path(sys.argv[1]).resolve()
v=sys.argv[2]
async def test():
    a=json.loads((r/'.mcp.json').read_bytes())['mcpServers']['p2s-hangul']
    p=StdioServerParameters(command=str((r/a['command']).resolve()),args=a['args'],cwd=str(r))
    async with stdio_client(p) as (i,o),ClientSession(i,o) as c:
        await c.initialize()
        t=await c.call_tool('guide',{})
        assert not t.isError,t
        data=t.structuredContent or json.loads(t.content[0].text)
        actual=json.loads((r/'.runtime/hangul-install/active.json').read_bytes())['version']
        print('active',actual,'guide',data.get('version'),'tools',len((await c.list_tools()).tools))
        assert actual==v and data.get('version')==(None if v=='0.1.1' else v)
        if '--review' in sys.argv:
            t=await c.call_tool('review_improvements',{})
            assert not t.isError
            x=t.structuredContent or json.loads(t.content[0].text)
            print('review',x.get('due'),x.get('summary'))
        if '--new' in sys.argv:
            t=await c.call_tool('job_new',{'name':'시험'})
            assert not t.isError and (r/'작업/01_시험/원본').is_dir(),t
asyncio.run(asyncio.wait_for(test(),40))

