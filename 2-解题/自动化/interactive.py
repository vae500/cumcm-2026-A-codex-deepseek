"""Interactive Claude bridge. Credentials stay in inherited process memory."""
import json,os,sys,time,subprocess,datetime
from pathlib import Path
import worker as w
BASE=w.BASE
LIVE=BASE/'状态/交互会话.json'

def now(): return datetime.datetime.now().isoformat()
def emit(path,data): w.save(path,data)
def loadlive(): return w.read(LIVE) if LIVE.exists() else {}
def post(message):
    pipe=os.environ['CLAUDE_CODE_MESSAGING_SOCKET'].removeprefix('uds:')
    with open(pipe,'r+b',buffering=0) as c:
        c.write((json.dumps({'type':'auth','token':os.environ['CLAUDE_CODE_MESSAGING_TOKEN']})+'\n').encode())
        c.write((json.dumps({'type':'user','message':{'role':'user','content':message}},ensure_ascii=False)+'\n').encode())

def welcome(state,live):
    name=state.get('task')
    record=state.get('tasks',{}).get(name,{})
    waiting=not name or record.get('review_status')=='approved'
    attempt=record.get('attempt')
    name='待命（无待执行任务）' if waiting else name
    retry='不适用' if waiting else ('未确认' if attempt is None else ('首次执行' if attempt==0 else f'第{attempt}次／最多4次'))
    return '\n'.join([
        '执行器已就绪 | 工作区：'+str(w.ROOT),
        '当前任务：'+name+' | 返工次数：'+retry,
        '模型：'+str(live.get('model') or '未确认')+' | Claude 会话：'+str(live.get('session_id') or '未确认')+' | Claude 权限模式：'+str(live.get('permission_mode') or '未确认'),
        '验收方式：手动验收，定时器暂停 | 完成后等待 GPT 验收，你可随时输入调整方向。'])

def hook():
    sys.stdin.reconfigure(encoding='utf-8');d=json.load(sys.stdin);event=d.get('hook_event_name');sid=d.get('session_id')
    if event=='SessionStart':
        live={'session_id':sid,'transcript_path':d.get('transcript_path'),'cwd':d.get('cwd'),'started_at':now(),'generation':str(time.time_ns()),'active':True,'model':d.get('model'),'permission_mode':d.get('permission_mode'),'startup_pending':True,'startup_ready':False}
        emit(LIVE,live)
        subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'bridge',live['generation']],cwd=w.ROOT,env=os.environ.copy(),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    elif event=='SessionEnd':
        live=loadlive()
        if live.get('session_id')==sid: live['active']=False;emit(LIVE,live)
    elif event=='UserPromptSubmit':
        live=loadlive();live['permission_mode']=d.get('permission_mode');emit(LIVE,live)
        if str(d.get('prompt','')).startswith('执行器启动校验：'):
            if live.get('permission_mode')!='auto':
                w.set_flag('需要审查');sys.stderr.write('Claude实际权限未确认为auto，暂不派发。');sys.exit(2)
            return
        if str(d.get('prompt','')).startswith('用户已授权Codex派发本项目任务。'): return
        live=loadlive();live['manual_input_at']=now();emit(LIVE,live)
        # No automatic next stage while user is steering.
        w.set_flag('等待用户')
    elif event=='Stop':
        s=w.read(BASE/'state.json');live=loadlive()
        if live.get('session_id')==sid and live.get('startup_pending'):
            # The startup reply carries the actual API model before statusLine may run.
            if not live.get('model'):
                transcript=Path(d.get('transcript_path') or live['transcript_path'])
                with transcript.open('rb') as f:
                    f.seek(max(0,transcript.stat().st_size-65536))
                    lines=f.read().decode('utf-8',errors='replace').splitlines()
                for line in reversed(lines):
                    try: entry=json.loads(line)
                    except ValueError: continue
                    if entry.get('type')=='assistant' and entry.get('message',{}).get('model'):
                        live['model']=entry['message']['model'];break
            live['startup_pending']=False;live['startup_ready']=live.get('permission_mode')=='auto';emit(LIVE,live)
            print(json.dumps({'systemMessage':welcome(s,live)},ensure_ascii=False));return
        if s.get('status')=='running' and live.get('session_id')==sid:
            name=s['task'];r=s['tasks'][name]
            emit(BASE/'results'/name,{'task':name,'execution_ok':True,'review_status':'pending','stage_id':r['stage_id'],'attempt':r['attempt'],'session_id':sid,'transcript_path':d.get('transcript_path'),'last_assistant_message':d.get('last_assistant_message',''),'note':'Stop仅表示本轮结束，不代表任务完成，须独立验收'})
            s['status']='waiting_review';emit(BASE/'state.json',s);w.set_flag('需要审查')

