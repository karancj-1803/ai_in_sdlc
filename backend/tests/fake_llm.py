"""Scripted chat model with native tool calls. No real model is called."""
from langchain_core.messages import AIMessage


def call(name, **args):
    return {"name": name, "args": args}


def read(file, start=1, end=40):
    return call("read_file", path=file, start=start, end=end)


def location(file, start, end):
    return {"file": file, "start_line": start, "end_line": end}


def fix(file, line, old=None, new=None):
    """A one-line fix. By default it targets the "// <file> line <n>" lines of the test repositories."""
    old = old or f"// {file} line {line}"
    return {"file": file, "start_line": line, "end_line": line, "old_code": old,
            "new_code": new or old + " fixed", "why": "why"}


def submit(primary, *evidence, **fields):
    args = {
        "status": "probable", "confidence": 80, "root_cause": "cause",
        "primary_location": primary,
        "evidence": [{**item, "explanation": "why"} for item in evidence],
        "proposed_fix": {"strategy": "s", "minimum_safe_change": "m", "code_change": "c"},
        "fixes": [fix(primary["file"], primary["start_line"])] if primary else [],
    }
    return call("submit_findings", **{**args, **fields})


class Scripted:
    """Each turn is one tool call, a list of them, plain text, or an exception.

    The last turn repeats, so a model that never stops can be scripted.
    """

    def __init__(self, *turns):
        self.turns, self.seen, self.tools, self.count = list(turns), [], [], 0

    def bind_tools(self, tools, **kwargs):
        self.tools = tools
        return self

    def invoke(self, messages):
        self.seen.append(list(messages))
        turn = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(turn, Exception):
            raise turn
        if isinstance(turn, str):
            return AIMessage(content=turn)
        calls = []
        for item in turn if isinstance(turn, list) else [turn]:
            self.count += 1
            calls.append({**item, "id": f"c{self.count}", "type": "tool_call"})
        return AIMessage(content="", tool_calls=calls)

    def text(self, index=-1):
        """Everything the model had been sent at one turn."""
        return "\n".join(str(m.content) for m in self.seen[index])
