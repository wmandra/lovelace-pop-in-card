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
        make({"panels": [{"name": "a", "timeout": 0.15, "card": {"type": "stub", "label": "a"}}, {"name": "d", "card": {"type": "stub", "label": "d"}}], "default": "d"})
        cmd({"show": "a"})
        check("a timed panel shows", names() == ["d", "a"], names())
        wait(420)
        check("a timed panel closes by itself", names() == ["d"], names())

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

        # 12. Editor.
        make({"panels": PANELS, "default": "climate"})
        js("""() => { window.ed = document.createElement('pop-in-card-editor'); window.fired = []; window.ed.addEventListener('config-changed', e => window.fired.push(e.detail.config)); window.ed.setConfig({ panels: [{ name: 'a', card: { type: 'x' } }] }); document.body.appendChild(window.ed); }""")
        d = js("window.ed._form.data")
        check("editor shows defaults", d["slide"] == 350 and d["from"] == "right" and d["close_button"] is True, d)
        names_ = [s["name"] for s in js("window.ed._form.schema")]
        check("editor offers the options", names_ == ["id", "default", "slide", "from", "close_button", "fill"], names_)
        js("window.ed._form.dispatchEvent(new CustomEvent('value-changed', { detail: { value: { ...window.ed._form.data, from: 'left', slide: 350 } } }))")
        out = js("window.fired[window.fired.length - 1]")
        check("editor saves a changed option and drops defaults", out.get("from") == "left" and "slide" not in out and out["panels"][0]["name"] == "a", out)
        js("window.ed._yaml.dispatchEvent(new CustomEvent('value-changed', { detail: { value: [{ name: 'b', card: { type: 'y' } }], isValid: true } }))")
        out = js("window.fired[window.fired.length - 1]")
        check("editor saves the panels", out["panels"][0]["name"] == "b", out)
        js("window.ed._yaml.dispatchEvent(new CustomEvent('value-changed', { detail: { value: { a: 1 }, isValid: true } }))")
        check("editor rejects panels that are not a list", "list" in js("window.ed.shadowRoot.querySelector('#panels-error').textContent"))
        d = js("window.ed._form.schema.find(s => s.name === 'default').selector.select.options.map(o => o.value)")
        check("the default choices are the panel names", d == ["b"], d)
        js("() => { window.ed.remove(); }")

        browser.close()
    server.shutdown()
    print()
    if failures:
        print(f"{len(failures)} failed")
        raise SystemExit(1)
    print("all passed")


if __name__ == "__main__":
    run()