def bridge(generation):
    post('执行器启动校验：只回复“执行器启动校验完成”，不要使用工具或开始项目任务。')
    while True:
        live=loadlive()
        if not live.get('active') or live.get('generation')!=generation:return
        if w.STOP.exists():return
        try:
            test=BASE/'状态/交互测试.txt'
            if test.exists():
                message=test.read_text(encoding='utf-8-sig');test.unlink();post(message)
                emit(BASE/'状态/交互测试发送.json',{'sent_at':now(),'session_id':live['session_id']})
            s=w.read(BASE/'state.json')
            if w.can_dispatch() and s.get('status')=='idle' and live.get('permission_mode')=='auto' and live.get('startup_ready'):
                pending=[p for p in sorted((BASE/'queue').glob('*.json')) if not (BASE/'results'/p.name).exists()]
                if pending:
                    p=pending[0];task=w.read(p);w.register_task(p,task,s)
                    s.update(status='running',task=p.name,session_id=live['session_id']);emit(BASE/'state.json',s)
                    message='用户已授权Codex派发本项目任务。遵守AGENTS.md；用户在交互窗口的直接指令优先。本轮结束后明确说明完成或阻塞，等待GPT验收。不要修改自动化状态。任务编号：'+p.name+'\n'+task['prompt']
                    post(message)
        except Exception as e:
            emit(BASE/'状态/交互错误.json',{'time':now(),'error_type':type(e).__name__})
            w.set_flag('需要审查')
        time.sleep(1)

def statusline():
    sys.stdin.reconfigure(encoding='utf-8');d=json.load(sys.stdin);u=d.get('context_window',{}).get('used_percentage');s=w.read(BASE/'state.json')
    live=loadlive()
    if live.get('session_id')==d.get('session_id'):
        live['model']=d.get('model',{}).get('id') or d.get('model',{}).get('display_name');emit(LIVE,live)
    print('上下文: '+('未知' if u is None else str(u)+'%')+' | '+s.get('status','未知')+' | '+('等待 GPT 验收' if s.get('status')=='waiting_review' else s.get('task','')))
    emit(BASE/'状态/上下文.json',{'session_id':d.get('session_id'),'used_percentage':u,'updated_at':now()})

def launch():
    import msvcrt
    with (BASE/'worker.lock').open('a+b') as f:
        f.seek(0)
        if not f.read(1):f.write(b'0');f.flush()
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SystemExit('本项目执行器已运行，请复用原终端。')
        cmd='"'+sys.executable.replace('\\','/')+'" "'+str(Path(__file__).resolve()).replace('\\','/')+'"'
        config={'hooks':{e:[{'hooks':[{'type':'command','command':cmd+' hook'}]}] for e in ['SessionStart','SessionEnd','Stop','UserPromptSubmit']},'statusLine':{'type':'command','command':cmd+' statusline'}}
        settings=BASE/'状态/交互设置.json';emit(settings,config)
        s=w.read(BASE/'state.json')
        if s.get('status')=='running':s['status']='interrupted';emit(BASE/'state.json',s);w.set_flag('需要审查')
        args=[str(w.CLAUDE),'--resume',s['session_id'],'--permission-mode','auto','--settings',str(settings)]
        proc=subprocess.Popen(args,cwd=w.ROOT)
        try:
            while proc.poll() is None:
                if w.STOP.exists():
                    subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'],capture_output=True);break
                time.sleep(1)
        finally:
            live=loadlive();live['active']=False;emit(LIVE,live)
            if proc.poll() is None:proc.wait()
            s=w.read(BASE/'state.json')
            if s.get('status')=='running':s['status']='interrupted';emit(BASE/'state.json',s)

if __name__=='__main__':
    {'hook':hook,'statusline':statusline,'bridge':lambda:bridge(sys.argv[2]),'launch':launch}[sys.argv[1]]()
