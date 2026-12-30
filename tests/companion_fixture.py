"""Local CLI peer. Each turn exercises a distinct tool request or question."""

import json
import sys


def emit(**fields):
    print(json.dumps(fields), flush=True)


def receive():
    return json.loads(input())


codex = sys.argv[1] == "app-server"
if codex:
    init = receive()
    assert init["method"] == "initialize"
    emit(id=init["id"], result={})
    assert receive()["method"] == "initialized"
    start = receive()
    assert start["method"] == "thread/start"
    assert start["params"]["approvalPolicy"] == "on-request"
    assert start["params"]["sandbox"] == "workspace-write"
    emit(id=start["id"], result={"thread": {"id": "test"}})
else:
    assert sys.argv[-2:] == ["--permission-prompt-tool", "stdio"]

while True:
    message = receive()
    if codex:
        assert message["method"] == "turn/start" and message["params"]["threadId"] == "test"
        text = message["params"]["input"][0]["text"]
        emit(id=message["id"], result={})
    else:
        assert message["type"] == "user"
        text = message["message"]["content"]
    n = int(text.split()[-1])
    question = "Choose target " + str(n)
    free = n % 3 == 0
    if codex:
        if free:
            emit(
                id=n,
                method="item/tool/requestUserInput",
                params=dict(questions=[dict(id="q", question=question)]),
            )
        else:
            emit(
                id=n,
                method="item/commandExecution/requestApproval",
                params=dict(command=text, threadId="test", cwd="/project"),
            )
        reply = receive()
        assert reply["id"] == n
        result = reply["result"]
        if free:
            assert result["answers"]["q"]["answers"] == [question]
        else:
            assert result["decision"] == ("accept" if n % 3 == 1 else "decline")
        emit(method="item/completed", params=dict(item=dict(type="agentMessage", text="Done " + text)))
        emit(method="turn/diff/updated", params=dict(diff="+" + text))
        emit(method="thread/tokenUsage/updated", params=dict(tokenUsage=dict(total=dict(totalTokens=n))))
        emit(method="turn/completed", params=dict(turn=dict(status="completed")))
    else:
        data = dict(questions=[dict(question=question)]) if free else dict(command=text)
        emit(
            type="control_request",
            request_id=str(n),
            request=dict(
                subtype="can_use_tool", tool_name="AskUserQuestion" if free else "Bash", input=data
            ),
        )
        reply = receive()["response"]
        assert reply["request_id"] == str(n)
        result = reply["response"]
        if free:
            assert result["updatedInput"]["answers"][question] == question
        else:
            assert result["behavior"] == ("allow" if n % 3 == 1 else "deny")
        emit(type="assistant", message=dict(content=[dict(type="text", text="Done " + text)]))
        emit(type="result", subtype="success", total_cost_usd=n / 10000)
