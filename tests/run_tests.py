"""Browser tests for the card, run in Chromium against tests/harness.html.

Usage: python3 tests/run_tests.py   (set CHROME_PATH to use an installed Chrome)
"""
import functools
import http.server
import os
import pathlib
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
failures = []


def serve():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *a, **k: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def check(name, condition, detail=""):
    print(("PASS  " if condition else "FAIL  ") + name + (f"  [{detail}]" if detail and not condition else ""))
    if not condition:
        failures.append(name)


PANELS = [
    {"name": "climate", "card": {"type": "stub", "label": "climate"}},
    {"name": "camera", "card": {"type": "stub", "label": "camera"}},
    {"name": "remote", "card": {"type": "stub", "label": "remote"}},
]


def run():
    server = serve()
    url = f"http://127.0.0.1:{server.server_address[1]}/tests/harness.html"
    with sync_playwright() as p:
        kwargs = {"args": ["--proxy-bypass-list=127.0.0.1"]}
        if os.environ.get("CHROME_PATH"):
            kwargs["executable_path"] = os.environ["CHROME_PATH"]
            kwargs["args"].append("--no-sandbox")
        browser = p.chromium.launch(**kwargs)
        page = browser.new_page(viewport={"width": 800, "height": 600})
        page.goto(url)

        def js(expr, arg=None):
            return page.evaluate(expr, arg)

        def make(config):
            js("(c) => window.makeCard(c)", {"type": "custom:pop-in-card", "slide": 120, **config})

        sr = "document.querySelector('pop-in-card').shadowRoot"

        def names():
            return js(f"[...{sr}.querySelectorAll('.panel')].map(p => p.dataset.panel + (p.classList.contains('off') ? '*' : ''))")

        def close_hidden():
            return js(f"{sr}.querySelector('.close').hidden")

        def wait(ms=260):
            js("(ms) => window.wait(ms)", ms)

        def cmd(detail):
            js("(d) => window.cmd(d)", detail)

        def state(entity, value):
            js("([e, v]) => window.setState(e, v)", [entity, value])

        def err(config):
            return js("""(c) => { try { document.createElement('pop-in-card').setConfig(c); return ''; } catch (e) { return e.message; } }""", config)

        # 1. Configuration errors.
        check("panels are required", "panels" in err({}), err({}))
        check("a panel needs a name", "name" in err({"panels": [{"card": {"type": "x"}}]}))
        check("a panel needs a card with a type", "card" in err({"panels": [{"name": "a", "card": {}}]}))
        check("names must be unique", "twice" in err({"panels": [{"name": "a", "card": {"type": "x"}}, {"name": "a", "card": {"type": "x"}}]}))
        check("default must exist", "default" in err({"panels": PANELS, "default": "nope"}))
        check("from is checked", "from" in err({"panels": PANELS, "from": "up"}))
        check("a trigger needs an entity", "entity" in err({"panels": [{"name": "a", "card": {"type": "x"}, "trigger": {}}]}))
        check("a valid config is accepted", err({"panels": PANELS, "default": "climate"}) == "")

        # 1b. conditions: options that apply while a screen condition holds.
        stage_from = lambda: js(f"[...{sr}.querySelector('.stage').classList].find(c => c.startsWith('from-'))")
        cond = [{"condition": "screen", "max_width": 500, "options": {"from": "bottom"}}]
        page.set_viewport_size({"width": 800, "height": 600})
        make({"panels": PANELS, "default": "climate", "from": "right", "conditions": cond})
        check("a condition that does not hold changes nothing", stage_from() == "from-right", stage_from())
        page.set_viewport_size({"width": 450, "height": 600})
        wait(200)
        check("when it starts to hold its options apply", stage_from() == "from-bottom", stage_from())
        check("the default panel is still shown after the rebuild", names() == ["climate"], names())
        page.set_viewport_size({"width": 800, "height": 600})
        wait(200)
        check("and when it stops the base options return", stage_from() == "from-right", stage_from())
        page.set_viewport_size({"width": 450, "height": 600})
        make({"panels": PANELS, "default": "climate", "from": "right", "conditions": cond})
        check("a condition that holds at the start applies at once", stage_from() == "from-bottom", stage_from())
        make({"panels": PANELS, "default": "climate", "conditions": cond + [{"condition": "screen", "max_width": 500, "options": {"from": "left"}}]})
        check("a later condition wins", stage_from() == "from-left", stage_from())
        make({"panels": PANELS, "default": "climate", "from": "top", "conditions": [{"condition": "screen", "max_width": 500, "options": {"from": None}}]})
        check("null brings the default back", stage_from() == "from-right", stage_from())
        make({"panels": PANELS, "default": "climate", "conditions": [{"condition": "screen", "media_query": "(max-width: 500px)", "options": {"slide": 50}}]})
        check("media_query works and slide can be set", js("document.querySelector('pop-in-card').style.getPropertyValue('--pop-in-card-slide')") == "50ms")
        make({"panels": PANELS, "default": "climate", "conditions": [{"condition": "screen", "min_width": 600, "options": {"from": "left"}}]})
        check("min_width does not hold on a narrow screen", stage_from() == "from-right", stage_from())
        page.set_viewport_size({"width": 800, "height": 600})
        wait(100)
        for bad, why in [
            ({"conditions": "no"}, "conditions must be a list"),
            ({"conditions": [{"condition": "state", "options": {"from": "left"}}]}, "only screen conditions"),
            ({"conditions": [{"condition": "screen", "options": {"from": "left"}}]}, "a width or media query is needed"),
            ({"conditions": [{"condition": "screen", "max_width": 500}]}, "options are needed"),
            ({"conditions": [{"condition": "screen", "max_width": 500, "options": {"panels": []}}]}, "panels cannot be set"),
            ({"conditions": [{"condition": "screen", "max_width": 500, "options": {"from": "up"}}]}, "a bad value is found now"),
        ]:
            check("rejects: " + why, err({"panels": PANELS, **bad}) != "")
        page.set_viewport_size({"width": 800, "height": 600})

        # 1c. A panel's own from, and from while a screen condition holds.
        page.set_viewport_size({"width": 800, "height": 600})
        wait(100)
        panel_from = lambda n: js(f"[...{sr}.querySelector('.panel[data-panel={n}]').classList].find(c => c.startsWith('from-'))")
        pcond = [{"condition": "screen", "max_width": 500, "options": {"from": "bottom"}}]
        PP = [
            {"name": "climate", "card": {"type": "stub", "label": "climate"}},
            {"name": "camera", "card": {"type": "stub", "label": "camera"}, "conditions": pcond},
            {"name": "remote", "card": {"type": "stub", "label": "remote"}, "from": "left", "conditions": pcond},
        ]
        make({"panels": PP, "default": "climate"})
        cmd({"show": "camera"})
        cmd({"show": "remote"})
        check("a panel without its own from uses the card's", panel_from("climate") == "from-right", panel_from("climate"))
        check("a condition that does not hold changes nothing", panel_from("camera") == "from-right", panel_from("camera"))
        check("a panel's own from replaces the card's", panel_from("remote") == "from-left", panel_from("remote"))
        page.set_viewport_size({"width": 450, "height": 600})
        wait(100)
        make({"panels": PP, "default": "climate"})
        cmd({"show": "camera"})
        cmd({"show": "remote"})
        check("on a phone only the panel with the condition changes", (panel_from("climate"), panel_from("camera"), panel_from("remote")) == ("from-right", "from-bottom", "from-bottom"), (panel_from("climate"), panel_from("camera"), panel_from("remote")))
        wait(300)
        make({"panels": PP, "default": "climate", "slide": 2000})
        cmd({"show": "camera"})
        wait(100)
        mid = js(f"getComputedStyle({sr}.querySelector('.panel[data-panel=camera]')).transform")
        parts = [float(x) for x in mid.replace("matrix(", "").replace(")", "").split(",")] if mid.startswith("matrix") else [1, 0, 0, 1, 0, 0]
        check("a panel with from bottom slides in vertically", abs(parts[4]) < 1 and parts[5] > 1, mid)
        make({"panels": [{**PP[1], "conditions": [{"condition": "screen", "max_width": 500, "options": {"from": None}}]}, PP[0]], "default": "climate", "from": "top"})
        cmd({"show": "camera"})
        check("null on a panel brings the card's from back", panel_from("camera") == "from-top", panel_from("camera"))
        page.set_viewport_size({"width": 800, "height": 600})
        wait(100)
        for bad, why in [
            ({"from": "up"}, "a bad panel from"),
            ({"conditions": [{"condition": "screen", "max_width": 500, "options": {"from": "up"}}]}, "a bad from in a panel condition"),
            ({"conditions": [{"condition": "screen", "max_width": 500, "options": {"slide": 10}}]}, "only from can be set by a panel condition"),
            ({"conditions": [{"condition": "state", "options": {"from": "left"}}]}, "only screen conditions"),
        ]:
            check("rejects: " + why, err({"panels": [{**PP[0], **bad}]}) != "")

        # 2. Default panel.
        make({"panels": PANELS, "default": "climate"})
        check("the default panel is shown", names() == ["climate"], names())
        check("the default panel has no close button", close_hidden() is True)
        check("the default card gets hass", js("window.stubHass") >= 1)
        make({"panels": PANELS})
        check("without a default nothing is shown", names() == [], names())

        # 3. Commands from a tile.
        make({"panels": PANELS, "default": "climate"})
        cmd({"show": "camera"})
        check("show pops a panel in", names() == ["climate", "camera"], names())
        check("the close button appears", close_hidden() is False)
        check("the panel card is created", "up:camera" in js("window.cardEvents"), js("window.cardEvents"))
        cmd({"hide": "camera"})
        check("hide slides the panel out", names() == ["climate", "camera*"], names())
        wait()
        check("the hidden panel is removed", names() == ["climate"], names())
        check("its card is unloaded", "down:camera" in js("window.cardEvents"), js("window.cardEvents"))
        check("the default stays mounted", "down:climate" not in js("window.cardEvents"))
        check("the close button hides again", close_hidden() is True)
        cmd({"toggle": "remote"})
        check("toggle shows", names() == ["climate", "remote"], names())
        cmd({"toggle": "remote"})
        wait()
        check("toggle hides", names() == ["climate"], names())
        cmd({"show": "camera"})
        cmd({"show": "remote"})
        check("a second panel covers the first", names() == ["climate", "camera", "remote"], names())
        wait()
        check("the covered panel is removed", names() == ["climate", "remote"], names())
        z = js(f"[...{sr}.querySelectorAll('.panel')].map(p => p.style.zIndex)")
        check("the newest panel is on top", int(z[1]) > int(z[0]), z)
        cmd({"hide": True})
        wait()
        check("hide true closes whatever is on top", names() == ["climate"], names())
        cmd({"show": "nope"})
        check("an unknown panel is ignored", names() == ["climate"], names())

        # 4. The close button and the ll-custom path.
        cmd({"show": "camera"})
        js(f"{sr}.querySelector('.close').click()")
        wait()
        check("the close button closes the panel", names() == ["climate"], names())
        js("window.dispatchEvent(new CustomEvent('ll-custom', { detail: { action: 'fire-dom-event', pop_in: { show: 'remote' } } }))")
        wait(60)
        check("a fire-dom-event action works", names() == ["climate", "remote"], names())
        js("window.dispatchEvent(new CustomEvent('ll-custom', { detail: { action: 'fire-dom-event', other: 1 } }))")
        check("other ll-custom events are ignored", names() == ["climate", "remote"], names())

        # 5. Id targeting.
        make({"id": "mid", "panels": PANELS, "default": "climate"})
        cmd({"id": "other", "show": "camera"})
        check("a command for another id is ignored", names() == ["climate"], names())
        cmd({"id": "mid", "show": "camera"})
        check("a command for this id works", names() == ["climate", "camera"], names())
        make({"id": "mid", "panels": PANELS})
        cmd({"show": "camera"})
        check("a command without an id reaches every card", names() == ["camera"], names())

        # 6. Trigger entities.
        trig = [
            {"name": "climate", "card": {"type": "stub", "label": "climate"}},
            {"name": "person", "priority": 1, "card": {"type": "stub", "label": "person"}, "trigger": {"entity": "binary_sensor.door"}},
            {"name": "doorbell", "priority": 5, "hold": 0.2, "card": {"type": "stub", "label": "bell"}, "trigger": {"entity": "binary_sensor.bell", "state": "on"}},
            {"name": "away", "card": {"type": "stub", "label": "away"}, "trigger": {"entity": "sensor.mode", "not_state": ["home"]}},
            {"name": "remote", "priority": 2, "card": {"type": "stub", "label": "remote"}},
        ]
        make({"panels": trig, "default": "climate"})
        check("nothing triggers at first", names() == ["climate"], names())
        state("binary_sensor.door", "on")
        check("a trigger shows its panel", names() == ["climate", "person"], names())
        state("binary_sensor.bell", "on")
        check("a higher priority panel covers it", names()[-1] == "doorbell", names())
        state("binary_sensor.bell", "off")
        check("the held panel stays during its hold time", "doorbell" in names() and names()[-1] == "doorbell", names())
        wait(320)
        check("it goes after the hold time", names() == ["climate", "person"], names())
        state("binary_sensor.door", "off")
        wait()
        check("the panel goes when its trigger clears", names() == ["climate"], names())
        state("sensor.mode", "away")
        check("not_state triggers on any other state", names() == ["climate", "away"], names())
        state("sensor.mode", "home")
        wait()
        check("not_state clears", names() == ["climate"], names())

        # 7. Dismissing a triggered panel.
        state("binary_sensor.door", "on")
        js(f"{sr}.querySelector('.close').click()")
        wait()
        check("closing a triggered panel hides it", names() == ["climate"], names())
        state("binary_sensor.door", "on")
        check("it stays closed while the trigger stays on", names() == ["climate"], names())
        state("binary_sensor.door", "off")
        state("binary_sensor.door", "on")
        check("it comes back on the next trigger", names() == ["climate", "person"], names())
        state("binary_sensor.door", "off")
        wait()

        # 8. Manual against trigger priority.
        state("binary_sensor.door", "on")
        cmd({"show": "remote"})
        check("a manual panel beats a trigger of equal or lower priority", names()[-1] == "remote", names())
        state("binary_sensor.bell", "on")
        check("a higher priority trigger takes over from a manual panel", names()[-1] == "doorbell", names())
        state("binary_sensor.bell", "off")
        wait(320)
        check("the manual panel returns after it", names()[-1] == "remote", names())
        state("binary_sensor.door", "off")
        cmd({"hide": True})
        wait()

        # 9. Panel timeout.
        make({"panels": [{"name": "a", "command_timeout": 0.15, "card": {"type": "stub", "label": "a"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d"})
        cmd({"show": "a"})
        check("a timed panel shows", names() == ["d", "a"], names())
        wait(420)
        check("a timed panel closes by itself", names() == ["d"], names())

        # 9b. command_timeout: a tap closes the panel on its own timer, a trigger keeps the panel while it is on.
        ct = [
            {"name": "base", "card": {"type": "stub", "label": "base"}},
            {"name": "cam", "timeout": 0, "command_timeout": 0.15, "hold": 5, "card": {"type": "stub", "label": "cam"}, "trigger": {"entity": "binary_sensor.bell"}},
        ]
        make({"panels": ct, "default": "base"})
        state("binary_sensor.bell", "off")
        wait()
        cmd({"show": "cam"})
        check("command_timeout: a tap shows the panel", names() == ["base", "cam"], names())
        wait(420)
        check("command_timeout: a tap closes it after command_timeout", names() == ["base"], names())
        state("binary_sensor.bell", "on")
        wait(420)
        check("command_timeout: a trigger keeps it past command_timeout (timeout 0)", names() == ["base", "cam"], names())
        state("binary_sensor.bell", "off")
        # the card's command_timeout is the default for every panel; the default itself never auto-closes a tap
        make({"panels": [{"name": "a", "timeout": 0.15, "card": {"type": "stub", "label": "a"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d"})
        cmd({"show": "a"})
        wait(420)
        check("command_timeout: by default a tap is never closed by timeout", names() == ["d", "a"], names())
        make({"panels": [{"name": "a", "card": {"type": "stub", "label": "a"}}, {"name": "b", "card": {"type": "stub", "label": "b"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d", "command_timeout": 0.15})
        cmd({"show": "a"})
        wait(420)
        check("command_timeout: the card's value closes a tap on any panel", names() == ["d"], names())
        cmd({"show": "b"})
        wait(420)
        check("command_timeout: and on every other panel", names() == ["d"], names())
        make({"panels": [{"name": "a", "command_timeout": 0, "card": {"type": "stub", "label": "a"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d", "command_timeout": 0.15})
        cmd({"show": "a"})
        wait(420)
        check("command_timeout: a panel's 0 keeps it open against the card's value", names() == ["d", "a"], names())
        make({"panels": [{"name": "a", "command_timeout": 0.15, "card": {"type": "stub", "label": "a"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d", "command_timeout": 30})
        cmd({"show": "a"})
        wait(420)
        check("command_timeout: a panel's value wins over the card's", names() == ["d"], names())
        make({"panels": [{"name": "a", "command_timeout": 0, "card": {"type": "stub", "label": "a"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d", "command_timeout": 0.15})
        cmd({"show": "a"})
        wait(420)
        check("command_timeout: works on a panel with no trigger", names() == ["d", "a"], names())

        # 10. Options.
        make({"panels": PANELS, "from": "left", "slide": 120})
        check("from sets the direction class", js(f"{sr}.querySelector('.stage').classList.contains('from-left')") is True)
        check("slide sets the transition time", js("document.querySelector('pop-in-card').style.getPropertyValue('--pop-in-card-slide')") == "120ms")
        make({"panels": PANELS, "close_button": False})
        cmd({"show": "camera"})
        check("close_button false hides the button", close_hidden() is True)
        make({"panels": PANELS, "default": "climate"})
        cmd({"show": "camera"})
        wait(120)
        x = js(f"getComputedStyle({sr}.querySelector('.panel[data-panel=camera]')).transform")
        check("a new panel ends at rest", x in ("none", "matrix(1, 0, 0, 1, 0, 0)"), x)
        cmd({"hide": "camera"})
        x = js(f"getComputedStyle({sr}.querySelector('.panel[data-panel=camera]')).transform")
        check("a leaving panel moves off to the side", x != "none" and x != "matrix(1, 0, 0, 1, 0, 0)", x)
        wait()

        # 11. Reconfiguring and removing.
        js("""() => document.querySelector('pop-in-card').setConfig({ type: 'custom:pop-in-card', slide: 40, panels: [{ name: 'z', card: { type: 'stub', label: 'z' } }], default: 'z' })""")
        wait(60)
        check("setConfig starts over", names() == ["z"], names())
        js("() => document.querySelector('pop-in-card').remove()")
        wait(60)
        check("removing the card unloads the panels", "down:z" in js("window.cardEvents"), js("window.cardEvents"))

        # 11b. Direction: forward slides in over, back slides the current one out.
        make({"panels": PANELS, "default": "climate"})
        vis = lambda n: js(f"{sr}.querySelector('.panel[data-panel={n}]').style.visibility")
        zi = lambda n: int(js(f"{sr}.querySelector('.panel[data-panel={n}]').style.zIndex"))
        cmd({"show": "camera"})
        check("the default is still visible while the panel slides in", vis("climate") == "", vis("climate"))
        wait()
        check("the default is hidden once the panel has landed", vis("climate") == "hidden", vis("climate"))
        check("the default stays mounted", "down:climate" not in js("window.cardEvents"))
        cmd({"show": "remote"})
        wait()
        check("forward again: only the newest panel is left", names() == ["climate", "remote"], names())
        cmd({"show": "camera"})
        check("back: the earlier panel is already in place, not sliding", names() == ["climate", "remote*", "camera"] or names() == ["climate", "camera", "remote*"], names())
        check("back: the current panel is above the earlier one", zi("remote") > zi("camera"), (zi("remote"), zi("camera")))
        wait()
        check("back: the current panel is gone afterwards", names() == ["climate", "camera"], names())
        cmd({"show": "climate"})
        check("back to the default: it is visible straight away", vis("climate") == "", vis("climate"))
        check("back to the default: the panel slides out", "camera*" in names(), names())
        wait()
        check("back to the default: the panel is removed", names() == ["climate"], names())

        # 11c. Same height for every panel.
        make({"panels": PANELS, "default": "climate"})
        h = js(f"(() => {{ const p = {sr}.querySelector('.panel'); return [p.getBoundingClientRect().height, p.firstElementChild.getBoundingClientRect().height]; }})()")
        check("fill makes the card as tall as the panel", h[0] > 100 and abs(h[0] - h[1]) < 1, h)
        make({"panels": PANELS, "default": "climate", "fill": False})
        h = js(f"(() => {{ const p = {sr}.querySelector('.panel'); return [p.getBoundingClientRect().height, p.firstElementChild.getBoundingClientRect().height]; }})()")
        check("fill false leaves the card at its own height", h[1] < h[0] - 50, h)

        # 11d. The slide starts after the card is in and has drawn.
        make({"panels": PANELS, "default": "climate"})
        cmd({"show": "camera"})
        check("the card is added while the panel waits off to the side", js("window.offAtMount") is True, js("window.offAtMount"))
        wait(160)
        check("then the panel slides in", names() == ["climate", "camera"], names())

        # 12. Editor without Home Assistant's card editor: the options and a YAML list of panels.
        make({"panels": PANELS, "default": "climate"})
        r = js(
            """() => {
              const ed = document.createElement('pop-in-card-editor');
              document.body.appendChild(ed);
              const events = [];
              ed.addEventListener('config-changed', e => events.push(e.detail.config));
              ed.setConfig({panels: [{name: 'a', card: {type: 'x'}}]});
              const form = ed._form;
              const out = {data: {...form.data}};
              out.top = form.schema.filter(s => !s.type).map(s => s.name);
              out.groups = form.schema.filter(s => s.type === 'expandable').map(g => [g.title, g.schema.map(s => s.name)]);
              out.expanded = form.schema.filter(s => s.type === 'expandable').map(g => !!g.expanded);
              out.labels = ['close_button', 'fill', 'from', 'slide', 'id', 'default'].map(n => form.computeLabel({name: n}));
              out.helper = form.computeHelper({name: 'slide'});
              const fire = (v) => form.dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...form.data, ...v}}}));
              fire({from: 'left', slide: 350});
              out.afterFrom = events[events.length - 1];
              fire({default: 'a'});
              out.afterDefault = events[events.length - 1];
              fire({default: '__none__'});
              out.afterNone = events[events.length - 1];
              fire({close_button: false, fill: false, slide: 500});
              out.afterAppearance = events[events.length - 1];
              out.defaults = form.schema.find(s => s.name === 'default').selector.select.options.map(o => o.value);
              out.hasYaml = !!ed.shadowRoot.querySelector('ha-yaml-editor');
              ed._yaml.dispatchEvent(new CustomEvent('value-changed', {detail: {value: [{name: 'b', card: {type: 'y'}}], isValid: true}}));
              out.afterYaml = events[events.length - 1];
              ed._yaml.dispatchEvent(new CustomEvent('value-changed', {detail: {value: {a: 1}, isValid: true}}));
              out.error = ed.shadowRoot.querySelector('#panels-error').textContent;
              ed.remove();
              return out;
            }"""
        )
        d = r["data"]
        check("editor shows defaults", d["slide"] == 350 and d["from"] == "right" and d["close_button"] is True and d["fill"] is True and d["default"] == "__none__", d)
        check("only Id and Default panel are always shown", r["top"] == ["id", "default"], r["top"])
        check("the other options sit under Appearance and Behavior", r["groups"] == [["Appearance", ["close_button", "fill"]], ["Behavior", ["from", "slide", "command_timeout"]], ["Panel style", ["panel_style"]]], r["groups"])
        check("the groups start collapsed", not any(r["expanded"]), r["expanded"])
        check("the options have the requested names", r["labels"][:4] == ["Show close", "Fill height", "Slide in from", "Slide time (ms)"] and r["labels"][4:] == ["Id", "Default panel"], r["labels"])
        check("a helper includes the default", "Default: 350" in (r["helper"] or ""), r["helper"])
        check("editor saves a changed option and drops defaults", r["afterFrom"].get("from") == "left" and "slide" not in r["afterFrom"] and r["afterFrom"]["panels"][0]["name"] == "a", r["afterFrom"])
        check("choosing a default panel saves it", r["afterDefault"].get("default") == "a", r["afterDefault"])
        check("None removes the default", "default" not in r["afterNone"], r["afterNone"])
        check("appearance options save when they differ from the defaults", r["afterAppearance"].get("close_button") is False and r["afterAppearance"].get("fill") is False and r["afterAppearance"].get("slide") == 500, r["afterAppearance"])
        check("the default choices are None and the panel names", r["defaults"] == ["__none__", "a"], r["defaults"])
        check("without Home Assistant's card editor the panels are a YAML list", r["hasYaml"] and r["afterYaml"]["panels"][0]["name"] == "b", r)
        check("editor rejects panels that are not a list", "list" in r["error"], r["error"])

        # 13. Editor with Home Assistant's card editor: one tab and one visual editor per panel.
        r = js(
            """async () => {
              customElements.define('hui-card-element-editor', class extends HTMLElement {
                set value(v) { this._v = v; this.dataset.type = v.type; }
                toggleMode() { window.__toggled = true; }
                emit(config) { this.dispatchEvent(new CustomEvent('config-changed', {detail: {config, guiModeAvailable: true}})); }
              });
              customElements.define('hui-card-picker', class extends HTMLElement {
                pick(config) { this.dispatchEvent(new CustomEvent('config-changed', {detail: {config}})); }
              });
              const ed = document.createElement('pop-in-card-editor');
              document.body.appendChild(ed);
              const events = [];
              ed.addEventListener('config-changed', e => events.push(e.detail.config));
              ed.setConfig({default: 'b', panels: [
                {name: 'a', card: {type: 'x'}},
                {name: 'b', priority: 2, hold: 30, trigger: {entity: 'binary_sensor.bell', state: ['on']}, card: {type: 'y', entity: 'e.1'}},
              ]});
              const q = (s) => ed.shadowRoot.querySelector(s);
              const pf = () => q('.panelform');
              const last = () => events[events.length - 1];
              const setPanel = (v) => pf().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...pf().data, ...v}}}));
              const out = {};
              out.groupsExpanded = JSON.parse(JSON.stringify(pf().schema)).filter(g => g.type === 'expandable').map(g => !!g.expanded);
              out.order = [...q('#panels').children].map(e => e.className).filter(c => c === 'cardeditor' || c === 'panelform');
              out.tabs = [...ed.shadowRoot.querySelectorAll('.tab:not(.add)')].map(b => b.textContent);
              out.first = q('hui-card-element-editor').dataset.type;
              out.noYaml = !q('ha-yaml-editor') && !q('textarea');
              out.firstData = {...pf().data};
              q('.tab:nth-child(2)').click();
              out.second = q('hui-card-element-editor').dataset.type;
              out.secondData = {...pf().data};
              out.stripped = q('hui-card-element-editor')._v.name === undefined && q('hui-card-element-editor')._v.priority === undefined && q('hui-card-element-editor')._v.trigger === undefined;
              q('hui-card-element-editor').emit({type: 'y', entity: 'e.2'});
              out.afterCard = last().panels[1];
              setPanel({priority: 5, hold: 0, trigger_entity: 'sensor.mode', trigger_state: 'home, away'});
              out.afterOptions = last().panels[1];
              setPanel({trigger_state: '', trigger_not_state: 'away'});
              out.afterNot = last().panels[1].trigger;
              setPanel({trigger_entity: ''});
              out.afterNoTrigger = last().panels[1];
              setPanel({style: 'ha-card { color: red; }'});
              out.styleSaved = last().panels[1].style;
              setPanel({style: ''});
              out.styleCleared = !('style' in last().panels[1]);
              const main = ed.shadowRoot.querySelector('#main');
              main.dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...main.data, panel_style: 'ha-card { color: blue; }'}}}));
              out.mainStyle = last().panel_style;
              main.dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...main.data, panel_style: ''}}}));
              out.mainCleared = !('panel_style' in last());
              const before = events.length;
              setPanel({name: 'a'});
              out.dupError = q('#panels-error').textContent;
              out.dupEmitted = events.length !== before;
              setPanel({name: ''});
              out.emptyError = q('#panels-error').textContent;
              setPanel({name: 'second'});
              out.renamed = {tabs: [...ed.shadowRoot.querySelectorAll('.tab:not(.add)')].map(b => b.textContent), default: last().default, error: q('#panels-error').textContent};
              q('.toolbar .prev').click();
              out.afterMove = last().panels.map(p => p.name);
              out.activeAfterMove = q('.tab.active').textContent;
              q('.toolbar .toggle').click();
              out.toggled = window.__toggled === true;
              q('.tab.add').click();
              out.picker = !!q('hui-card-picker');
              out.formHidden = pf().hidden;
              q('hui-card-picker').pick({type: 'c'});
              out.afterAdd = last().panels.map(p => p.name);
              out.addedCard = last().panels[2].card;
              out.activeAfterAdd = q('.tab.active').textContent;
              q('.toolbar .copy').click();
              out.clip = sessionStorage.getItem('dashboardCardClipboard');
              q('.tab:nth-child(1)').click();
              q('.toolbar .delete').click();
              out.afterDelete = {names: last().panels.map(p => p.name), default: last().default};
              ed.remove();
              return out;
            }"""
        )
        check("the groups in the panel form start collapsed", not any(r["groupsExpanded"]), r["groupsExpanded"])
        check("the card editor comes before the panel options", r["order"] == ["cardeditor", "panelform"], r["order"])
        check("one tab per panel, named after the panel", r["tabs"] == ["a", "b"], r["tabs"])
        check("each panel gets its own visual editor and no YAML list", r["first"] == "x" and r["noYaml"], r)
        check("a panel with no trigger shows empty trigger fields", r["firstData"]["name"] == "a" and r["firstData"]["trigger_entity"] == "" and r["firstData"]["priority"] == 0, r["firstData"])
        check("selecting a tab shows that panel's card and options", r["second"] == "y" and r["secondData"]["name"] == "b" and r["secondData"]["trigger_entity"] == "binary_sensor.bell" and r["secondData"]["trigger_state"] == "on" and r["secondData"]["priority"] == 2 and r["secondData"]["hold"] == 30, r["secondData"])
        check("the card editor only sees the card", r["stripped"])
        check("editing a card keeps the panel's options", r["afterCard"] == {"name": "b", "priority": 2, "hold": 30, "trigger": {"entity": "binary_sensor.bell", "state": ["on"]}, "card": {"type": "y", "entity": "e.2"}}, r["afterCard"])
        check("editing the options keeps the card and writes the trigger", r["afterOptions"] == {"name": "b", "priority": 5, "trigger": {"entity": "sensor.mode", "state": ["home", "away"]}, "card": {"type": "y", "entity": "e.2"}}, r["afterOptions"])
        check("a not-state trigger drops the state", r["afterNot"] == {"entity": "sensor.mode", "not_state": "away"}, r["afterNot"])
        check("clearing the trigger entity removes the trigger", "trigger" not in r["afterNoTrigger"] and r["afterNoTrigger"]["name"] == "b", r["afterNoTrigger"])
        check("a panel's own style is saved, and removed when emptied", r["styleSaved"] == "ha-card { color: red; }" and r["styleCleared"], (r["styleSaved"], r["styleCleared"]))
        check("the card's panel style is saved from the Panel style group, and removed when emptied", r["mainStyle"] == "ha-card { color: blue; }" and r["mainCleared"], (r["mainStyle"], r["mainCleared"]))
        check("a name used twice is refused with a message", r["dupEmitted"] is False and "another panel" in r["dupError"], (r["dupEmitted"], r["dupError"]))
        check("an empty name is refused with a message", "needs a name" in r["emptyError"], r["emptyError"])
        check("a rename shows on the tab and follows the default panel", r["renamed"]["tabs"] == ["a", "second"] and r["renamed"]["default"] == "second" and r["renamed"]["error"] == "", r["renamed"])
        check("a panel moves before its neighbour and stays selected", r["afterMove"] == ["second", "a"] and r["activeAfterMove"] == "second", (r["afterMove"], r["activeAfterMove"]))
        check("the code toggle reaches the card editor", r["toggled"])
        check("the plus tab shows the card picker and no panel options", r["picker"] and r["formHidden"], (r["picker"], r["formHidden"]))
        check("a picked card is appended as a new, named panel and selected", r["afterAdd"] == ["second", "a", "panel3"] and r["addedCard"] == {"type": "c"} and r["activeAfterAdd"] == "panel3", r)
        check("copy uses the dashboard clipboard", r["clip"] == '{"type":"c"}', r["clip"])
        check("deleting the default panel clears the default", r["afterDelete"]["names"] == ["a", "panel3"] and r["afterDelete"]["default"] is None, r["afterDelete"])


        # 14. editor preview follows the selected tab
        make({"panels": PANELS})
        names_dash = js(f"[...{sr}.querySelectorAll('.panel')].map(p => p.dataset.panel)")
        check("a dashboard card with no default shows nothing", names_dash == [], names_dash)
        r = js(
            """async () => {
              const card = document.querySelector('pop-in-card');
              const shown = () => [...card.shadowRoot.querySelectorAll('.panel:not(.off)')].map(p => p.dataset.panel);
              const out = {};
              window.__piPreviewPanel = 'camera';
              window.dispatchEvent(new CustomEvent('pop-in-card-preview'));
              await new Promise(r => setTimeout(r, 400));
              out.notPreview = shown();
              card.preview = true;
              window.dispatchEvent(new CustomEvent('pop-in-card-preview'));
              await new Promise(r => setTimeout(r, 400));
              out.camera = shown();
              window.__piPreviewPanel = 'remote';
              window.dispatchEvent(new CustomEvent('pop-in-card-preview'));
              await new Promise(r => setTimeout(r, 400));
              out.remote = shown();
              window.__piPreviewPanel = 'gone';
              window.dispatchEvent(new CustomEvent('pop-in-card-preview'));
              await new Promise(r => setTimeout(r, 400));
              out.fallback = shown();
              return out;
            }"""
        )
        check("a card that is not a preview ignores the editor's tab", r["notPreview"] == [], r["notPreview"])
        check("a preview card shows the selected tab's panel", r["camera"] == ["camera"], r["camera"])
        check("a preview card follows tab changes", r["remote"] == ["remote"], r["remote"])
        check("a preview card falls back to the first panel", r["fallback"] == ["climate"], r["fallback"])

        # 15. panel style
        js(
            """() => {
              if (customElements.get('ha-card')) return;
              customElements.define('ha-card', class extends HTMLElement {
                constructor() { super(); this.attachShadow({ mode: 'open' }).innerHTML = '<style>:host{display:block;background:rgb(40,40,40)}</style><slot></slot>'; }
              });
              // a leaf card: one ha-card in its shadow root
              customElements.define('t-leaf', class extends HTMLElement {
                setConfig(c) { this.c = c; }
                connectedCallback() { if (!this.shadowRoot) this.attachShadow({ mode: 'open' }).innerHTML = '<ha-card>leaf</ha-card>'; }
              });
              // a leaf whose own stylesheet makes its ha-card transparent (like a graph card)
              customElements.define('t-clear', class extends HTMLElement {
                setConfig(c) { this.c = c; }
                connectedCallback() { if (!this.shadowRoot) this.attachShadow({ mode: 'open' }).innerHTML = '<style>ha-card{background:none}</style><ha-card>clear</ha-card>'; }
              });
              // a leaf whose ha-card is transparent only because nothing paints it
              customElements.define('t-bare', class extends HTMLElement {
                setConfig(c) { this.c = c; }
                connectedCallback() { if (!this.shadowRoot) this.attachShadow({ mode: 'open' }).innerHTML = '<ha-card style="--x:1">bare</ha-card>'; }
              });
              // like a vertical-stack: no ha-card of its own, creates its children
              customElements.define('t-stack', class extends HTMLElement {
                setConfig(c) { this.c = c; }
                connectedCallback() {
                  if (this.shadowRoot) return;
                  const r = this.attachShadow({ mode: 'open' });
                  const build = () => {
                    for (const cc of this.c.cards) { const e = document.createElement(cc.tag); e.setConfig(cc); r.appendChild(e); }
                  };
                  if (this.c.late) setTimeout(build, 200); else build();
                }
              });
              // like stack-in-card: its own ha-card holding the child cards
              customElements.define('t-stackin', class extends HTMLElement {
                setConfig(c) { this.c = c; }
                connectedCallback() {
                  if (this.shadowRoot) return;
                  const r = this.attachShadow({ mode: 'open' });
                  const card = document.createElement('ha-card');
                  if (this.c.transparent) card.style.background = 'none';
                  r.appendChild(card);
                  for (const cc of this.c.cards) { const e = document.createElement(cc.tag); e.setConfig(cc); card.appendChild(e); }
                }
              });
              customElements.define('gap-card', class extends HTMLElement {
                setConfig(c) { this.c = c; }
                connectedCallback() { if (!this.shadowRoot) this.attachShadow({ mode: 'open' }).innerHTML = '<ha-card>gap</ha-card>'; }
              });
              window.loadCardHelpers = async () => ({
                createCardElement: (cfg) => { const el = document.createElement(cfg.tag || 'stub-card'); el.setConfig(cfg); return el; },
              });
            }"""
        )
        FROST = "background: rgba(20, 22, 26, 0.35); border-radius: 6px;"
        panels = [
            {"name": "coffee", "card": {"type": "x", "tag": "t-stack", "cards": [{"tag": "gap-card"}, {"tag": "t-leaf"}]}},
            {"name": "media", "card": {"type": "x", "tag": "t-stack", "cards": [{"tag": "t-stackin", "cards": [{"tag": "t-leaf"}, {"tag": "t-leaf"}]}]}},
            {"name": "late", "card": {"type": "x", "tag": "t-stack", "late": True, "cards": [{"tag": "t-leaf"}]}},
            {"name": "wrapped", "card": {"type": "x", "tag": "t-stackin", "transparent": True, "cards": [{"tag": "t-leaf"}]}},
            {"name": "clear", "card": {"type": "x", "tag": "t-stack", "cards": [{"tag": "gap-card"}, {"tag": "t-clear"}]}},
            {"name": "off", "style": "none", "card": {"type": "x", "tag": "t-leaf"}},
            {"name": "own", "style": "border-radius: 20px;", "card": {"type": "x", "tag": "t-leaf"}},
            {"name": "strong", "style": "background: rgb(0, 0, 200);", "card": {"type": "x", "tag": "t-leaf"}},
        ]
        probe = """async (name) => {
          await window.cmd({ show: name });
          await new Promise((r) => setTimeout(r, 700));
          const card = document.querySelector('pop-in-card');
          const out = [];
          const walk = (root) => {
            for (const el of root.querySelectorAll('*')) {
              if (el.localName === 'ha-card') {
                const cs = getComputedStyle(el);
                const owner = el.getRootNode().host;
                out.push({ owner: owner ? owner.localName : '?', bg: cs.backgroundColor, radius: cs.borderTopLeftRadius, marked: el.hasAttribute('data-pop-in-panel-style') });
              }
              if (el.shadowRoot) walk(el.shadowRoot);
            }
          };
          const wrap = card.shadowRoot.querySelector('.panel[data-panel="' + name + '"]');
          walk(wrap);
          return out;
        }"""
        make({"panels": panels, "panel_style": FROST, "slide": 0})
        FR = "rgba(20, 22, 26, 0.35)"
        r = js(probe, "coffee")
        check("a stack with a gap card: the card after the gap gets the style, the gap card does not",
              [x["owner"] for x in r] == ["gap-card", "t-leaf"] and r[0]["bg"] != FR and r[1]["bg"] == FR and r[1]["radius"] == "6px", r)
        r = js(probe, "media")
        stylers = [x for x in r if x["bg"] == FR]
        check("a stack-in-card is styled once and the cards inside it are left alone",
              len(r) == 3 and r[0]["owner"] == "t-stackin" and r[0]["bg"] == FR and all(x["bg"] != FR for x in r[1:]), r)
        r = js(probe, "late")
        check("a card that renders late still gets the style", len(r) == 1 and r[0]["bg"] == FR, r)
        r = js(probe, "wrapped")
        check("a transparent wrapper is passed through and the card inside gets the style",
              len(r) == 2 and r[0]["bg"] != FR and r[1]["bg"] == FR, r)
        r = js(probe, "clear")
        check("a card that paints nothing and sets its own background: the style still wins (not the gap card)",
              [x["owner"] for x in r] == ["gap-card", "t-clear"] and r[0]["bg"] != FR and r[1]["bg"] == FR and r[1]["marked"], r)
        r = js(probe, "off")
        check("a panel with style none gets nothing", len(r) == 1 and r[0]["bg"] != FR and not r[0]["marked"], r)
        r = js(probe, "own")
        check("a panel's own style replaces the card's", len(r) == 1 and r[0]["radius"] == "20px" and r[0]["bg"] != FR, r)
        # card_mod: an unlayered rule in the same root wins where they conflict; both apply where they do not
        r = js(
            """async () => {
              await window.cmd({ show: 'coffee' });
              await new Promise((r) => setTimeout(r, 500));
              const card = document.querySelector('pop-in-card');
              const stack = card.shadowRoot.querySelector('.panel[data-panel="coffee"] t-stack');
              const leaf = stack.shadowRoot.querySelector('t-leaf');
              const st = document.createElement('style');
              st.textContent = 'ha-card { background: rgb(200, 0, 0); margin-left: 33px; }';
              leaf.shadowRoot.appendChild(st);
              const cs = getComputedStyle(leaf.shadowRoot.querySelector('ha-card'));
              return { bg: cs.backgroundColor, margin: cs.marginLeft, radius: cs.borderTopLeftRadius };
            }"""
        )
        check("card_mod wins where it conflicts and the panel style still applies elsewhere",
              r["bg"] == "rgb(200, 0, 0)" and r["margin"] == "33px" and r["radius"] == "6px", r)
        r = js(
            """async () => {
              await window.cmd({ show: 'strong' });
              await new Promise((r) => setTimeout(r, 500));
              const card = document.querySelector('pop-in-card');
              const leaf = card.shadowRoot.querySelector('.panel[data-panel="strong"] t-leaf');
              const before = getComputedStyle(leaf.shadowRoot.querySelector('ha-card')).backgroundColor;
              const st = document.createElement('style');
              st.textContent = 'ha-card { background: rgb(200, 0, 0); }';
              leaf.shadowRoot.appendChild(st);
              return { before, after: getComputedStyle(leaf.shadowRoot.querySelector('ha-card')).backgroundColor };
            }"""
        )
        check("card_mod wins over the panel style", r["before"] == "rgb(0, 0, 200)" and r["after"] == "rgb(200, 0, 0)", r)
        # a card that rebuilds its shadow root loses the style and gets it back
        r = js(
            """async () => {
              await window.cmd({ show: 'late' });
              await new Promise((r) => setTimeout(r, 500));
              const card = document.querySelector('pop-in-card');
              const stack = card.shadowRoot.querySelector('.panel[data-panel="late"] t-stack');
              const leaf = stack.shadowRoot.querySelector('t-leaf');
              leaf.shadowRoot.innerHTML = '<ha-card>again</ha-card>';
              await new Promise((r) => setTimeout(r, 500));
              return getComputedStyle(leaf.shadowRoot.querySelector('ha-card')).backgroundColor;
            }"""
        )
        check("a card that rebuilds its shadow root gets the style back", r == FR, r)
        make({"panels": [{"name": "bare", "card": {"type": "x", "tag": "t-leaf"}}], "panel_style": "background: rgb(5, 6, 7);\n--fc-x: transparent;\nborder-radius: 11px;", "slide": 0})
        r = js(probe, "bare")
        check("a style written as bare declarations applies to the card", len(r) == 1 and r[0]["bg"] == "rgb(5, 6, 7)" and r[0]["radius"] == "11px", r)
        make({"panels": panels, "slide": 0})
        r = js(probe, "coffee")
        check("with no panel_style nothing is added", all(x["bg"] != FR and not x["marked"] for x in r), r)

        # 1d. A panel condition can set the panel's style too.
        def leaf_css(n, prop="marginRight"):
            return js(
                """async ([n, prop]) => {
                  await new Promise((r) => setTimeout(r, 450));
                  const card = document.querySelector('pop-in-card');
                  const leaf = card.shadowRoot.querySelector('.panel[data-panel="' + n + '"] t-leaf');
                  return leaf ? getComputedStyle(leaf.shadowRoot.querySelector('ha-card'))[prop] : null;
                }""",
                [n, prop],
            )

        def styled_panel(extra=None, **kw):
            conds = [{"condition": "screen", "max_width": 500, "options": {"style": "margin-right: 0;"}}]
            return {"name": "img", "card": {"type": "x", "tag": "t-leaf"}, "style": "margin-right: 33px;", "conditions": conds, **(extra or {}), **kw}

        page.set_viewport_size({"width": 800, "height": 600})
        wait(100)
        make({"panels": [styled_panel()], "default": "img", "slide": 0})
        check("a panel style applies where no condition holds", leaf_css("img") == "33px", leaf_css("img"))
        page.set_viewport_size({"width": 450, "height": 600})
        check("the condition's style wins while it holds, live", leaf_css("img") == "0px", leaf_css("img"))
        page.set_viewport_size({"width": 800, "height": 600})
        check("and the panel's style is back when it stops", leaf_css("img") == "33px", leaf_css("img"))
        make({"panels": [styled_panel(None, style=None)], "default": "img", "slide": 0, "panel_style": "margin-right: 21px; border-radius: 9px;"})
        check("the card's panel_style is the base without a panel style", leaf_css("img") == "21px", leaf_css("img"))
        page.set_viewport_size({"width": 450, "height": 600})
        check("a condition adds to panel_style and keeps the other properties", (leaf_css("img"), leaf_css("img", "borderTopLeftRadius")) == ("0px", "9px"), (leaf_css("img"), leaf_css("img", "borderTopLeftRadius")))
        make({"panels": [styled_panel({"conditions": [{"condition": "screen", "max_width": 500, "options": {"style": "none"}}]})], "default": "img", "slide": 0})
        check("style none in a condition takes the panel style away while it holds", leaf_css("img") != "33px", leaf_css("img"))
        page.set_viewport_size({"width": 800, "height": 600})
        check("and it comes back", leaf_css("img") == "33px", leaf_css("img"))
        make({"panels": [styled_panel({"conditions": [{"condition": "screen", "max_width": 500, "options": {"style": None}}]}, style="margin-right: 33px;")], "default": "img", "slide": 0, "panel_style": "margin-right: 5px;"})
        page.set_viewport_size({"width": 450, "height": 600})
        check("null in a condition goes back to the panel's own style", leaf_css("img") == "33px", leaf_css("img"))
        page.set_viewport_size({"width": 800, "height": 600})
        make({"panels": [{"name": "img", "card": {"type": "x", "tag": "t-leaf"}, "conditions": [{"condition": "screen", "max_width": 500, "options": {"style": "margin-right: 7px;"}}]}], "default": "img", "slide": 0})
        check("a condition style on a panel with no style does nothing off-phone", leaf_css("img") != "7px", leaf_css("img"))
        page.set_viewport_size({"width": 450, "height": 600})
        check("and styles the card on a phone", leaf_css("img") == "7px", leaf_css("img"))
        check("a condition with only style leaves the slide side alone", panel_from("img") == "from-right", panel_from("img"))
        page.set_viewport_size({"width": 800, "height": 600})
        wait(100)
        both = {"condition": "screen", "max_width": 500, "options": {"from": "bottom", "style": "margin-right: 0;"}}
        make({"panels": [styled_panel({"conditions": [both]})], "default": "img", "slide": 0})
        check("a condition can set from and style together", panel_from("img") == "from-right" and leaf_css("img") == "33px", (panel_from("img"), leaf_css("img")))
        page.set_viewport_size({"width": 450, "height": 600})
        wait(100)
        make({"panels": [styled_panel({"conditions": [both]})], "default": "img", "slide": 0})
        check("on a phone both apply", panel_from("img") == "from-bottom" and leaf_css("img") == "0px", (panel_from("img"), leaf_css("img")))
        page.set_viewport_size({"width": 800, "height": 600})
        for bad, why in [
            ({"conditions": [{"condition": "screen", "max_width": 500, "options": {"style": "a { color: red; }"}}]}, "braces in a condition style"),
            ({"conditions": [{"condition": "screen", "max_width": 500, "options": {"style": 5}}]}, "a condition style that is not text"),
        ]:
            check("rejects: " + why, err({"panels": [{**PP[0], **bad}]}) != "")
        check("a condition with only style is fine", err({"panels": [styled_panel()]}) == "")

        make({"panels": panels, "panel_style": FROST, "slide": 0})
        js("async () => { await window.cmd({ show: 'coffee' }); await new Promise((r) => setTimeout(r, 400)); }")
        before = js("document.querySelector('pop-in-card').shadowRoot.querySelectorAll('.panel').length")
        make({"panels": panels, "slide": 0})
        r = js(
            """() => {
              let n = 0;
              const walk = (root) => { for (const el of root.querySelectorAll('*')) { if (el.matches && el.matches('style[data-pop-in-panel-style]')) n++; if (el.shadowRoot) walk(el.shadowRoot); } };
              walk(document);
              return n;
            }"""
        )
        check("rebuilding the card without a style leaves no style behind", r == 0, r)
        def refused(cfg):
            try:
                js("(c) => document.createElement('pop-in-card').setConfig(c)", cfg)
                return False
            except Exception:
                return True
        check("a selector or braces in panel_style are refused", refused({"panels": panels, "panel_style": "ha-card { background: red; }"}))
        check("a selector or braces in a panel's style are refused", refused({"panels": [{"name": "a", "style": "ha-card { color: red; }", "card": {"type": "x"}}]}))
        try:
            js("(c) => document.createElement('pop-in-card').setConfig(c)", {"panels": panels, "panel_style": 5})
            bad = False
        except Exception:
            bad = True
        check("panel_style must be text", bad)

        # 16. preload
        PRE = [
            {"name": "base", "card": {"type": "stub", "label": "base"}},
            {"name": "map", "preload": True, "card": {"type": "stub", "label": "map"}},
            {"name": "water", "card": {"type": "stub", "label": "water"}},
        ]
        make({"panels": PRE, "default": "base", "slide": 120})
        page.wait_for_timeout(700)
        r = js(
            f"""(() => {{
              const m = {sr}.querySelector('.panel[data-panel="map"]');
              if (!m) return null;
              const cs = getComputedStyle(m);
              const b = m.getBoundingClientRect();
              return {{ pre: m.classList.contains('pre'), off: m.classList.contains('off'), vis: cs.visibility, pe: cs.pointerEvents, card: !!m.firstElementChild, h: Math.round(b.height), water: !!{sr}.querySelector('.panel[data-panel="water"]') }};
            }})()"""
        )
        check("a preloaded panel is built at load, hidden, off to the side and inert", r is not None and r["pre"] and r["off"] and r["vis"] == "hidden" and r["pe"] == "none" and r["card"], r)
        check("it is laid out at its real size while hidden (so maps and graphs draw)", r is not None and r["h"] > 50, r)
        # The off-screen position comes from the panel's own from- class, so a preloaded panel needs it too.
        def pre_tf(config, name="map"):
            make(config)
            page.wait_for_timeout(700)
            return js(
                f"""(() => {{
                  const m = {sr}.querySelector('.panel[data-panel="{name}"]');
                  return m ? {{ cls: m.className, tf: getComputedStyle(m).transform }} : null;
                }})()"""
            )

        q = pre_tf({"panels": PRE, "default": "base", "slide": 120})
        check("a preloaded panel waits off to the right (it has its from class and a transform)", q is not None and "from-right" in q["cls"] and q["tf"] not in ("none", ""), q)
        q = pre_tf({"panels": [PRE[0], {**PRE[1], "from": "left"}, PRE[2]], "default": "base", "slide": 120})
        check("a preloaded panel with its own from waits on that side", q is not None and "from-left" in q["cls"] and q["tf"].startswith("matrix(1, 0, 0, 1, -"), q)
        q = pre_tf({"panels": PRE, "default": "base", "from": "bottom", "slide": 120})
        check("a preloaded panel follows the card's from", q is not None and "from-bottom" in q["cls"] and q["tf"] not in ("none", ""), q)
        make({"panels": PRE, "default": "base", "slide": 120})
        page.wait_for_timeout(700)
        check("a panel without preload is not built until it is shown", r is not None and not r["water"], r)
        js(f"window.__preCard = {sr}.querySelector('.panel[data-panel=\"map\"]').firstElementChild")
        js("(() => window.cmd({ show: 'map' }))()")
        page.wait_for_timeout(300)
        r = js(
            f"""(() => {{
              const m = {sr}.querySelector('.panel[data-panel="map"]');
              return {{ same: m.firstElementChild === window.__preCard, pre: m.classList.contains('pre'), off: m.classList.contains('off'), vis: getComputedStyle(m).visibility }};
            }})()"""
        )
        check("showing it reveals the card that was already built (no new card)", r["same"] and not r["pre"] and not r["off"] and r["vis"] == "visible", r)
        js("(() => window.cmd({ hide: 'map' }))()")
        page.wait_for_timeout(400)
        r = js(
            f"""(() => {{
              const m = {sr}.querySelector('.panel[data-panel="map"]');
              return m ? {{ pre: m.classList.contains('pre'), off: m.classList.contains('off'), same: m.firstElementChild === window.__preCard }} : null;
            }})()"""
        )
        check("hiding a preloaded panel keeps it built, hidden again", r is not None and r["pre"] and r["off"] and r["same"], r)
        js("(() => window.cmd({ show: 'water' }))()")
        page.wait_for_timeout(300)
        js("(() => window.cmd({ hide: 'water' }))()")
        page.wait_for_timeout(400)
        check("a normal panel is still removed after it leaves", js(f"!{sr}.querySelector('.panel[data-panel=\"water\"]')"))
        # asked for before the preload has built it
        make({"panels": PRE, "default": "base", "slide": 120})
        js("(() => window.cmd({ show: 'map' }))()")
        page.wait_for_timeout(500)
        r = js(f"(() => {{ const m = {sr}.querySelector('.panel[data-panel=\"map\"]'); return m ? [m.classList.contains('off'), m.classList.contains('pre'), !!m.firstElementChild, {sr}.querySelectorAll('.panel[data-panel=\"map\"]').length] : null; }})()")
        check("a command that comes before the preload finishes still shows the panel", r == [False, False, True, 1], r)
        # the default panel and previews ignore preload
        make({"panels": [{"name": "base", "preload": True, "card": {"type": "stub", "label": "base"}}], "default": "base", "slide": 120})
        page.wait_for_timeout(500)
        check("preload on the default panel changes nothing", js(f"{sr}.querySelectorAll('.panel').length") == 1 and js(f"{sr}.querySelector('.panel').classList.contains('pre')") is False)
        r = js(
            """(() => {
              const out = {};
              const ed = document.createElement('pop-in-card-editor');
              document.body.appendChild(ed);
              const events = [];
              ed.addEventListener('config-changed', e => events.push(e.detail.config));
              ed.setConfig({panels: [{name: 'a', preload: true, card: {type: 'x'}}, {name: 'b', card: {type: 'y'}}]});
              const pf = () => ed.shadowRoot.querySelector('.panelform');
              out.a = pf().data.preload;
              out.schema = JSON.stringify(pf().schema).includes('"preload"');
              ed.shadowRoot.querySelector('.tab:nth-child(2)').click();
              out.b = pf().data.preload;
              pf().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...pf().data, preload: true}}}));
              out.set = events[events.length - 1].panels[1].preload;
              pf().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...pf().data, preload: false}}}));
              out.cleared = 'preload' in events[events.length - 1].panels[1];
              ed.remove();
              return out;
            })()"""
        )
        check("the editor shows and saves the preload switch (omitted when off)", r["a"] is True and r["schema"] and r["b"] is False and r["set"] is True and r["cleared"] is False, r)

        # 22. trigger timeout, stale triggers, events
        def ago(entity, value, ms):
            js("([e, v, m]) => window.setStateAgo(e, v, m)", [entity, value, ms])

        def clean():
            js("() => { window.states['binary_sensor.bell'] = {state: 'off', attributes: {}}; window.states['event.ring'] = {state: 'unknown', attributes: {}}; }")

        tt = [
            {"name": "base", "card": {"type": "stub", "label": "base"}},
            {"name": "bell", "timeout": 0.5, "hold": 5, "card": {"type": "stub", "label": "bell"}, "trigger": {"entity": "binary_sensor.bell"}},
        ]
        make({"panels": tt, "default": "base"})
        state("binary_sensor.bell", "off")
        wait()
        state("binary_sensor.bell", "on")
        check("timeout: a trigger panel shows", names() == ["base", "bell"], names())
        wait(700)
        check("timeout: it hides after the timeout while the trigger stays on", names() == ["base"], names())
        wait(400)
        check("timeout: it stays hidden", names() == ["base"], names())
        state("binary_sensor.bell", "off")
        wait(300)
        check("timeout: clearing the trigger afterwards does not start the hold", names() == ["base"], names())
        state("binary_sensor.bell", "on")
        check("timeout: it shows again the next time the trigger turns on", names() == ["base", "bell"], names())
        # stale on wake
        clean()
        make({"panels": tt, "default": "base"})
        ago("binary_sensor.bell", "on", 20000)
        check("stale: a trigger that began long ago is not shown (the screen was asleep)", names() == ["base"], names())
        clean()
        make({"panels": tt, "default": "base"})
        ago("binary_sensor.bell", "on", 200)
        check("stale: a recent trigger is shown", names() == ["base", "bell"], names())
        wait(500)
        check("stale: and runs out when its time from the start is up", names() == ["base"], names())
        # a hold that ended while asleep
        hh = [
            {"name": "base", "card": {"type": "stub", "label": "base"}},
            {"name": "bell", "hold": 30, "card": {"type": "stub", "label": "bell"}, "trigger": {"entity": "binary_sensor.bell"}},
        ]
        clean()
        make({"panels": hh, "default": "base"})
        ago("binary_sensor.bell", "on", 100)
        check("hold: shown while on", names() == ["base", "bell"], names())
        ago("binary_sensor.bell", "off", 60000)
        wait(300)
        check("hold: a trigger that cleared long ago (while asleep) leaves no hold", names() == ["base"], names())
        ago("binary_sensor.bell", "on", 100)
        ago("binary_sensor.bell", "off", 100)
        check("hold: a trigger that just cleared still holds", names() == ["base", "bell"], names())
        # event entity
        js("() => { window.states['event.ring'] = {state: 'unknown', attributes: {}}; }")
        ev = [
            {"name": "base", "card": {"type": "stub", "label": "base"}},
            {"name": "ring", "timeout": 0.5, "card": {"type": "stub", "label": "ring"}, "trigger": {"entity": "event.ring"}},
        ]
        make({"panels": ev, "default": "base"})
        check("event entity: unknown shows nothing", names() == ["base"], names())
        ago("event.ring", "2026-12-25T15:00:00.000+00:00", 100)
        check("event entity: a recent event shows the panel", names() == ["base", "ring"], names())
        wait(600)
        check("event entity: it hides after the timeout", names() == ["base"], names())
        ago("event.ring", "2026-12-25T15:00:09.000+00:00", 50)
        check("event entity: the next event shows it again", names() == ["base", "ring"], names())
        clean()
        make({"panels": ev, "default": "base"})
        ago("event.ring", "2026-12-25T14:00:00.000+00:00", 600000)
        check("event entity: an old event is not shown on wake", names() == ["base"], names())
        check("event entity: the timeout defaults to 30 seconds", js("(() => { const c = document.createElement('pop-in-card'); c.setConfig({panels: [{name: 'a', card: {type: 'x'}, trigger: {entity: 'event.x'}}]}); return c._config.panels[0].timeout; })()") == 30)
        # HA events
        he = [
            {"name": "base", "card": {"type": "stub", "label": "base"}},
            {"name": "bell", "timeout": 0.5, "card": {"type": "stub", "label": "bell"}, "trigger": {"event": "doorbell", "data": {"room": "front"}}},
        ]
        js("() => { window.evSubs.length = 0; }")
        make({"panels": he, "default": "base"})
        check("events: the card subscribes once per event type", js("window.evSubs.length") == 1 and js("window.evSubs[0].type") == "doorbell", js("window.evSubs.map(s => s.type)"))
        js("() => window.fireEvent('doorbell', {room: 'back'})")
        check("events: data that does not match is ignored", names() == ["base"], names())
        js("() => window.fireEvent('doorbell', {room: 'front', extra: 1})")
        check("events: a matching event shows the panel", names() == ["base", "bell"], names())
        wait(650)
        check("events: it hides after the timeout", names() == ["base"], names())
        js("() => window.fireEvent('doorbell', {room: 'front'})")
        check("events: the next event shows it again", names() == ["base", "bell"], names())
        js("() => { document.getElementById('host').innerHTML = ''; }")
        wait(60)
        check("events: removing the card unsubscribes", all(s["unsubbed"] for s in js("window.evSubs")), js("window.evSubs.map(s => s.unsubbed)"))
        check("events: the timeout defaults to 30 seconds", js("(() => { const c = document.createElement('pop-in-card'); c.setConfig({panels: [{name: 'a', card: {type: 'x'}, trigger: {event: 'x'}}]}); return c._config.panels[0].timeout; })()") == 30)
        check("a trigger cannot have both an entity and an event", err({"panels": [{"name": "a", "card": {"type": "x"}, "trigger": {"entity": "a.b", "event": "x"}}]}) != "")
        check("a trigger with neither is rejected", err({"panels": [{"name": "a", "card": {"type": "x"}, "trigger": {"state": "on"}}]}) != "")

        # 23. editor: event trigger
        r = js(
            """() => {
              const ed = document.createElement('pop-in-card-editor');
              document.body.appendChild(ed);
              const events = [];
              ed.addEventListener('config-changed', e => events.push(e.detail.config));
              ed.setConfig({panels: [{name: 'a', timeout: 20, trigger: {event: 'doorbell', data: {room: 'front'}}, card: {type: 'x'}}]});
              const pf = () => ed.shadowRoot.querySelector('.panelform');
              const out = {};
              out.fields = JSON.parse(JSON.stringify(pf().schema)).find(g => g.title === 'Trigger and timing').schema.map(s => s.name);
              out.data = {event: pf().data.trigger_event, state: pf().data.trigger_state};
              pf().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...pf().data, priority: 3}}}));
              out.kept = events[events.length - 1].panels[0].trigger;
              pf().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...pf().data, trigger_event: 'other'}}}));
              out.changed = events[events.length - 1].panels[0].trigger;
              pf().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...pf().data, trigger_event: '', trigger_entity: 'binary_sensor.x'}}}));
              out.entity = events[events.length - 1].panels[0].trigger;
              ed.remove();
              return out;
            }"""
        )
        check("editor: the trigger group has an event field", "trigger_event" in r["fields"], r["fields"])
        check("editor: an event trigger shows its event and no state", r["data"] == {"event": "doorbell", "state": ""}, r["data"])
        check("editor: editing another field keeps the event and its data", r["kept"] == {"event": "doorbell", "data": {"room": "front"}}, r["kept"])
        check("editor: a new event drops the old data", r["changed"] == {"event": "other"}, r["changed"])
        check("editor: an entity wins over an event", r["entity"] == {"entity": "binary_sensor.x"}, r["entity"])

        # 24. editor: groups, panel from, conditions, preview
        r = js(
            """() => {
              const ed = document.createElement('pop-in-card-editor');
              document.body.appendChild(ed);
              const events = [];
              ed.addEventListener('config-changed', e => events.push(e.detail.config));
              const base = {type: 'custom:pop-in-card', from: 'right', conditions: [{condition: 'screen', max_width: 767, options: {from: 'bottom', slide: null}}], panels: [{name: 'a', from: 'left', card: {type: 'x'}, conditions: [{condition: 'screen', min_width: 768, options: {from: 'top'}}]}, {name: 'b', card: {type: 'x'}}]};
              ed.setConfig(base);
              const last = () => events[events.length - 1];
              const root = ed.shadowRoot;
              const pf = () => root.querySelector('.panelform');
              const ch = (f, v) => f.dispatchEvent(new CustomEvent('value-changed', {detail: {value: v}}));
              const cf = (id, i) => root.querySelectorAll('#' + id + ' .condbox ha-form')[i];
              const names = (s) => s.flatMap(x => x.schema ? names(x.schema) : [x.name]);
              const out = {};
              const groups = (f) => f.schema.filter(g => g.type === 'expandable').map(g => [g.name, g.flatten === true]);
              out.groups = [groups(root.querySelector('#main')), groups(pf())];
              out.preview = (window.customCards.find(c => c.type === 'pop-in-card') || {}).preview;
              out.fromData = [pf().data.from, names(pf().schema).includes('from')];
              ch(pf(), {...pf().data, from: '__inherit__'});
              out.fromInherit = 'from' in last().panels[0];
              ch(pf(), {...pf().data, from: 'bottom'});
              out.fromSet = last().panels[0].from;
              out.keepsConds = [last().panels[0].conditions, last().conditions];
              out.cardCondData = cf('cardconds', 0).data;
              out.panelCondData = cf('panelconds', 0).data;
              out.cardSchema = names(cf('cardconds', 0).schema);
              out.panelSchema = names(cf('panelconds', 0).schema);
              ch(cf('cardconds', 0), {...cf('cardconds', 0).data, from: '__unset__', close_button: 'false', slide: 500, max_width: '600'});
              out.cardEdit = last().conditions[0];
              ch(cf('cardconds', 0), {...cf('cardconds', 0).data, min_width: '', max_width: '40rem'});
              out.cardEdit2 = last().conditions[0];
              ch(cf('panelconds', 0), {...cf('panelconds', 0).data, from: 'right', style: 'color: red;'});
              out.panelEdit = last().panels[0].conditions[0];
              root.querySelector('#cardconds .addcond').click();
              out.cardAdd = [last().conditions.length, last().conditions[1], root.querySelectorAll('#cardconds .condbox').length];
              root.querySelector('#panelconds .addcond').click();
              out.panelAdd = [last().panels[0].conditions.length, last().panels[1].conditions];
              out.validAdd = (() => { try { document.createElement('pop-in-card').setConfig({...last(), panels: last().panels.map(p => ({...p, card: {type: 'markdown', content: 'x'}}))}); return 'no error'; } catch (e) { return e.message; } })();
              root.querySelectorAll('#cardconds .rmcond')[1].click();
              root.querySelectorAll('#cardconds .rmcond')[0].click();
              out.cardRemoved = ['conditions' in last(), root.querySelectorAll('#cardconds .condbox').length];
              out.panelFormsAfter = root.querySelectorAll('#panelconds .condbox').length;
              root.querySelectorAll('.tab')[1].click();
              out.tabTwo = [root.querySelectorAll('#panelconds .condbox').length, pf().data.from];
              root.querySelector('#panelconds .addcond').click();
              out.tabTwoAdd = last().panels[1].conditions;
              root.querySelectorAll('#panelconds .rmcond')[0].click();
              out.tabTwoRemove = 'conditions' in last().panels[1];
              ed.remove();
              return out;
            }"""
        )
        check("editor: groups are named and flattened", r["groups"] == [[["appearance", True], ["behavior", True], ["card_css", True]], [["panel_css", True], ["trigger", True], ["loading", True]]], r["groups"])
        check("editor: the picker preview is on", r["preview"] is True, r["preview"])
        check("editor: a panel shows its own from", r["fromData"] == ["left", True], r["fromData"])
        check("editor: same as the card removes the panel's from", r["fromInherit"] is False, r["fromInherit"])
        check("editor: a panel from is written", r["fromSet"] == "bottom", r["fromSet"])
        check("editor: conditions survive other edits", r["keepsConds"] == [[{"condition": "screen", "min_width": 768, "options": {"from": "top"}}], [{"condition": "screen", "max_width": 767, "options": {"from": "bottom", "slide": None}}]], r["keepsConds"])
        check("editor: a card condition shows its screen and options", r["cardCondData"]["max_width"] == "767" and r["cardCondData"]["from"] == "bottom" and r["cardCondData"]["close_button"] == "__unset__" and r["cardCondData"]["min_width"] == "", r["cardCondData"])
        check("editor: a panel condition shows its from", r["panelCondData"]["from"] == "top" and r["panelCondData"]["min_width"] == "768", r["panelCondData"])
        check("editor: card condition fields", r["cardSchema"] == ["min_width", "max_width", "media_query", "from", "slide", "close_button", "fill", "command_timeout", "panel_style"], r["cardSchema"])
        check("editor: panel condition fields", r["panelSchema"] == ["min_width", "max_width", "media_query", "from", "style"], r["panelSchema"])
        check("editor: a card condition edit writes numbers, booleans and keeps the rest", r["cardEdit"] == {"condition": "screen", "max_width": 600, "options": {"close_button": False, "slide": 500}}, r["cardEdit"])
        check("editor: a CSS length stays text, an emptied field goes", r["cardEdit2"] == {"condition": "screen", "max_width": "40rem", "options": {"close_button": False, "slide": 500}}, r["cardEdit2"])
        check("editor: a panel condition edit", r["panelEdit"] == {"condition": "screen", "min_width": 768, "options": {"from": "right", "style": "color: red;"}}, r["panelEdit"])
        check("editor: add a card condition", r["cardAdd"] == [2, {"condition": "screen", "max_width": 767, "options": {"from": "bottom"}}, 2], r["cardAdd"])
        check("editor: add a panel condition only to that panel", r["panelAdd"] == [2, None], r["panelAdd"])
        check("editor: an added condition is valid for the card", r["validAdd"] == "no error", r["validAdd"])
        check("editor: removing the last condition removes the key", r["cardRemoved"] == [False, 0], r["cardRemoved"])
        check("editor: panel conditions follow the selected tab", r["tabTwo"] == [0, "__inherit__"] and r["panelFormsAfter"] == 2, [r["tabTwo"], r["panelFormsAfter"]])
        check("editor: adding and removing on the second panel", r["tabTwoAdd"] == [{"condition": "screen", "max_width": 767, "options": {"from": "bottom"}}] and r["tabTwoRemove"] is False, [r["tabTwoAdd"], r["tabTwoRemove"]])

        r = js(
            """() => {
              const ed = document.createElement('pop-in-card-editor');
              document.body.appendChild(ed);
              const events = [];
              ed.addEventListener('config-changed', e => events.push(e.detail.config));
              ed.setConfig({type: 'custom:pop-in-card', conditions: [{condition: 'screen', min_width: null, max_width: '767px', media_query: '(orientation: portrait)', options: {close_button: true, fill: false, slide: 200}}], panels: [{name: 'a', card: {type: 'x'}}]});
              const f = () => ed.shadowRoot.querySelector('#cardconds .condbox ha-form');
              const out = {data: [f().data.close_button, f().data.fill, f().data.slide]};
              f().dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...f().data, slide: 300}}}));
              out.kept = events[events.length - 1].conditions[0];
              ed.remove();
              return out;
            }"""
        )
        check("editor: on and off options show as such", r["data"] == ["true", "false", 200], r["data"])
        check("editor: editing one option keeps the others and the screen fields as written", r["kept"] == {"condition": "screen", "min_width": None, "max_width": "767px", "media_query": "(orientation: portrait)", "options": {"close_button": True, "fill": False, "slide": 300}}, r["kept"])

        browser.close()
    server.shutdown()
    print()
    if failures:
        print(f"{len(failures)} failed")
        raise SystemExit(1)
    print("all passed")


if __name__ == "__main__":
    run()
