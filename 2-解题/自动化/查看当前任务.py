"""只读显示当前执行器日志，不启动Claude或派发任务。"""
import json
import time
import os
from pathlib import Path
from worker import display, ROOT, BASE
os.chdir(ROOT)
print("当前项目：" + str(ROOT), flush=True)
print("实时显示现有 Claude/DeepSeek 任务输出；关闭此窗口不会停止任务。", flush=True)
state = json.loads((BASE / "state.json").read_text(encoding="utf-8"))
print("任务：" + str(state.get("task")) + "；会话：" + str(state.get("session_id")), flush=True)
log = BASE / "logs" / (Path(state["task"]).stem + ".jsonl")
with log.open(encoding="utf-8") as stream:
    lines = stream.readlines()
    for line in lines[-12:]:
        try: display(json.loads(line))
        except ValueError: print(line.rstrip(), flush=True)
    while True:
        pos = stream.tell()
        line = stream.readline()
        if line and line.endswith("\n"):
            try: display(json.loads(line))
            except ValueError: print(line.rstrip(), flush=True)
        else:
            stream.seek(pos)
            time.sleep(0.5)
