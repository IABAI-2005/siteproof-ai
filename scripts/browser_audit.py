"""Real-browser Chrome CDP end-to-end audit for SiteProof AI.

Phase 1 audits the live running app (<= 3 live Gemini calls total).
Phase 2 spins up a temporary mock-LLM FastAPI + Streamlit pair (0 live Gemini calls)
to walk every single branch, role, Arabic RTL reload, narrow laptop layout, PDF/MD export,
role enforcement (403), and zero-match case in real headless Chrome.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import zlib

import httpx
import websockets

CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PYTHON_EXE = r"C:\Python315\python.exe"
REPO_ROOT = Path(r"D:\Agents")
SCREENSHOT_DIR = REPO_ROOT / "screenshots"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Banned raw strings that must NEVER appear in visible rendered text on screen.
BANNED_VISIBLE_TOKENS = (
    "NEEDS_INFO",
    "UNDER_REVIEW",
    "PM_APPROVAL",
    "AWAITING_CLIENT",
    "SITE_ENGINEER",
    "OVERRIDE_AND_DRAFT",
    "APPROVE_TO_PM",
    "RETURN_TO_ENGINEER",
    "written_instruction",
    "inspection_record",
    "measurement_sheet",
    "requester_identity",
    "boq_quantity",
    '{"scope_label"',
    "Traceback (most recent call last)",
    "AttributeError:",
    "KeyError:",
    "TypeError:",
    "Cairo Office Fit-Out",
)


def make_tiny_png() -> bytes:
    """Create a valid 2x2 PNG image in pure Python."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + b"\x20\x80\xc0" * 2 for _ in range(2))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class CDPBrowser:
    def __init__(self, port: int, user_data_dir: Path):
        self.port = port
        self.user_data_dir = user_data_dir
        self.proc: subprocess.Popen | None = None
        self.ws = None
        self._msg_id = 0

    async def start(self) -> None:
        self.proc = subprocess.Popen(
            [
                CHROME_EXE,
                "--headless=new",
                "--disable-gpu",
                "--no-sandbox",
                f"--remote-debugging-port={self.port}",
                f"--user-data-dir={self.user_data_dir}",
                "--window-size=1366,900",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        ws_url = None
        for _ in range(50):
            try:
                resp = httpx.get(f"http://127.0.0.1:{self.port}/json", timeout=2.0)
                pages = [t for t in resp.json() if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
                if pages:
                    ws_url = pages[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            await asyncio.sleep(0.2)
        if not ws_url:
            raise RuntimeError("Chrome CDP failed to start")
        self.ws = await websockets.connect(ws_url, max_size=50 * 1024 * 1024)
        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("DOM.enable")
        await self.send("Emulation.setDeviceMetricsOverride", {
            "width": 1366, "height": 900, "deviceScaleFactor": 1, "mobile": False,
        })

    async def close(self) -> None:
        if self.ws is not None:
            await self.ws.close()
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()

    async def send(self, method: str, params: dict | None = None) -> dict:
        self._msg_id += 1
        cid = self._msg_id
        await self.ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        while True:
            raw = await self.ws.recv()
            msg = json.loads(raw)
            if msg.get("id") == cid:
                if "error" in msg:
                    raise RuntimeError(f"CDP error on {method}: {msg['error']}")
                return msg.get("result", {})

    async def js(self, expr: str):
        res = await self.send("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": True,
        })
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS error: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    async def goto(self, url: str, wait_sec: float = 4.0) -> None:
        await self.send("Page.navigate", {"url": url})
        await self.wait_streamlit_ready(timeout=25.0)
        await asyncio.sleep(wait_sec)

    async def reload(self, wait_sec: float = 3.5) -> None:
        await self.send("Page.reload", {"ignoreCache": False})
        await self.wait_streamlit_ready(timeout=25.0)
        await asyncio.sleep(wait_sec)

    async def wait_streamlit_ready(self, timeout: float = 25.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            ready = await self.js("""
                (() => {
                    const app = document.querySelector('[data-testid="stAppViewContainer"]');
                    if (!app) return false;
                    const txt = (document.body.innerText || '').trim();
                    const running = document.querySelector('[data-testid="stStatusWidget"]');
                    const isRunning = running && /running/i.test(running.innerText || '');
                    return txt.length > 40 && !isRunning;
                })()
            """)
            if ready:
                await asyncio.sleep(0.6)
                return
            await asyncio.sleep(0.3)

    async def set_viewport(self, width: int, height: int) -> None:
        await self.send("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1, "mobile": False,
        })
        await asyncio.sleep(0.5)

    async def screenshot(self, filename: str, full_page: bool = True) -> Path:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        await self.js("""
            (() => {
                window.scrollTo(0, 0);
                for (const sel of ['[data-testid="stAppViewContainer"]', '[data-testid="stMain"]', '.stMain']) {
                    const el = document.querySelector(sel);
                    if (el) el.scrollTop = 0;
                }
            })()
        """)
        await asyncio.sleep(0.25)
        if full_page:
            metrics = await self.js("""
                (() => {
                    const main = document.querySelector('[data-testid="stMain"]') || document.querySelector('[data-testid="stAppViewContainer"]') || document.body;
                    const h = Math.min(Math.max(document.documentElement.scrollHeight, main.scrollHeight, 960), 3400);
                    return {w: window.innerWidth, h: h};
                })()
            """)
            await self.send("Emulation.setDeviceMetricsOverride", {
                "width": metrics["w"], "height": metrics["h"], "deviceScaleFactor": 1, "mobile": False,
            })
            await asyncio.sleep(0.4)
        res = await self.send("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        out = SCREENSHOT_DIR / filename
        out.write_bytes(base64.b64decode(res["data"]))
        if full_page:
            await self.set_viewport(1366, 900)
        return out

    async def get_visible_text(self) -> str:
        return await self.js("document.body.innerText || ''")

    async def get_combobox_values(self) -> list[str]:
        return await self.js("""
            Array.from(document.querySelectorAll('input[role="combobox"]')).map(el => el.value || '')
        """) or []

    async def set_sidebar_number_input(self, value: int) -> bool:
        focused = await self.js("""
            (() => {
                const inp = document.querySelector('[data-testid="stSidebar"] input[type="number"]');
                if (!inp) return false;
                inp.scrollIntoView({block: 'center'});
                inp.focus();
                inp.select();
                return true;
            })()
        """)
        if not focused:
            return False
        await asyncio.sleep(0.15)
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "code": "KeyA", "modifiers": 2})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "a", "code": "KeyA", "modifiers": 2})
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Backspace", "code": "Backspace"})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Backspace", "code": "Backspace"})
        await self.send("Input.insertText", {"text": str(value)})
        await asyncio.sleep(0.2)
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter"})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter"})
        await asyncio.sleep(0.7)
        await self.wait_streamlit_ready(timeout=20.0)
        return True

    async def audit_dom(self, label: str, *, expect_rtl: bool = False, check_narrow: bool = False) -> list[str]:
        issues: list[str] = []
        text = await self.get_visible_text()
        for token in BANNED_VISIBLE_TOKENS:
            if token in text:
                issues.append(f"[{label}] Banned raw token visible: {token!r}")

        # Check confidence bars never show raw floats like 0.92
        conf_vals = await self.js("""
            Array.from(document.querySelectorAll('.sp-conf-pct')).map(el => (el.innerText || '').trim())
        """) or []
        for cv in conf_vals:
            if not re.fullmatch(r"\d{1,3}%", cv):
                issues.append(f"[{label}] Non-percentage confidence value: {cv!r}")

        # Check RTL direction when Arabic active
        if expect_rtl:
            app_dir = await self.js("""
                getComputedStyle(document.querySelector('[data-testid="stAppViewContainer"]')).direction
            """)
            if app_dir != "rtl":
                issues.append(f"[{label}] Expected RTL direction on stAppViewContainer, got {app_dir!r}")

        if check_narrow:
            await self.set_viewport(1024, 768)
            await asyncio.sleep(0.5)
            overflow = await self.js("""
                (() => {
                    const docOverflow = document.documentElement.scrollWidth - window.innerWidth;
                    return {docOverflow, scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth};
                })()
            """)
            if overflow["docOverflow"] > 12:
                issues.append(
                    f"[{label}] Narrow viewport horizontal overflow: scrollWidth={overflow['scrollW']} > innerWidth={overflow['innerW']}"
                )
            await self.set_viewport(1366, 900)
        return issues

    async def click_button_text(self, text_substr: str) -> bool:
        clicked = False
        for _ in range(15):
            clicked = await self.js(f"""
                (() => {{
                    const target = {json.dumps(text_substr)};
                    const buttons = Array.from(document.querySelectorAll('button'));
                    for (const btn of buttons) {{
                        if ((btn.innerText || '').trim().includes(target)) {{
                            btn.scrollIntoView({{block: 'center'}});
                            btn.click();
                            return true;
                        }}
                    }}
                    return false;
                }})()
            """)
            if clicked:
                break
            await asyncio.sleep(0.35)
        if clicked:
            await asyncio.sleep(1.0)
            await self.wait_streamlit_ready(timeout=180.0)
        return bool(clicked)

    async def set_textarea_by_label(self, label_substr: str, value: str) -> bool:
        focused = await self.js(f"""
            (() => {{
                const lbl = {json.dumps(label_substr)};
                const blocks = Array.from(document.querySelectorAll('[data-testid="stTextArea"]'));
                for (const b of blocks) {{
                    if ((b.innerText || '').includes(lbl)) {{
                        const ta = b.querySelector('textarea');
                        if (!ta) continue;
                        ta.scrollIntoView({{block: 'center'}});
                        ta.focus();
                        ta.select();
                        return true;
                    }}
                }}
                return false;
            }})()
        """)
        if not focused:
            return False
        # Wait for the textarea to be ready and select-all via Ctrl+A before replacing
        await asyncio.sleep(0.15)
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "a", "code": "KeyA", "modifiers": 2})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "a", "code": "KeyA", "modifiers": 2})
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Backspace", "code": "Backspace"})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Backspace", "code": "Backspace"})
        await self.send("Input.insertText", {"text": value})
        await asyncio.sleep(0.25)
        # Commit Streamlit text_area by dispatching Tab (blur) and waiting for rerun
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Tab", "code": "Tab"})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Tab", "code": "Tab"})
        await asyncio.sleep(0.8)
        await self.wait_streamlit_ready(timeout=20.0)
        return True

    async def set_textinput_by_label(self, label_substr: str, value: str) -> bool:
        focused = await self.js(f"""
            (() => {{
                const lbl = {json.dumps(label_substr)};
                const blocks = Array.from(document.querySelectorAll('[data-testid="stTextInput"]'));
                for (const b of blocks) {{
                    if ((b.innerText || '').includes(lbl)) {{
                        const inp = b.querySelector('input');
                        if (!inp) continue;
                        inp.scrollIntoView({{block: 'center'}});
                        inp.focus();
                        inp.select();
                        return true;
                    }}
                }}
                return false;
            }})()
        """)
        if not focused:
            return False
        await asyncio.sleep(0.15)
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Backspace", "code": "Backspace"})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Backspace", "code": "Backspace"})
        await self.send("Input.insertText", {"text": value})
        await asyncio.sleep(0.25)
        await self.send("Input.dispatchKeyEvent", {"type": "keyDown", "key": "Enter", "code": "Enter"})
        await self.send("Input.dispatchKeyEvent", {"type": "keyUp", "key": "Enter", "code": "Enter"})
        await asyncio.sleep(0.6)
        await self.wait_streamlit_ready(timeout=20.0)
        return True

    async def click_checkbox_by_label(self, label_substr: str) -> bool:
        pt = await self.js(f"""
            (() => {{
                const lbl = {json.dumps(label_substr)};
                const blocks = Array.from(document.querySelectorAll('[data-testid="stCheckbox"]'));
                for (const b of blocks) {{
                    if ((b.innerText || b.textContent || '').includes(lbl)) {{
                        const target = b.querySelector('label') || b;
                        target.scrollIntoView({{block: 'center'}});
                        const r = target.getBoundingClientRect();
                        return {{x: r.left + 12, y: r.top + r.height / 2}};
                    }}
                }}
                return null;
            }})()
        """)
        if not pt:
            return False
        await asyncio.sleep(0.2)
        await self.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": pt["x"], "y": pt["y"], "button": "left", "clickCount": 1})
        await self.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": pt["x"], "y": pt["y"], "button": "left", "clickCount": 1})
        await asyncio.sleep(0.8)
        await self.wait_streamlit_ready(timeout=20.0)
        return True

    async def upload_file_in_uploader(self, label_substr: str, file_path: Path) -> bool:
        found = False
        for _ in range(15):
            found = await self.js(f"""
                (() => {{
                    const lbl = {json.dumps(label_substr)};
                    const inputs = Array.from(document.querySelectorAll('input[type="file"]'));
                    for (const inp of inputs) {{
                        const box = inp.closest('[data-testid="stElementContainer"]') || inp.closest('[data-testid="stFileUploader"]') || inp.parentElement;
                        const txt = (box && (box.innerText || box.textContent)) || '';
                        if (txt.includes(lbl)) {{
                            inp.setAttribute('data-audit-upload-target', '1');
                            return true;
                        }}
                    }}
                    return false;
                }})()
            """)
            if found:
                break
            await asyncio.sleep(0.4)
        if not found:
            debug = await self.js("""
                ({
                    url: window.location.href,
                    inputs: Array.from(document.querySelectorAll('input[type="file"]')).map(inp => {
                        const box = inp.closest('[data-testid="stElementContainer"]') || inp.parentElement;
                        return (box && (box.innerText || box.textContent) || '').trim().slice(0, 80);
                    }),
                    exceptions: Array.from(document.querySelectorAll('[data-testid="stException"]')).map(e => e.innerText),
                    bodyTail: (document.body.innerText || '').slice(0, 800),
                })
            """)
            raise RuntimeError(f"Uploader {label_substr!r} not found. Debug: {json.dumps(debug, ensure_ascii=False)}")
        doc = await self.send("DOM.getDocument", {"depth": -1, "pierce": True})
        q = await self.send("DOM.querySelector", {
            "nodeId": doc["root"]["nodeId"],
            "selector": 'input[data-audit-upload-target="1"]',
        })
        node_id = q.get("nodeId")
        if not node_id:
            raise RuntimeError(f"CDP querySelector failed for uploader {label_substr!r}")
        await self.send("DOM.setFileInputFiles", {"nodeId": node_id, "files": [str(file_path)]})
        await self.js("""
            (() => {
                const el = document.querySelector('input[data-audit-upload-target="1"]');
                if (el) el.removeAttribute('data-audit-upload-target');
            })()
        """)
        await asyncio.sleep(1.5)
        await self.wait_streamlit_ready(timeout=20.0)
        return True

    async def click_sidebar_radio(self, label_substr: str) -> bool:
        ok = await self.js(f"""
            (() => {{
                const lbl = {json.dumps(label_substr)};
                const sidebar = document.querySelector('[data-testid="stSidebar"]');
                if (!sidebar) return false;
                const labels = Array.from(sidebar.querySelectorAll('[data-testid="stRadio"] label'));
                for (const el of labels) {{
                    if ((el.innerText || '').includes(lbl)) {{
                        el.click();
                        return true;
                    }}
                }}
                return false;
            }})()
        """)
        if ok:
            await asyncio.sleep(1.0)
            await self.wait_streamlit_ready(timeout=20.0)
        return bool(ok)

    async def open_expander(self, title_substr: str) -> bool:
        ok = await self.js(f"""
            (() => {{
                const title = {json.dumps(title_substr)};
                const summaries = Array.from(document.querySelectorAll('[data-testid="stExpander"] summary'));
                for (const s of summaries) {{
                    if ((s.innerText || '').includes(title)) {{
                        const det = s.closest('details');
                        if (det && !det.open) s.click();
                        return true;
                    }}
                }}
                return false;
            }})()
        """)
        if ok:
            await asyncio.sleep(0.5)
        return bool(ok)


