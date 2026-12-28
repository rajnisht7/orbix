"""Compare the Android desktop plans with Linux's action catalog."""
import itertools
import json
import os
import subprocess

import agent
import private_tab
import tasks
import workflow


def cases():
    shortcuts = ["CTRL+L", "CTRL+F", "CTRL+SHIFT+T", "CTRL+TAB", "SHIFT+TAB", "CTRL+A", "CTRL+HOME", "CTRL+END"]
    moves = [(30, 20), (-20, 35), (40, -30), (-50, -15), (0, 60), (60, 0)]
    keys = ["UP", "DOWN", "LEFT", "RIGHT", "HOME", "END"]
    for key, (x, y), arrow, button, wheel in itertools.product(
            shortcuts, moves, keys, ["left", "right"], [-2, 1]):
        steps = [
            ("press " + key, "hotkey", key),
            (f"move mouse by {x}, {y}", "move_pointer", f"{x},{y}"),
            (button + " click", "click", button),
            ("scroll down 2" if wheel < 0 else "scroll up 1", "scroll", str(wheel)),
            ("press " + arrow, "hotkey", arrow),
        ]
        for order, join in [([0, 1, 2, 3, 4], " then "), ([3, 4, 1, 2, 0], " fir ")]:
            yield join.join(steps[i][0] for i in order), [steps[i][1:] for i in order]


def plans():
    actions = sorted(tasks.ACTIONS - {"private_window"})
    catalog = dict(actions=actions, **agent.describe(actions, workflow.SITES, workflow.SHORTCUTS, True))
    matrix = dict(cases())
    assert len(matrix) == 2304
    requests = [dict(text=text) for text in matrix]
    expected = {}
    for browser in ["brave", "firefox", "chrome", "chromium", "edge"]:
        for phrase in ["open {} incognito window", "open a new {} private window",
                       "bhai {} incogito kholo", "open incognito window in {}", "{} me private window khol do"]:
            expected[phrase.format(browser)] = browser + "|private|home|-"
        expected[f"open youtube in {browser} incognito mode"] = browser + "|private|site|youtube"
    requests.extend(dict(text=text) for text in expected)
    skip = ["don't open brave incognito", "if brave is open press CTRL+L", "right click then launch editor",
            "how to open brave incognito?", "press ctrl+l then", "scroll down 1 after 5 minutes"]
    requests.extend(dict(text=text) for text in skip)
    live = dict(actions=actions + ["private_window"], conditions=["always"],
                tools={"private_window": list(private_tab.CONTROLS), "browse": "browser"})
    resize = {"make it full  screen": "fullscreen", "maximize the window": "maximize",
              "maximise it": "maximize", "minimize this browser": "minimize", "restore": "restore",
              "press F11": "toggle_fullscreen", "exit full screen": "restore",
              "bhai isko full screen kar do": "fullscreen", "make the private window fullscreen": "fullscreen"}
    scoped = dict(live, computer=True, tabVision=True)
    for text in ["right click", "press ENTER", "scroll down 2", "press TAB then press SPACE", "press F11"]:
        requests.append(dict(text=text, route="brave|private", catalog=scoped))
    for text in resize:
        requests.append(dict(text=text, route="brave|youtube", catalog=live))
    for text in ["don't maximize it", "maximize the editor", "fullscreen the video", "how to maximize it?"]:
        skip.append(text)
        requests.append(dict(text=text, route="brave|private", catalog=live))
    requests.append(dict(text="maximize it", route="brave|private", catalog=catalog))
    for text in ["uko close karo", "close it", "press ALT+F4", "open brave incognito"]:
        requests.append(dict(text=text, route="brave|private", catalog=live))
    requests.extend([dict(text="press CTRL+L", catalog={"actions": []}),
                     dict(text="move mouse by 2049,0"), dict(text="right click", route="brave|private"),
                     dict(text="close it", route="brave|private"), dict(text="left click", catalog={})])
    proc = subprocess.run(["java", "-ea", "-cp", os.environ["PROBE_CP"], "dev.deskpilot.remote.DesktopRequests"],
                          input="".join(json.dumps(r) + "\n" for r in [catalog, *requests]),
                          text=True, stdout=subprocess.PIPE, check=True)
    results = list(map(json.loads, proc.stdout.splitlines()))
    assert len(results) == len(requests)
    for req, result in zip(requests[len(matrix):], results[len(matrix):]):
        text = req["text"]
        if text in skip:
            assert result == {}, (text, result)
        elif text in resize:
            assert tasks.plan(result) == ("private_window", resize[text], 0), (text, result)
        elif req.get("catalog") == scoped:
            assert result == {"computer": True}, (text, result)
        elif req.get("catalog") == live:
            want = ("browse", "brave|private|home|-") if text.startswith("open") else ("private_window", "close")
            assert (result["action"], result["value"]) == want
        elif text in expected:
            assert tasks.plan(result) == ("browse", expected[text], 0), (text, result)
        else:
            assert result.get("error"), (text, result)
    for (text, want), result in zip(matrix.items(), results):
        assert result.get("action") == "workflow" and result["delay"] == 0 and "trigger" not in result, (text, result)
        steps = workflow.steps(result["value"], tasks.plan)
        assert [(s["action"], s["value"]) for s in steps] == want, text
        assert all(s["when"] == "always" and not s["match"] for s in steps)
        yield text, want, result


if __name__ == "__main__":
    print(sum(1 for _ in plans()), "desktop workflows passed")
