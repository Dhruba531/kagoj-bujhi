"""Checks the page itself in Chrome, at phone size, with stand-in replies: the Back button, questions,
the microphone, a lost connection, PDFs, and the video. Needs Google Chrome, but no key and no credits.
uv run --with playwright python -m scripts.check_page"""

import io
import os
import threading
import time

import uvicorn
from PIL import Image
from playwright.sync_api import sync_playwright

from app import main, sarvam
from tests import fake_sarvam

PORT = 8019
URL = f"http://localhost:{PORT}/"
SLOW = "ধীরে বলুন, কত টাকা?"
NET = "ইন্টারনেট সংযোগ দেখে আবার চেষ্টা করুন।"
results, errors = [], []


def answer(lines, question, days=()):
    time.sleep(5 if question == SLOW else 0)
    return {"found": True, "answer": "আপনাকে মিরপুর শাখায় যেতে হবে।", "lines": [4]}


def serve() -> None:
    for name, fake in {**fake_sarvam.FAKES, "answer_from_paper": answer}.items():
        setattr(sarvam, name, fake)
    main.PER_MINUTE = main.DAILY_CAP = 10**6  # all of this comes from one visitor
    server = uvicorn.Server(uvicorn.Config(main.app, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)


def check(name: str, got, want=True) -> None:
    results.append(got == want)
    print(f"ok   {name}" if got == want else f"BAD  {name}: got {got!r}, wanted {want!r}")


def questions_and_back(page, paper) -> None:
    screen = lambda pg: pg.evaluate("document.body.dataset.screen")
    pg = page()
    paper(pg)
    pg.go_back()
    pg.wait_for_selector("body[data-screen=home]")
    check("Back closes the paper and stays in the app", (pg.url, pg.evaluate("paper")), (URL, None))
    for n in (0, 1):
        paper(pg, n)
        pg.locator("#again").tap()
        pg.wait_for_selector("body[data-screen=home]")
    pg.reload()
    paper(pg)
    pg.go_back()
    pg.wait_for_timeout(200)
    check("Back still works after two more papers and a reload", (pg.url, screen(pg)), (URL, "home"))

    paper(pg)
    pg.fill("#typed", SLOW)
    pg.locator("#send").tap()
    pg.wait_for_timeout(200)
    asked = time.time()
    pg.locator("#again").tap()
    pg.wait_for_selector("body[data-screen=home]")
    paper(pg, 1)
    pg.locator("#chips button").first.tap()
    pg.wait_for_selector("#chat .a .say", timeout=3000)
    check("a new paper takes a question while the old one's answer is on its way", pg.locator("#chat > *").count(), 2)
    pg.fill("#typed", SLOW)
    pg.locator("#send").tap()
    pg.wait_for_timeout(max(0, 5400 - (time.time() - asked) * 1000))
    check("and the old answer doesn't get in", (pg.evaluate("asking"), pg.locator("#chat > *").count()), (True, 4))


def microphone_and_network(page, paper) -> None:
    pg = page()
    paper(pg)
    sent = []
    pg.on("request", lambda r: sent.append(r.url.rsplit("/", 1)[1]))
    pg.locator("#mic").tap()
    pg.wait_for_selector("#mic.on")
    pg.locator("#chips button").first.tap()
    pg.wait_for_selector("#chat .a .say")
    pg.wait_for_timeout(300)
    check("tapping something else drops the recording", (sent.count("hear"), pg.locator("#mic.on").count()), (0, 0))
    pg.locator("#mic").tap()
    pg.wait_for_selector("#mic.on")
    pg.wait_for_timeout(300)
    pg.locator("#mic").tap()
    pg.wait_for_function("document.querySelectorAll('#chat .a .say').length === 2")
    check("tapping the microphone again asks the question", sent.count("hear"), 1)

    pg.route("**/api/ask", lambda r: r.abort())
    pg.fill("#typed", "কত টাকা লাগবে?")
    pg.locator("#send").tap()
    pg.wait_for_function(f"document.querySelector('#chat').lastChild.textContent === '{NET}'")
    check("a lost connection says so in Bangla and keeps the question", pg.input_value("#typed"), "কত টাকা লাগবে?")
    pg.route("**/samples/bank_notice_en.jpg", lambda r: r.abort())
    pg.locator("#again").tap()
    pg.wait_for_selector("body[data-screen=home]")
    pg.locator("#samples button").first.tap()
    pg.wait_for_selector("body[data-screen=problem]")
    check("a sample that doesn't download", pg.locator("#problem-text").inner_text(), NET)
    pg.unroute("**/samples/bank_notice_en.jpg")
    pg.locator("#retry").tap()
    pg.wait_for_selector("body[data-screen=result]")
    check("no sideways scroll", pg.evaluate("document.documentElement.scrollWidth <= innerWidth"))


def pdfs(page, paper) -> None:
    def give(pg, colour: str, pages: int = 2) -> None:
        first, *rest = [Image.new("RGB", (1440, 2006), colour) for _ in range(pages)]
        out = io.BytesIO()
        first.save(out, "PDF", save_all=True, append_images=rest)
        pg.set_input_files("#gallery", {"name": "a.pdf", "mimeType": "application/pdf", "buffer": out.getvalue()})

    done = lambda pg: pg.wait_for_function("['result', 'problem'].includes(document.body.dataset.screen)")
    pictures = lambda pg: pg.evaluate("""() => [...document.querySelectorAll("#paper .page")].map((page) => {
        const img = page.querySelector("img"), ctx = Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d");
        if (!img) return "none";
        ctx.drawImage(img, 0, 0, 1, 1);
        const [red, , blue] = ctx.getImageData(0, 0, 1, 1).data;
        return red > blue ? "red" : "blue";
    })""")
    # The nth picture to load is slow, or fails, as on a phone that runs out of memory.
    pictures_that = lambda pg, first, last, what: pg.evaluate(f"""() => {{
        const real = Image.prototype.decode;
        let n = 0;
        Image.prototype.decode = async function () {{ if (++n >= {first} && n <= {last}) {what}; return real.call(this); }};
    }}""")

    pg = page()
    pictures_that(pg, 1, 1, "throw new Error('decode')")
    give(pg, "blue")
    done(pg)
    check("a page that can't be drawn doesn't lose the explanation", (pg.evaluate("document.body.dataset.screen"), sorted(pictures(pg))), ("result", ["blue", "none"]))
    pg.locator("#film").tap()
    pg.wait_for_selector("#video video")
    check("and its video can still be made", pg.locator("#video video").count(), 1)

    pg = page()
    pictures_that(pg, 1, 2, "await new Promise((done) => setTimeout(done, 1200))")
    with pg.expect_response("**/api/read"):
        give(pg, "red")
    pg.wait_for_timeout(100)
    pg.go_back()
    pg.wait_for_selector("body[data-screen=home]")
    give(pg, "blue")
    done(pg)
    pg.wait_for_timeout(1500)
    check("pages of a closed paper don't get onto the next one", pictures(pg), ["blue", "blue"])

    pg = page()
    pg.route("**/api/read", lambda r: r.fulfill(json={**r.fetch().json(), "cut": 2}))
    give(pg, "blue")
    done(pg)
    check("a PDF that is too long says from which page, on screen and aloud",
          pg.evaluate("[document.querySelector('.unclear').textContent, story.at(-1).text].map((t) => t.includes('২ নম্বর পাতা থেকে'))"), [True, True])


def video(page, paper) -> None:
    button = lambda pg: (pg.locator("#film span").inner_text(), pg.locator("#film").is_enabled(), pg.locator("#video video").count())
    pg = page()
    paper(pg)
    pg.evaluate("stopSound(); voices.clear()")
    pg.route("**/api/speak", lambda r: r.abort())
    pg.locator("#film").tap()
    pg.wait_for_function("document.querySelector('.hint').textContent.includes('ভিডিওটা')")
    check("no sound: it says so, and the button comes back", button(pg), ("ভিডিও বানান", True, 0))
    pg.unroute("**/api/speak")
    pg.locator("#film").tap()
    pg.wait_for_selector("#video video")
    about = pg.evaluate("""async () => {
        const v = document.querySelector("#video video"), sounds = new OfflineAudioContext(1, 1, 48000);
        if (!v.duration) await new Promise((done) => { v.onloadedmetadata = done; });
        const sound = await sounds.decodeAudioData(await (await fetch(v.src)).arrayBuffer());
        const starts = sound.getChannelData(0).findIndex((x) => Math.abs(x) > 0.02) / 48000;
        return [v.videoWidth, v.videoHeight, Math.abs(v.duration - sound.duration) < 0.1, starts > 1.5 && starts < 1.9];
    }""")
    check("the video is 720 by 1280, and the voice starts with the first sentence", about, [720, 1280, True, True])
    pg.evaluate("document.querySelector('#video video').play()")
    pg.locator("#play").tap()
    pg.wait_for_function("!audio.paused")
    check("reading aloud pauses the video", pg.evaluate("document.querySelector('#video video').paused"))
    pg.locator("#film").tap()
    pg.wait_for_function("document.querySelector('#film span').textContent.includes('%')")
    pg.locator("#again").tap()
    pg.wait_for_selector("body[data-screen=home]")
    paper(pg, 1)
    pg.wait_for_timeout(1500)
    check("a new paper doesn't get the old one's video", button(pg), ("ভিডিও বানান", True, 0))
    pg = page("delete window.AudioEncoder")
    paper(pg)
    pg.wait_for_timeout(300)
    check("no button in a browser that can't make one", pg.locator("#film").is_hidden())


def run(checks, chrome) -> None:
    context = chrome.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, permissions=["microphone"])
    context.set_default_timeout(15000)

    def page(before: str = ""):
        pg = context.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        if before:
            pg.add_init_script(before)
        pg.goto(URL)
        return pg

    def paper(pg, n: int = 0) -> None:
        pg.locator("#samples button").nth(n).tap()
        pg.wait_for_selector("body[data-screen=result]")

    checks(page, paper)
    context.close()


if __name__ == "__main__":
    serve()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=[
            "--autoplay-policy=no-user-gesture-required", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
        for part in (questions_and_back, microphone_and_network, pdfs, video):
            run(part, browser)
        browser.close()
    check("no errors on the page", errors, [])
    print(f"{sum(results)} of {len(results)} ok", flush=True)
    os._exit(not all(results))  # the server's thread would keep it running