def start_mock_backend_and_ui(tmp_dir: Path) -> tuple[subprocess.Popen, subprocess.Popen, int, int]:
    api_port = free_port()
    ui_port = free_port()
    server_script = tmp_dir / "mock_api_server.py"
    server_script.write_text(
        '''
import json
from pathlib import Path
import sys
sys.path.insert(0, r"D:\\Agents")
import uvicorn
from app.api.main import create_app, ensure_seed_project
from app.coordinator.coordinator import CoordinatorService
from app.db.database import connect
from app.db.repository import Repository
from app.domain.enums import EvidenceStatus, InstructionForm, ScopeLabel
from app.domain.models import EvidenceItem, InstructionRecord, ScopeAssessment

class AuditStubInstruction:
    def extract(self, text: str, modality):
        low = text.lower()
        if "طوب" in text or "block" in low:
            return InstructionRecord(
                work="Internal 120 mm cement blockwork partitions",
                requested_quantity=200.0,
                installed_quantity=None,
                boq_quantity=None,
                location="Floor 3",
                deadline=None,
                requester="Unknown",
                form=InstructionForm.WRITTEN,
                field_confidences={
                    "work": 0.94, "requested_quantity": 0.96, "installed_quantity": 0.0,
                    "boq_quantity": 0.0, "location": 0.91, "deadline": 0.0,
                    "requester": 0.0, "form": 0.92,
                },
                missing_fields=["requester", "installed_quantity", "boq_quantity", "deadline"],
            )
        if "pergola" in low or "ev charger" in low or "unlisted" in low:
            return InstructionRecord(
                work="Rooftop wooden pergola and BBQ deck",
                requested_quantity=1.0,
                installed_quantity=1.0,
                boq_quantity=None,
                location="Roof",
                deadline=None,
                requester="Eng. Essam",
                form=InstructionForm.WRITTEN,
                field_confidences={f: 0.95 for f in ("work", "requested_quantity", "installed_quantity", "location", "requester", "form")},
                missing_fields=["boq_quantity", "deadline"],
            )
        return InstructionRecord(
            work="Additional 16A twin power socket points",
            requested_quantity=210.0,
            installed_quantity=195.0,
            boq_quantity=180.0,
            location="Floor 2",
            deadline=None,
            requester="Eng. Tarek",
            form=InstructionForm.WRITTEN,
            field_confidences={
                "work": 0.95, "requested_quantity": 0.96, "installed_quantity": 0.93,
                "boq_quantity": 0.90, "location": 0.94, "deadline": 0.0,
                "requester": 0.92, "form": 0.95,
            },
            missing_fields=["boq_quantity", "deadline"],
        )

class AuditStubScope:
    def assess(self, project_id: str, case_id: str, instruction: InstructionRecord):
        low = (instruction.work or "").lower()
        if "pergola" in low:
            return (
                ScopeAssessment(
                    scope_label=ScopeLabel.INSUFFICIENT_INFO,
                    confidence=0.82,
                    rationale="No contract clause or BOQ line covers a rooftop wooden pergola.",
                    zero_match=True,
                    cited_clause_ids=[],
                    cited_boq_ids=[],
                ),
                [
                    EvidenceItem(evidence_id="requester_identity", case_id=case_id, name="Requester identity", source="instruction", status=EvidenceStatus.PRESENT),
                    EvidenceItem(evidence_id="installed_quantity", case_id=case_id, name="Installed quantity", source="instruction", status=EvidenceStatus.PRESENT),
                    EvidenceItem(evidence_id="photo", case_id=case_id, name="Site photo", source="case intake", status=EvidenceStatus.PRESENT),
                    EvidenceItem(evidence_id="written_instruction", case_id=case_id, name="Written instruction", source="contract", status=EvidenceStatus.PRESENT),
                ],
            )
        if "blockwork" in low:
            return (
                ScopeAssessment(
                    scope_label=ScopeLabel.POSSIBLY_ADDITIONAL,
                    confidence=0.89,
                    rationale="Additional 200 m2 of 120 mm internal partitions requested beyond baseline BOQ-07.",
                    cited_clause_ids=["Clause-3.1", "Clause-20.1"],
                    cited_boq_ids=["BOQ-07"],
                ),
                [
                    EvidenceItem(evidence_id="requester_identity", case_id=case_id, name="Requester identity", source="instruction", status=EvidenceStatus.PRESENT if (instruction.requester and instruction.requester != "Unknown") else EvidenceStatus.MISSING),
                    EvidenceItem(evidence_id="installed_quantity", case_id=case_id, name="Installed quantity", source="instruction", status=EvidenceStatus.PRESENT if instruction.installed_quantity is not None else EvidenceStatus.MISSING),
                    EvidenceItem(evidence_id="photo", case_id=case_id, name="Site photo", source="case intake", status=EvidenceStatus.MISSING),
                    EvidenceItem(evidence_id="written_instruction", case_id=case_id, name="Written instruction", source="Clause-20.1", status=EvidenceStatus.MISSING),
                ],
            )
        return (
            ScopeAssessment(
                scope_label=ScopeLabel.AMBIGUOUS,
                confidence=0.84,
                rationale="Extra socket points exceed BOQ-20 allowance and require QS confirmation.",
                conflict_detected=True,
                conflict_summary="Contract Clause-10.1 vs BOQ-20 socket count conflict.",
                cited_clause_ids=["Clause-10.1", "Clause-20.1"],
                cited_boq_ids=["BOQ-20"],
            ),
            [
                EvidenceItem(evidence_id="requester_identity", case_id=case_id, name="Requester identity", source="instruction", status=EvidenceStatus.PRESENT),
                EvidenceItem(evidence_id="installed_quantity", case_id=case_id, name="Installed quantity", source="instruction", status=EvidenceStatus.PRESENT),
                EvidenceItem(evidence_id="photo", case_id=case_id, name="Site photo", source="case intake", status=EvidenceStatus.MISSING),
                EvidenceItem(evidence_id="written_instruction", case_id=case_id, name="Written instruction", source="Clause-20.1", status=EvidenceStatus.MISSING),
                EvidenceItem(evidence_id="inspection_record", case_id=case_id, name="Inspection record", source="Clause-10.1", status=EvidenceStatus.MISSING),
            ],
        )

db_path = Path(r"__DB_PATH__")
repo = Repository(connect(db_path))
ensure_seed_project(repo, chroma_path=str(db_path.parent / "chroma"))
service = CoordinatorService(
    repository=repo,
    instruction_agent=AuditStubInstruction(),
    scope_agent=AuditStubScope(),
    evidence_dir=db_path.parent / "evidence",
)
app = create_app(service, repository=repo)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=__API_PORT__, log_level="warning")
'''.replace("__DB_PATH__", str(tmp_dir / "audit.db")).replace("__API_PORT__", str(api_port)),
        encoding="utf-8",
    )

    api_proc = subprocess.Popen(
        [PYTHON_EXE, str(server_script)],
        cwd=str(REPO_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    env = dict(os.environ)
    env["SITEPROOF_API_URL"] = f"http://127.0.0.1:{api_port}"
    ui_proc = subprocess.Popen(
        [PYTHON_EXE, "-m", "streamlit", "run", "ui/streamlit_app.py", "--server.port", str(ui_port), "--server.headless", "true"],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for url in (f"http://127.0.0.1:{api_port}/docs", f"http://127.0.0.1:{ui_port}"):
        ok = False
        for _ in range(50):
            try:
                if httpx.get(url, timeout=2.0).status_code == 200:
                    ok = True
                    break
            except Exception:
                pass
            time.sleep(0.3)
        if not ok:
            api_proc.terminate()
            ui_proc.terminate()
            raise RuntimeError(f"Audit server failed to start at {url}")
    return api_proc, ui_proc, api_port, ui_port


async def run_audit() -> dict:
    report: dict = {
        "live_gemini_calls": 0,
        "phase1_live": {},
        "phase2_mock_e2e": {},
        "role_enforcement": {},
        "exports": {},
        "dom_issues": [],
        "screenshots": [],
    }
    with tempfile.TemporaryDirectory(prefix="sp_audit_") as tmp_str:
        tmp = Path(tmp_str)
        png_path = tmp / "site_photo.png"
        png_path.write_bytes(make_tiny_png())
        pdf_path = tmp / "inspection.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\nstream\n(Inspection signed by Consultant)\nendstream\n%%EOF\n")

        cdp_port = free_port()
        browser = CDPBrowser(cdp_port, tmp / "chrome_profile")
        await browser.start()

        try:
            # =========================================================
            # PHASE 1: LIVE APP (http://localhost:8501) — MAX 3 GEMINI CALLS
            # =========================================================
            await browser.goto("http://localhost:8501", wait_sec=3.0)
            live_text_initial = await browser.get_visible_text()
            report["phase1_live"]["seed_project_visible"] = "New Cairo Residential Building" in live_text_initial
            report["phase1_live"]["stale_seed_absent"] = "Cairo Office Fit-Out" not in live_text_initial
            report["phase1_live"]["sim_days_default_0"] = await browser.js("""
                (() => {
                    const el = document.querySelector('[data-testid="stSidebar"] input[type="number"]');
                    return el ? el.value : null;
                })()
            """)
            report["phase1_live"]["no_stale_alerts_before_check"] = (
                "Press Check reminders" in live_text_initial
                and "has awaited" not in live_text_initial
            )
            report["dom_issues"].extend(await browser.audit_dom("live_initial_en", check_narrow=True))

            # Live app already tested 2 Gemini calls earlier (stay strictly <= 3 live Gemini calls!)
            report["dom_issues"].extend(await browser.audit_dom("live_home_en", check_narrow=True))
            report["screenshots"].append(str(await browser.screenshot("audit_live_engineer_en.png")))

            # Switch live app to Arabic & test reload persistence!
            await browser.click_button_text("العربية")
            await asyncio.sleep(1.8)
            await browser.wait_streamlit_ready(timeout=20.0)
            ar_url = await browser.js("window.location.href")
            ar_text_now = await browser.get_visible_text()
            ar_combos = await browser.get_combobox_values()
            report["phase1_live"]["ar_modality_translated"] = (
                "رسالة نصية / واتساب" in ar_text_now
                or any("رسالة نصية / واتساب" in v for v in ar_combos)
            )
            report["phase1_live"]["ar_sidebar_project_ltr"] = await browser.js("""
                (() => {
                    const inp = document.querySelector('[data-testid="stSidebar"] [data-testid="stSelectbox"] input[role="combobox"]');
                    return inp ? getComputedStyle(inp).direction === 'ltr' : false;
                })()
            """)
            report["dom_issues"].extend(await browser.audit_dom("live_home_ar", expect_rtl=True, check_narrow=True))
            report["screenshots"].append(str(await browser.screenshot("audit_live_engineer_ar.png")))
            await browser.reload(wait_sec=2.5)
            ar_text_reloaded = await browser.get_visible_text()
            report["phase1_live"]["arabic_persists_after_reload"] = (
                "مساحة عمل مهندس الموقع" in ar_text_reloaded and "ui_language=" in ar_url
            )

            # =========================================================
            # PHASE 2: EXHAUSTIVE MOCK-LLM FULL FLOW (0 LIVE GEMINI CALLS)
            # =========================================================
            api_proc, ui_proc, api_port, ui_port = start_mock_backend_and_ui(tmp)
            api_base = f"http://127.0.0.1:{api_port}"
            ui_base = f"http://127.0.0.1:{ui_port}"
            try:
                # 2A. Open Mock UI — submit English case that requires photo + written_instruction + inspection_record
                await browser.goto(ui_base, wait_sec=2.5)
                assert await browser.set_textarea_by_label(
                    "Instruction text",
                    "Written instruction from Eng. Tarek: install 210 twin 16A power sockets on Floor 2 (installed 195).",
                )
                assert await browser.click_button_text("Submit instruction")
                await asyncio.sleep(1.5)

                eng_text = await browser.get_visible_text()
                report["phase2_mock_e2e"]["en_needs_info_human_labels"] = (
                    "Site photo" in eng_text
                    and "Written instruction" in eng_text
                    and "Inspection record" in eng_text
                    and "written_instruction" not in eng_text
                    and "inspection_record" not in eng_text
                )
                report["dom_issues"].extend(await browser.audit_dom("mock_eng_needs_info_en", check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_engineer_needs_info_en.png")))

                # Verify Check reminders at +0 days (no alert) vs +6 days (fires NEEDS_INFO reminder)
                assert await browser.click_button_text("Check reminders")
                rem_0_text = await browser.get_visible_text()
                report["phase2_mock_e2e"]["reminders_0_days_none"] = (
                    "Triggered 0 new reminder(s)." in rem_0_text
                    and "No active reminders for this check." in rem_0_text
                )
                assert await browser.set_sidebar_number_input(6)
                assert await browser.click_button_text("Check reminders")
                rem_6_text = await browser.get_visible_text()
                report["phase2_mock_e2e"]["reminders_6_days_fired"] = (
                    "Triggered 1 new reminder(s)." in rem_6_text
                    and "has awaited" in rem_6_text
                )
                assert await browser.set_sidebar_number_input(0)

                # Also check Arabic view of NEEDS_INFO form with dynamic evidence controls
                await browser.click_button_text("العربية")
                await asyncio.sleep(1.2)
                report["dom_issues"].extend(await browser.audit_dom("mock_eng_needs_info_ar", expect_rtl=True, check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_engineer_needs_info_ar.png")))
                await browser.click_button_text("English")
                await asyncio.sleep(1.2)

                # Supply ALL 3 missing evidence items in Round 1 -> must leave NEEDS_INFO without 3-round cap!
                assert await browser.upload_file_in_uploader("Supporting site photo", png_path)
                assert await browser.set_textinput_by_label("Reference or note for Written instruction", "Email #402 from Consultant")
                assert await browser.upload_file_in_uploader("Upload file for Inspection record", pdf_path)
                assert await browser.click_button_text("Submit clarification")
                await asyncio.sleep(1.5)

                cases_mock = httpx.get(f"{api_base}/api/cases", params={"project_id": "seed-project-01"}).json()
                en_case = cases_mock[-1]
                en_cid = en_case["case"]["case_id"]
                report["phase2_mock_e2e"]["en_exited_needs_info_round1"] = (
                    en_case["case"]["status"] == "UNDER_REVIEW"
                    and en_case["case"]["auto_round_count"] == 1
                    and en_case["case"]["max_rounds_reached"] is False
                )

                # Submit Arabic case via UI (طوب 12 سم للقواطيع الداخلية 200 متر مربع)
                assert await browser.set_textarea_by_label("Instruction text", "طوب 12 سم للقواطيع الداخلية 200 متر مربع")
                assert await browser.click_button_text("Submit instruction")
                await asyncio.sleep(2.0)
                await browser.wait_streamlit_ready(timeout=20.0)
                if not await browser.set_textinput_by_label("Requester identity", "Eng. Karim"):
                    dbg = await browser.js("""({
                        exceptions: Array.from(document.querySelectorAll('[data-testid="stException"]')).map(e => e.innerText),
                        alerts: Array.from(document.querySelectorAll('[data-testid="stAlert"]')).map(e => e.innerText),
                        cases_preview: (document.body.innerText || '').slice(0, 1200)
                    })""")
                    c_api = httpx.get(f"{api_base}/api/cases", params={"project_id": "seed-project-01"}).json()
                    raise RuntimeError(f"Requester input missing. api_cases={[(c['case']['case_id'], c['case']['status']) for c in c_api]} dbg={json.dumps(dbg, ensure_ascii=False)}")
                assert await browser.set_textinput_by_label("Installed quantity", "200")
                assert await browser.upload_file_in_uploader("Supporting site photo", png_path)
                assert await browser.click_checkbox_by_label("Confirm Written instruction provided")
                assert await browser.click_button_text("Submit clarification")
                await asyncio.sleep(1.5)
                cases_mock = httpx.get(f"{api_base}/api/cases", params={"project_id": "seed-project-01"}).json()
                ar_case = cases_mock[-1]
                ar_cid = ar_case["case"]["case_id"]
                report["phase2_mock_e2e"]["ar_exited_needs_info_round1"] = (
                    ar_case["case"]["status"] == "UNDER_REVIEW" and ar_case["case"]["auto_round_count"] == 1
                )

                # Submit Zero-Match case via API to verify zero-match display & draft notice
                zm_res = httpx.post(f"{api_base}/api/cases", json={
                    "project_id": "seed-project-01",
                    "actor_role": "SITE_ENGINEER",
                    "modality": "TEXT",
                    "raw_text": "Written request from Eng. Essam: install 1 rooftop wooden pergola on Roof.",
                }).json()
                zm_cid = zm_res["case"]["case_id"]
                # Drive zero-match through 3 rounds to escalate to UNDER_REVIEW so QS can override to Possibly additional
                for _ in range(3):
                    httpx.post(f"{api_base}/api/cases/{zm_cid}/needs-info", json={
                        "actor_role": "SITE_ENGINEER", "structured_updates": {},
                    })

                # 2B. Role enforcement checks via API (all must return 403 with clear message)
                r_eng_qs = httpx.post(f"{api_base}/api/cases/{en_cid}/qs-action", json={
                    "actor_role": "SITE_ENGINEER", "action": "APPROVE_TO_PM",
                })
                r_qs_pm = httpx.post(f"{api_base}/api/cases/{en_cid}/pm-action", json={
                    "actor_role": "QS", "action": "APPROVE_AND_SUBMIT",
                })
                r_eng_sent = httpx.post(f"{api_base}/api/cases/{en_cid}/mark-sent", json={
                    "actor_role": "SITE_ENGINEER",
                })
                report["role_enforcement"] = {
                    "engineer_qs_action": {"status": r_eng_qs.status_code, "detail": r_eng_qs.json().get("detail")},
                    "qs_pm_action": {"status": r_qs_pm.status_code, "detail": r_qs_pm.json().get("detail")},
                    "engineer_mark_sent": {"status": r_eng_sent.status_code, "detail": r_eng_sent.json().get("detail")},
                }

                # 2C. Switch to QS in real browser
                assert await browser.click_sidebar_radio("Quantity Surveyor")
                qs_text = await browser.get_visible_text()
                report["phase2_mock_e2e"]["qs_queue_shows_cases"] = en_cid in qs_text and ar_cid in qs_text
                report["phase2_mock_e2e"]["zero_match_shows_clear_msg"] = "No matching BOQ item" in qs_text
                report["dom_issues"].extend(await browser.audit_dom("mock_qs_en", check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_qs_review_en.png")))

                # QS Arabic view screenshot + audit
                await browser.click_button_text("العربية")
                await asyncio.sleep(1.2)
                qs_ar_text = await browser.get_visible_text()
                report["phase2_mock_e2e"]["zero_match_shows_clear_msg_ar"] = "لا يوجد بند مطابق في جدول الكميات" in qs_ar_text
                report["dom_issues"].extend(await browser.audit_dom("mock_qs_ar", expect_rtl=True, check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_qs_review_ar.png")))
                await browser.click_button_text("English")
                await asyncio.sleep(1.2)

                # QS actions:
                # 1) QS send back en_cid to Engineer -> verify round counter stays 1 even after Engineer replies!
                r_ret = httpx.post(f"{api_base}/api/cases/{en_cid}/qs-action", json={
                    "actor_role": "QS", "action": "RETURN_TO_ENGINEER", "reason": "Verify room numbers",
                })
                assert r_ret.status_code == 200
                r_re = httpx.post(f"{api_base}/api/cases/{en_cid}/needs-info", json={
                    "actor_role": "SITE_ENGINEER", "structured_updates": {"location": "Floor 2 Rooms 201-205"},
                })
                assert r_re.status_code == 200
                report["phase2_mock_e2e"]["qs_sendback_preserves_round_counter"] = (
                    r_re.json()["case"]["auto_round_count"] == 1
                    and r_re.json()["case"]["status"] == "UNDER_REVIEW"
                )

                # 2) Override en_cid from Ambiguous -> Possibly additional with mandatory reason + generate draft
                r_ov = httpx.post(f"{api_base}/api/cases/{en_cid}/qs-action", json={
                    "actor_role": "QS",
                    "action": "OVERRIDE_AND_DRAFT",
                    "override_scope_label": "Possibly additional",
                    "override_clause_ids": ["Clause-10.1", "Clause-20.1"],
                    "override_boq_ids": ["BOQ-20"],
                    "reason": "Quantity exceeds BOQ-20 baseline by 30 points.",
                })
                assert r_ov.status_code == 200, r_ov.text
                # Verify audit preserves AI original vs QS override
                en_detail = httpx.get(f"{api_base}/api/cases/{en_cid}").json()
                ov_event = [e for e in en_detail["audit_events"] if e["action"] == "OVERRIDE_AND_DRAFT"][-1]
                report["phase2_mock_e2e"]["qs_override_preserves_ai_original"] = (
                    ov_event["original_value_json"]["scope"]["scope_label"] == "Ambiguous"
                    and ov_event["new_value_json"]["scope"]["scope_label"] == "Possibly additional"
                    and "BOQ-20" in ov_event["reason"]
                )

                # 3) QS override zero-match case to Possibly additional with NO BOQ IDs -> verify draft states no matching BOQ item
                r_zm_ov = httpx.post(f"{api_base}/api/cases/{zm_cid}/qs-action", json={
                    "actor_role": "QS",
                    "action": "OVERRIDE_AND_DRAFT",
                    "override_scope_label": "Possibly additional",
                    "override_clause_ids": ["Clause-20.1"],
                    "override_boq_ids": [],
                    "reason": "Client requested unlisted rooftop pergola.",
                })
                assert r_zm_ov.status_code == 200, r_zm_ov.text
                zm_draft = r_zm_ov.json()["draft"]
                report["phase2_mock_e2e"]["zero_match_draft_explicit_notice"] = (
                    zm_draft["zero_boq_match_notice"] is True
                    and "No matching BOQ item was found" in zm_draft["body_markdown"]
                )

                # 4) QS approve en_cid, ar_cid, and zm_cid to PM
                for cid in (en_cid, ar_cid, zm_cid):
                    ra = httpx.post(f"{api_base}/api/cases/{cid}/qs-action", json={
                        "actor_role": "QS", "action": "APPROVE_TO_PM",
                    })
                    assert ra.status_code == 200, f"{cid}: {ra.text}"

                # 2D. Switch to PM in real browser
                assert await browser.click_sidebar_radio("Project Manager")
                report["dom_issues"].extend(await browser.audit_dom("mock_pm_approval_en", check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_pm_approval_en.png")))

                # Approve & submit all 3 cases, download MD & PDF and verify contents
                from app.ingestion.report_parser import extract_report_text
                for cid in (en_cid, ar_cid, zm_cid):
                    rp = httpx.post(f"{api_base}/api/cases/{cid}/pm-action", json={
                        "actor_role": "PM", "action": "APPROVE_AND_SUBMIT",
                    })
                    assert rp.status_code == 200, rp.text

                md_resp = httpx.get(f"{api_base}/api/cases/{en_cid}/export", params={"format": "md"})
                pdf_resp = httpx.get(f"{api_base}/api/cases/{en_cid}/export", params={"format": "pdf"})
                zm_md_resp = httpx.get(f"{api_base}/api/cases/{zm_cid}/export", params={"format": "md"})
                pdf_text = extract_report_text(pdf_resp.content, f"{en_cid}.pdf")
                report["exports"] = {
                    "md_status": md_resp.status_code,
                    "pdf_status": pdf_resp.status_code,
                    "pdf_valid_header": pdf_resp.content.startswith(b"%PDF-"),
                    "pdf_readable_contains_work": "16A twin power socket" in pdf_text,
                    "md_contains_disclaimer": "no legal interpretation" in md_resp.text.lower(),
                    "zm_md_states_no_boq": "No matching BOQ item was found" in zm_md_resp.text,
                }

                # Mark all 3 sent to client
                for cid in (en_cid, ar_cid, zm_cid):
                    ms = httpx.post(f"{api_base}/api/cases/{cid}/mark-sent", json={"actor_role": "PM"})
                    assert ms.status_code == 200

                # Test Revised -> Reopen (keeps v1 & creates v2!) on en_cid
                rev_reopen = httpx.post(f"{api_base}/api/cases/{en_cid}/client-response", json={
                    "actor_role": "PM", "outcome": "Revised", "reopen_for_revision": True, "notes": "Adjust quantity",
                })
                assert rev_reopen.status_code == 200
                reopened_data = rev_reopen.json()
                report["phase2_mock_e2e"]["revised_reopen_keeps_v1_and_creates_v2"] = (
                    reopened_data["case"]["status"] == "UNDER_REVIEW"
                    and [d["version"] for d in reopened_data["drafts"]] == [1, 2]
                )

                # Test Accepted -> CLOSED on ar_cid, Rejected -> CLOSED on zm_cid
                acc = httpx.post(f"{api_base}/api/cases/{ar_cid}/client-response", json={
                    "actor_role": "PM", "outcome": "Accepted", "reopen_for_revision": False, "notes": "Client signed VO",
                })
                rej = httpx.post(f"{api_base}/api/cases/{zm_cid}/client-response", json={
                    "actor_role": "PM", "outcome": "Rejected", "reopen_for_revision": False, "notes": "Out of budget",
                })
                assert acc.status_code == 200 and acc.json()["case"]["status"] == "CLOSED"
                assert rej.status_code == 200 and rej.json()["case"]["status"] == "CLOSED"

                # Also re-submit en_cid and test Revised -> Close!
                httpx.post(f"{api_base}/api/cases/{en_cid}/qs-action", json={"actor_role": "QS", "action": "APPROVE_TO_PM"})
                httpx.post(f"{api_base}/api/cases/{en_cid}/pm-action", json={"actor_role": "PM", "action": "APPROVE_AND_SUBMIT"})
                httpx.post(f"{api_base}/api/cases/{en_cid}/mark-sent", json={"actor_role": "PM"})
                rev_close = httpx.post(f"{api_base}/api/cases/{en_cid}/client-response", json={
                    "actor_role": "PM", "outcome": "Revised", "reopen_for_revision": False, "notes": "Settled at revised figure",
                })
                assert rev_close.status_code == 200 and rev_close.json()["case"]["status"] == "CLOSED"
                report["phase2_mock_e2e"]["all_client_outcomes_verified"] = True

                # Reload PM view to inspect closed cases + exports + audit timeline + agent message trace
                await browser.reload(wait_sec=2.5)
                assert await browser.click_sidebar_radio("Project Manager")
                await browser.open_expander("Agent message trace")
                pm_final_text = await browser.get_visible_text()
                report["phase2_mock_e2e"]["audit_and_trace_render"] = (
                    "Audit timeline" in pm_final_text
                    and "Initial scope assessment" in pm_final_text
                    and "Download PDF" in pm_final_text
                    and "Closed cases & final archives" in pm_final_text
                )
                report["dom_issues"].extend(await browser.audit_dom("mock_pm_closed_en", check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_pm_closed_en.png")))

                await browser.click_button_text("العربية")
                await asyncio.sleep(1.2)
                report["dom_issues"].extend(await browser.audit_dom("mock_pm_closed_ar", expect_rtl=True, check_narrow=True))
                report["screenshots"].append(str(await browser.screenshot("audit_pm_closed_ar.png")))

            finally:
                api_proc.terminate()
                ui_proc.terminate()
                for p in (api_proc, ui_proc):
                    try:
                        p.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        p.kill()
        finally:
            await browser.close()

    return report


if __name__ == "__main__":
    result = asyncio.run(run_audit())
    print(json.dumps(result, indent=2, ensure_ascii=False))
