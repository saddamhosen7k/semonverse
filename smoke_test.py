"""SemonVerse UI smoke test.

Setup:
    python -m pip install playwright
    python -m playwright install chromium

Run from the repository root:
    python smoke_test.py

The test opens the local index.html file; no web server is required.
"""
from pathlib import Path
import sys

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
INDEX_FILE = ROOT / "index.html"

if not INDEX_FILE.is_file():
    print(f"FAIL index.html not found beside smoke_test.py: {INDEX_FILE}")
    sys.exit(1)

URL = INDEX_FILE.as_uri()
failed = []


def check(name, ok, note=""):
    print(("PASS" if ok else "FAIL"), name, note)
    if not ok:
        failed.append(name)


with sync_playwright() as p:
    browser = p.chromium.launch()
    try:
        for width in (1280, 390):
            for mode in ("episode", "viral"):
                tag = f"[{mode} {width}px]"
                page = browser.new_page(viewport={"width": width, "height": 900})
                errors = []

                page.on("pageerror", lambda error: errors.append(str(error)))
                page.on("dialog", lambda dialog: dialog.accept())

                # Stub clipboard so the test works consistently with file:// URLs
                # and does not depend on browser clipboard permissions.
                page.add_init_script("""
                    window.__smokeClipboard = [];
                    try {
                        Object.defineProperty(navigator, 'clipboard', {
                            configurable: true,
                            value: {
                                writeText: async text => {
                                    window.__smokeClipboard.push(String(text));
                                },
                                readText: async () => ''
                            }
                        });
                    } catch (error) {
                        window.__smokeClipboardSetupError = String(error);
                    }
                """)

                try:
                    page.goto(URL, wait_until="load")
                    page.locator("#episodeSelect").wait_for(state="visible")

                    # Regression test: command instructions may mention COMPLETE STORY
                    # and EXACT DIALOGUE before the real story section. Only exact
                    # section headings may delimit the approved narrative.
                    trace = page.evaluate("""
                        () => {
                            const hooks = window.__semonVerseTestHooks;
                            const excerpt = "রাতের পরিবেশ। গাবু দাদার পুরোনো আর্কাইভে ফকির মির্জা একটি বড় কাগজের বাক্স সাজিয়ে রেখেছে।";
                            const story = [
                                "SEMONVERSE MASTER COMMAND",
                                "COMPLETE STORY GENERATION — REQUIRED BEFORE SCENE BREAKDOWN:",
                                "EXACT DIALOGUE (keep every approved line unchanged)",
                                "STORY TITLE: Regression Test",
                                "COMPLETE STORY",
                                excerpt,
                                "EXACT DIALOGUE",
                                "FOKIR MIRZA: শুভ নববর্ষ!"
                            ].join(String.fromCharCode(10));
                            const audit = hooks.storyBreakdownAudit(story, [
                                { sourceStoryBeats: excerpt, dialogue: "" }
                            ]);
                            const extracted = hooks.extractCompleteStoryEvidence(story).text;
                            const sourcePack = hooks.storyTracePromptSource(story);
                            const wrongStoryAudit = hooks.storyBreakdownAudit(story, [
                                { sourceStoryBeats: "অন্য একটি সম্পূর্ণ আলাদা গল্পের ঘটনা এখানে ঘটেছে।", dialogue: "" }
                            ]);
                            return {
                                ready: audit.ready,
                                error: audit.error,
                                excerptFound: extracted.includes(excerpt),
                                falseHeadingExcluded: !extracted.includes("COMPLETE STORY GENERATION"),
                                sourceIsolated: sourcePack.text === excerpt && !sourcePack.text.includes("Regression Test"),
                                wrongStoryRejected: !wrongStoryAudit.ready
                            };
                        }
                    """)
                    check(
                        tag + " BUILD story trace ignores command headings",
                        trace["ready"] and trace["excerptFound"] and trace["falseHeadingExcluded"],
                        trace.get("error", ""),
                    )
                    check(
                        tag + " breakdown source is isolated from metadata",
                        trace["sourceIsolated"],
                        "SOURCE STORY BEATS must receive only the extracted COMPLETE STORY narrative.",
                    )
                    check(
                        tag + " wrong-story excerpts are rejected",
                        trace["wrongStoryRejected"],
                        "A scene excerpt from another story must never pass BUILD trace validation.",
                    )
                    page.select_option("#episodeSelect", "mode:" + mode)

                    # Selecting a mode creates its first project automatically.
                    # Click the visible New button as a separate creation smoke check.
                    page.locator("#addEpisode").click()
                    page.locator("#storyView").wait_for(state="visible")
                    check(tag + " new project", page.is_visible("#storyView"))

                    # Use the stable DOM id. The button's aria-label is
                    # "Copy starter command", not its visible text "COPY STARTER".
                    page.locator("#copyStarter").click()
                    page.wait_for_function(
                        "() => Array.isArray(window.__smokeClipboard) && window.__smokeClipboard.length > 0",
                        timeout=5000,
                    )
                    text = page.evaluate(
                        "window.__smokeClipboard[window.__smokeClipboard.length - 1] || ''"
                    )
                    check(
                        tag + " starter has dialogue engine",
                        "DIALOGUE PERFORMANCE ENGINE" in text,
                        f"({len(text)} chars: {text[:60]!r})",
                    )

                    page.locator("#scenesTab").click()
                    page.locator("#storyTab").click()
                    check(tag + " tabs", page.is_visible("#storyView"))
                    check(
                        tag + " no horizontal overflow",
                        not page.evaluate(
                            "document.documentElement.scrollWidth > document.documentElement.clientWidth"
                        ),
                    )

                    page.reload(wait_until="load")
                    page.wait_for_timeout(300)
                    check(tag + " no page errors", not errors, str(errors) if errors else "")
                except PlaywrightTimeoutError as error:
                    check(tag + " browser interaction", False, f"Timed out: {error}")
                except Exception as error:
                    check(tag + " browser interaction", False, f"{type(error).__name__}: {error}")
                finally:
                    page.close()
    finally:
        browser.close()

print("\nFAILED:" if failed else "\nALL PASSED", ", ".join(failed))
sys.exit(1 if failed else 0)
