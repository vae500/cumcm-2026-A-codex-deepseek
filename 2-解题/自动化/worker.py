"""Visible, single-worker Claude Code task runner. Standard library only."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
import hashlib

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.stderr.reconfigure(encoding='utf-8', errors='replace')

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent.parent
CLAUDE = Path(r'D:\ClaudeCode\ClaudeCode\node_modules\@anthropic-ai\claude-code\bin\claude.exe')
FLAG = BASE / '状态' / '审查标志文档.txt'
STOP = BASE / '状态' / '停止请求.txt'


class StopRequested(Exception):
    pass


def mark_paused(state):
    # Idle worker may hold an older snapshot than the external reviewer.
    state_path = BASE / 'state.json'
    if state_path.exists():
        state = read(state_path)
    state.update(status='paused', stopped_at=dt.datetime.now().isoformat())
    save(BASE / 'state.json', state)
    set_flag('已暂停')
    say('本项目执行器已暂停并退出；会话与任务记录已保留。')


def set_flag(value):
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(FLAG, value + '\n')


def can_dispatch():
    return FLAG.exists() and FLAG.read_text(encoding='utf-8-sig').strip() == '执行中'


def save(path, value):
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2))


def atomic_write(path, content):
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temp.write_text(content, encoding='utf-8')
        for attempt in range(30):
            try:
                temp.replace(path)
                return
            except PermissionError:
                if attempt == 29:
                    raise
                time.sleep(0.1)
    finally:
        if temp.exists():
            temp.unlink()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def say(message):
    print(f'[{dt.datetime.now():%H:%M:%S}] {message}', flush=True)


def register_task(task_path, task, state):
    stage = task.get('stage_id')
    if not isinstance(stage, str) or not stage.strip() or not task.get('acceptance'):
        raise ValueError('任务须提供 stage_id 和 acceptance 验收标准')
    records = state.setdefault('tasks', {})
    stages = state.setdefault('stages', {})
    name = task_path.name
    digest = hashlib.sha256(task_path.read_bytes()).hexdigest()
    if name in records:
        record = records[name]
        if record['task_hash'] != digest or record['stage_id'] != stage:
            raise ValueError('任务编号不得复用或修改内容')
        if record['review_status'] != 'pending' or (BASE / 'results' / name).exists():
            raise ValueError('已有结果或已审核任务不得重复执行')
        return record
    for record in records.values():
        if record['review_status'] in ('pending', 'reviewing'):
            raise ValueError('先完成上个任务的审核')
    attempt = 0
    if stage in stages:
        previous = records[stages[stage]]
        if previous['review_status'] != 'changes_requested':
            raise ValueError('同阶段必须先有返工审核结论')
        attempt = previous['attempt'] + 1
    if attempt > 4:
        raise ValueError('已达4次返工上限，须暂停请示用户')
    record = dict(stage_id=stage, attempt=attempt, task_hash=digest,
                  review_status='pending', acceptance=task['acceptance'])
    records[name] = record
    stages[stage] = name
    return record


def review_task(name, decision, evidence):
    state = read(BASE / 'state.json')
    record = state.get('tasks', {}).get(name)
    if not record or state.get('task') != name or state['status'] == 'running':
        raise ValueError('审核任务必须是当前已停止执行的登记任务')
    if record['review_status'] not in ('pending', 'reviewing'):
        raise ValueError('任务已审核，拒绝重复审核')
    hashes = {}
    if decision == 'approved':
        result = read(BASE / 'results' / name)
        if result.get('task') != name or not result.get('execution_ok'):
            raise ValueError('执行失败或结果编号不符，不能批准')
    if decision != 'reviewing':
        if not evidence:
            raise ValueError('须提供验收证据；通过时同时包含论文将引用的结果文件')
        for item in evidence:
            path = Path(item).resolve()
            path.relative_to(ROOT)  # evidence must remain inside this project
            relative = Path(os.path.relpath(path, ROOT / '2-解题'))
            hashes[str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    record.update(review_status=decision, evidence=hashes,
                  reviewed_at=dt.datetime.now().isoformat())
    if decision == 'approved':
        state.setdefault('approved_results', {})[record['stage_id']] = dict(task=name, hashes=hashes)
    elif decision == 'changes_requested':
        state.setdefault('approved_results', {}).pop(record['stage_id'], None)
    state['status'] = 'reviewing' if decision == 'reviewing' else 'idle'
    exhausted = decision == 'changes_requested' and record['attempt'] >= 4
    if exhausted:
        state['status'] = 'waiting_user'
    save(BASE / 'state.json', state)
    set_flag('等待用户' if exhausted else '审查中，之后需要继续任务')
    say('审核状态已保存；定时器由 GPT 单独暂停或恢复。')


TOOL_LABELS = {
    'Read': '读取文件', 'Write': '写入文件', 'Edit': '修改文件',
    'Glob': '查找文件', 'Grep': '搜索内容', 'Bash': '执行命令',
    'TaskOutput': '等待任务输出', 'TaskStop': '停止任务',
    'Task': '执行子任务', 'Agent': '调用代理', 'TodoWrite': '更新待办事项',
    'WebSearch': '网络搜索', 'WebFetch': '读取网页',
}
PARAM_LABELS = {
    'task_id': '任务编号', 'block': '等待完成', 'timeout': '超时（毫秒）',
    'file_path': '文件路径', 'path': '路径', 'command': '命令',
    'description': '说明', 'pattern': '匹配表达式', 'glob': '文件匹配',
    'content': '内容', 'old_string': '原文本', 'new_string': '新文本',
    'replace_all': '替换全部', 'offset': '起始位置', 'limit': '读取数量',
    'run_in_background': '后台运行', 'output_mode': '输出方式',
}


def display_text(value):
    # Exact known narration only; never rewrite arbitrary source code or paths.
    if value == 'Let me read the current progress and the shared bath implementation.':
        return '我先读取当前进度和共用的烘房边界条件实现。'
    return value


def tool_description(name, inputs):
    title = TOOL_LABELS.get(name, name)
    if not isinstance(inputs, dict):
        return title + ' ' + str(inputs)
    parts = []
    for key, value in inputs.items():
        # These tools specify timeout in milliseconds; convert display only.
        if key == 'timeout' and name in ('TaskOutput', 'Bash') and isinstance(value, (int, float)) and not isinstance(value, bool):
            label = '单次等待上限' if name == 'TaskOutput' else '命令超时上限'
            parts.append(f'{label}：{value / 1000:g} 秒')
            continue
        rendered = ('是' if value else '否') if isinstance(value, bool) else (
            value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))
        parts.append(PARAM_LABELS.get(key, key) + '：' + rendered)
    return title + ('；' + '；'.join(parts) if parts else '')


def display(event):
    kind = event.get('type')
    if kind == 'system' and event.get('subtype') == 'init':
        say(f"会话: {event.get('session_id')} | 模型: {event.get('model')} | Claude 权限模式: {event.get('permissionMode') or '未确认'}")
    if kind in ('assistant', 'user'):
        content = event.get('message', {}).get('content', [])
        if isinstance(content, str):
            say(display_text(content))
        else:
            for block in content:
                if block.get('type') == 'text':
                    say(display_text(block.get('text', '')))
                elif block.get('type') == 'tool_use':
                    say('工具：' + tool_description(block.get('name', ''), block.get('input', {})))
                elif block.get('type') == 'tool_result':
                    result_content = block.get('content', '')
                    if isinstance(result_content, list):
                        result_content = '\n'.join(
                            display_text(item.get('text', '')) if isinstance(item, dict) and item.get('type') == 'text'
                            else json.dumps(item, ensure_ascii=False) for item in result_content)
                    say('工具结果：' + str(result_content))
    if kind == 'result':
        status = str(event.get('subtype', ''))
        say('执行结束：' + {'success': '成功', 'error_during_execution': '执行期间出错',
            'error_max_turns': '达到轮次上限', 'error_max_budget_usd': '达到费用上限'}.get(status, status))
        if event.get('result'):
            say(display_text(event['result']))


def run_task(task_path, state, claude=CLAUDE):
    task = read(task_path)
    if not isinstance(task.get('prompt'), str) or not task['prompt'].strip():
        raise ValueError('任务缺少 prompt')
    # No whole-task deadline. Legacy timeout_seconds fields are ignored.
    record = register_task(task_path, task, state)
    session = state.get('session_id') or str(uuid.uuid4())
    args = [str(claude), '-p', '--verbose', '--output-format', 'stream-json',
            '--permission-mode', 'auto', '--permission-prompts', 'none',
            '--resume' if state.get('session_id') else '--session-id', session]
    # Additional command approvals are explicit per task, never a global bypass.
    if task.get('allowed_tools'):
        args += ['--allowedTools', ','.join(task['allowed_tools'])]
    prompt = ('本项目根目录固定为 ' + str(ROOT)
              + '。遵守根目录 AGENTS.md：后续产出放在 2-解题 内按用途分类的子文件夹；'
                '仅项目规则或记忆文档可放根目录。Python 优先用本机已有库，缺库先报告库名用途，'
                '未经用户明确同意不得下载或安装。不得私自启动脱离本执行器的后台任务。'
                '一般报错、命令失败、编码或路径问题应自行诊断修复并用替代方法继续，'
                '不要因一次工具失败就结束任务；最终自行验证全部交付。'
                '缺库未经批准不得安装；实质阻塞须明确说明尝试和证据。'
                '面向用户的进展说明、操作说明、任务总结和命令description一律使用简体中文。'
                'Codex、Claude Code、DeepSeek、Python、API等专有名称以及代码、路径、标识符保留原样。'
                '自行编写的脚本进度和结果说明也使用中文；原始报错保留并附中文解释。'
                'A 题不纳入网上热传的是否考虑潜热争议。当前任务如下：\n' + task['prompt'])
    log_path = BASE / 'logs' / (task_path.stem + '.jsonl')
    state.update(status='running', task=task_path.name, pending_session_id=session)
    save(BASE / 'state.json', state)
    set_flag('执行中')
    say('DeepSeek 执行中: ' + task_path.name)
    final = None
    started = time.monotonic()
    # Reader thread keeps output visible while the main thread handles manual stop.
    import queue
    import threading
    events = queue.Queue()
    with log_path.open('a', encoding='utf-8') as log:
        proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace', bufsize=1)
        def consume():
            for line in proc.stdout:
                events.put(line)
            events.put(None)
        reader = threading.Thread(target=consume, daemon=True)
        reader.start()
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
            while True:
                if STOP.exists():
                    raise StopRequested('用户请求暂停')
                try:
                    line = events.get(timeout=0.2)
                except queue.Empty:
                    continue
                if line is None:
                    break
                log.write(line)
                log.flush()
                try:
                    event = json.loads(line)
                except ValueError:
                    say(line.rstrip())
                    continue
                display(event)
                if event.get('session_id') and state.get('session_id') != event['session_id']:
                    state['session_id'] = event['session_id']
                    save(BASE / 'state.json', state)
                if event.get('type') == 'result':
                    final = event
            while proc.poll() is None:
                if STOP.exists():
                    raise StopRequested('用户请求暂停')
                time.sleep(0.2)
            code = proc.returncode
        finally:
            if proc.poll() is None:
                subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], capture_output=True)
                proc.wait(timeout=10)
            reader.join(timeout=2)
            if not proc.stdin.closed:
                proc.stdin.close()
            if not reader.is_alive():
                proc.stdout.close()
    # A recovered tool denial is diagnostic history, not automatic task failure.
    # GPT still independently verifies whether all requested outputs were delivered.
    ok = code == 0 and final is not None and final.get('subtype') == 'success' and not final.get('is_error')
    save(BASE / 'results' / task_path.name, dict(task=task_path.name,
         execution_ok=ok, exit_code=code, result=final, log=str(log_path),
         review_status='pending', stage_id=record['stage_id'], attempt=record['attempt'],
         elapsed_seconds=round(time.monotonic() - started, 2)))
    state.update(status='waiting_review' if ok else 'blocked')
    save(BASE / 'state.json', state)
    set_flag('需要审查')
    say('等待 GPT 验收；执行成功不等于验收通过。' if ok else '执行受阻，请在 Codex 中检查结果；不会自动重试。')
    return ok


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--stop', action='store_true', help='Request this project worker to stop; GPT pauses its timer separately')
    parser.add_argument('--review-task')
    parser.add_argument('--decision', choices=['reviewing', 'approved', 'changes_requested'])
    parser.add_argument('--evidence', nargs='*', default=[])
    opts = parser.parse_args()
    os.chdir(ROOT)
    if opts.review_task:
        if not opts.decision:
            parser.error('--review-task requires --decision')
        review_task(opts.review_task, opts.decision, opts.evidence)
        return
    if opts.stop:
        STOP.parent.mkdir(parents=True, exist_ok=True)
        STOP.write_text('用户请求暂停\n', encoding='utf-8')
        state_path = BASE / 'state.json'
        if state_path.exists():
            state = read(state_path)
            mark_paused(state)
        else:
            set_flag('已暂停')
        set_flag('已暂停')
        say('已发送停止请求并记录本项目为暂停；需核实执行器进程已退出。')
        return
    if not CLAUDE.is_file():
        raise FileNotFoundError(CLAUDE)
    if opts.check:
        say('固定工作区: ' + str(ROOT))
        subprocess.run([str(CLAUDE), '--version'], cwd=ROOT, check=True)
        say('离线检查通过，未调用模型 API。')
        return
    from interactive import launch
    launch()
    return
    for folder in ('queue', 'logs', 'results'):
        (BASE / folder).mkdir(exist_ok=True)
    # Windows releases this lock automatically even if the terminal crashes.
    import msvcrt
    with (BASE / 'worker.lock').open('a+b') as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit('该项目已经有一个执行器正在运行。')
        say('固定工作区: ' + str(ROOT))
        say('执行器就绪，等待 Codex 派发任务。Ctrl+C 停止。')
        say('审查标志: ' + str(FLAG))
        if not FLAG.exists():
            set_flag('待命')
        state_path = BASE / 'state.json'
        state = read(state_path) if state_path.exists() else {'status': 'idle'}
        if state.get('status') == 'running':
            state['status'] = 'interrupted'
            save(state_path, state)
            set_flag('需要审查')
            raise SystemExit('上次任务中断，需先由 Codex 核对现场，再恢复。')
        while True:
            if STOP.exists():
                mark_paused(state)
                return
            if (BASE / 'PAUSE').exists():
                time.sleep(1)
                continue
            if not can_dispatch():
                time.sleep(1)
                continue
            state = read(state_path) if state_path.exists() else state
            if state.get('status') in ('blocked', 'interrupted', 'paused', 'reviewing', 'waiting_user'):
                time.sleep(1)
                continue
            pending = [p for p in sorted((BASE / 'queue').glob('*.json'))
                       if not (BASE / 'results' / p.name).exists()]
            if pending:
                try:
                    run_task(pending[0], state)
                except (Exception, KeyboardInterrupt) as exc:
                    if isinstance(exc, (StopRequested, KeyboardInterrupt)):
                        mark_paused(state)
                        return
                    state.update(status='interrupted' if isinstance(exc, KeyboardInterrupt) else 'blocked', error=str(exc))
                    save(state_path, state)
                    set_flag('需要审查')
                    say('执行停止: ' + str(exc))
                    if isinstance(exc, KeyboardInterrupt):
                        return
            time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\n执行器已停止。', flush=True)
