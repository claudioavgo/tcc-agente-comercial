import json
import shutil
from pathlib import Path

from tcc_agente.agent.llm import LLMResult

FIXTURE = Path(__file__).parent / "fixtures_engine" / "projeto"


def copy_project(tmp_path):
    dest = tmp_path / "projeto"
    shutil.copytree(FIXTURE, dest)
    return dest


def tool_call(name, args, call_id=None):
    raw = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": raw}}


def msg(content=None, calls=None):
    m = {"role": "assistant", "content": content}
    if calls:
        m["tool_calls"] = calls
    return m


def result(message, tokens_in=100, tokens_out=20, cost=0.001):
    return LLMResult(message, "fake", 5, tokens_in, tokens_out, cost, "stop", "gen", "t0", "t1")


class FakeClient:
    def __init__(self, agent_script, customer_script):
        self.agent_script = list(agent_script)
        self.customer_script = list(customer_script)
        self.requests = []

    def complete(self, model, messages, tools=None, temperature=None, max_tokens=None, tool_choice=None):
        self.requests.append(
            {"model": model, "messages": json.loads(json.dumps(messages)), "tools": tools, "tool_choice": tool_choice}
        )
        if tools:
            item = self.agent_script.pop(0)
        else:
            item = self.customer_script.pop(0)
            item = msg(item) if isinstance(item, str) else item
        if isinstance(item, Exception):
            raise item
        return result(item)

    def agent_requests(self):
        return [r for r in self.requests if r["tools"]]
