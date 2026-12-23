"""Control page on localhost:4000. Its state and logs never reach the company logs, database or repo."""
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from company_platform.bootstrap import rebuild
from fault_injector.faults import FAULTS, act

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

PAGE = """<!doctype html><meta charset=utf-8><title>Platform control</title>
<style>body{font:16px system-ui;max-width:720px;margin:48px auto;padding:0 16px}
li{display:flex;gap:12px;align-items:center;margin:12px 0}span{flex:1}button{padding:8px 16px;font:inherit}
b{width:72px}</style><h1>Platform control</h1><ul id=list style="padding:0"></ul><p><button onclick="full()">Full reset</button> Restores a clean database, logs and Git history.</p><p id=msg role=status></p>
<script>
async function load(){const f=await (await fetch('/faults')).json();
list.innerHTML=f.map(x=>`<li><span>${x.label}</span><b>${x.active?'BROKEN':'healthy'}</b>
<button onclick="go('${x.key}','break')" ${x.active?'disabled':''}>Break</button>
<button onclick="go('${x.key}','reset')" ${x.active?'':'disabled'}>Reset</button></li>`).join('')}
async function go(k,a){msg.textContent='Working...';const r=await fetch(`/faults/${k}/${a}`,{method:'POST'});
msg.textContent=r.ok?'Done. It takes effect on the next pipeline run.':'Failed: '+await r.text();load()}
async function full(){msg.textContent='Rebuilding...';const r=await fetch('/reset',{method:'POST'});
msg.textContent=r.ok?'The platform is as new.':'Failed: '+await r.text();load()}
load();setInterval(load,5000)</script>"""


@app.get("/", response_class=HTMLResponse)
def page():
    return PAGE


@app.get("/healthz")
def health():
    return {"ok": True}


@app.get("/faults")
def faults():
    return [{"key": f.key, "label": f.label, "detail": f.detail, "active": f.active()} for f in FAULTS.values()]


@app.post("/reset")
def full_reset():
    rebuild()
    return {"result": "done"}


@app.post("/faults/{key}/{action}")
def trigger(key: str, action: str):
    if key not in FAULTS or action not in ("break", "reset"):
        raise HTTPException(404)
    return {"result": act(key, action)}
