import http.server, http.client, json, os, sqlite3, hashlib, secrets, time, re, threading

ALLOW_REGISTER = os.environ.get('COGNI_ALLOW_REGISTER', '1') == '1'
GEN_LOCK = threading.Semaphore(1)          # 同时只允许一个生成任务
GEN_SINCE = [0.0]


def gen_try_acquire():
    now = time.time()
    if GEN_LOCK.acquire(blocking=False):
        GEN_SINCE[0] = now
        return True
    if GEN_SINCE[0] and now - GEN_SINCE[0] > 600:      # 卡死超过 10 分钟，强制回收
        try:
            GEN_LOCK.release()
        except Exception:
            pass
        GEN_SINCE[0] = 0.0
        if GEN_LOCK.acquire(blocking=False):
            GEN_SINCE[0] = now
            return True
    return False


def gen_release():
    GEN_SINCE[0] = 0.0
    try:
        GEN_LOCK.release()
    except Exception:
        pass
LOGIN_FAILS = {}
LOGIN_LOCK = threading.Lock()
LOGIN_MAX_FAILS = 10
LOGIN_WINDOW = 300

def _env(key, default):
    v = os.environ.get(key)
    return v if v not in (None, '') else default


BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, 'static')

OLLAMA = (_env('COGNI_OLLAMA_HOST', '127.0.0.1'), int(_env('COGNI_OLLAMA_PORT', '11434')))
MODEL = _env('COGNI_MODEL', 'cognidome-safe')
PORT = int(_env('COGNI_PORT', '7860'))
DB = _env('COGNI_DB', os.path.join(BASE, 'data.db'))
NUM_CTX = int(_env('COGNI_NUM_CTX', '4096'))
NUM_THREAD = int(_env('COGNI_NUM_THREAD', '8'))
NUM_PREDICT = int(_env('COGNI_NUM_PREDICT', '512'))
KEEP_ALIVE = _env('COGNI_KEEP_ALIVE', '30m')
MIME = {'.js': 'application/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
        '.html': 'text/html; charset=utf-8', '.svg': 'image/svg+xml'}
SESSION_DAYS = 30
ITER = 200000


def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def hash_pw(pw, salt=None):
    if salt is None:
        salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), ITER)
    return salt, h.hex()


HTML = r"""<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CogniDome</title>
<link rel="icon" type="image/svg+xml" href="/static/icon.svg">
<link rel="stylesheet" href="/static/github-light.min.css">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.10/dist/katex.min.css">
<style>
:root{--bg:#fff;--side:#f7f8fa;--line:#ececf0;--line2:#e6e8ee;--txt:#1f2023;--dim:#8a8f99;
  --accent:#4d6bfe;--accent-soft:#eef2ff;--hover:#eef0f4;--active:#e6ebfa}
*{box-sizing:border-box}
html,body{height:100%;margin:0}
body{background:var(--bg);color:var(--txt);overflow:hidden;
  font:15px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Noto Sans CJK SC",sans-serif}
.hidden{display:none!important}

/* ---------- 登录 ---------- */
#loginView{height:100vh;display:flex;align-items:center;justify-content:center;background:#fbfbfd}
.auth{width:380px;background:#fff;border:1px solid var(--line2);border-radius:20px;
  padding:36px 34px 28px;box-shadow:0 10px 40px rgba(16,24,40,.06)}
.auth .logo{width:52px;height:52px;margin:0 auto 18px;display:block}
.auth h1{font-size:20px;text-align:center;margin:0 0 6px;font-weight:600}
.auth .sub{text-align:center;color:var(--dim);font-size:13px;margin:0 0 24px}
.field{margin-bottom:14px}
.field label{display:block;font-size:12.5px;color:#5b606b;margin-bottom:6px}
.field input{width:100%;height:42px;border:1px solid var(--line2);border-radius:11px;padding:0 13px;
  font:inherit;font-size:14px;outline:none;transition:.15s;background:#fbfbfd}
.field input:focus{border-color:#c9d3f8;background:#fff;box-shadow:0 0 0 3px rgba(77,107,254,.08)}
.auth button.primary{width:100%;height:44px;border:0;border-radius:11px;background:var(--accent);
  color:#fff;font-size:15px;cursor:pointer;margin-top:8px;transition:.15s}
.auth button.primary:hover{background:#3f5bea}
.auth button.primary:disabled{background:#c9cfe0;cursor:default}
.auth .msg{min-height:20px;font-size:12.5px;color:#c0392b;margin-top:10px;text-align:center}
.auth .switch{text-align:center;font-size:13px;color:var(--dim);margin-top:16px}
.auth .switch a{color:var(--accent);cursor:pointer;text-decoration:none}

/* ---------- 主界面 ---------- */
.app{display:flex;height:100vh}
.side{width:264px;flex:0 0 264px;background:var(--side);border-right:1px solid var(--line);
  display:flex;flex-direction:column;padding:14px 12px}
.brand{display:flex;align-items:center;gap:9px;padding:4px 6px 16px}
.badge{width:28px;height:28px;flex:0 0 28px;object-fit:contain}
.brand span{font-weight:600;font-size:15.5px;letter-spacing:.2px}
.newbtn{display:flex;align-items:center;justify-content:center;gap:7px;width:100%;background:#fff;
  border:1px solid var(--line2);border-radius:12px;padding:10px;font-size:14px;color:var(--txt);
  cursor:pointer;transition:.15s;box-shadow:0 1px 2px rgba(16,24,40,.04)}
.newbtn:hover{background:#f2f4f8;border-color:#dcdfe6}
.list{flex:1;overflow-y:auto;margin-top:14px;padding-right:2px}
.list::-webkit-scrollbar{width:6px}
.list::-webkit-scrollbar-thumb{background:#dfe2e8;border-radius:3px}
.glabel{font-size:12px;color:var(--dim);padding:12px 8px 6px;font-weight:500}
.item{display:flex;align-items:center;gap:8px;padding:8px 10px;border-radius:9px;font-size:13.5px;
  color:#3b3e45;cursor:pointer;transition:.12s;overflow:hidden}
.item:hover{background:var(--hover)}
.item.on{background:var(--active);color:#1b2c6b;font-weight:500}
.item .t{flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.item .del{opacity:0;color:#9aa0aa;font-size:15px;line-height:1;padding:2px 4px;border-radius:5px}
.item:hover .del{opacity:1}
.item .del:hover{background:#e2e5ec;color:#c0392b}
.usercard{margin-top:10px;border-top:1px solid var(--line);padding-top:10px;position:relative}
.usebtn{display:flex;align-items:center;gap:9px;padding:7px 8px;border-radius:9px;cursor:pointer}
.usebtn:hover{background:var(--hover)}
.uava{width:28px;height:28px;border-radius:50%;background:#eef2ff;color:var(--accent);
  display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:600}
.usebtn .n{font-size:13.5px}.usebtn .s{font-size:11.5px;color:var(--dim)}
.menu{position:absolute;left:0;right:0;bottom:52px;background:#fff;border:1px solid var(--line2);
  border-radius:12px;box-shadow:0 8px 28px rgba(16,24,40,.12);padding:6px;z-index:20}
.menu div{padding:8px 11px;border-radius:8px;font-size:13.5px;cursor:pointer}
.menu div:hover{background:#f2f4f8}

.main{flex:1;display:flex;flex-direction:column;min-width:0}
.topbar{height:52px;flex:0 0 52px;display:flex;align-items:center;gap:10px;padding:0 24px;
  border-bottom:1px solid var(--line)}
.topbar .title{font-size:14px;color:#3b3e45;font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.topbar .chip{margin-left:auto;font-size:12px;color:var(--dim);background:#f5f6f9;
  border:1px solid var(--line2);border-radius:999px;padding:3px 11px}
.welcome{display:none;text-align:center;padding:0 24px 30px}
.main.empty .welcome{display:block}
.welcome .big{width:56px;height:56px;margin:0 auto 16px;display:block}
.welcome h1{font-size:24px;margin:0;font-weight:600;letter-spacing:.2px}
.scroll{flex:1;overflow-y:auto;padding:26px 24px 8px}
.scroll::-webkit-scrollbar{width:8px}
.scroll::-webkit-scrollbar-thumb{background:#e3e6ec;border-radius:4px}
.thread{max-width:760px;margin:0 auto;display:flex;flex-direction:column;gap:26px}
.main.empty .scroll{display:none}
.main.empty{justify-content:center}
.main.empty .topbar{display:none}
.msg{display:flex;gap:12px;align-items:flex-start}
.msg.me{justify-content:flex-end}
.msg.me .bub{background:var(--accent-soft);padding:10px 16px;border-radius:16px 16px 4px 16px;
  max-width:78%;white-space:pre-wrap;word-break:break-word}
.ava{width:28px;height:28px;flex:0 0 28px;border-radius:9px;background:#eef2ff;overflow:hidden;
  display:flex;align-items:center;justify-content:center;margin-top:2px}
.ava img{width:20px;height:20px;display:block}
.ai-body{min-width:0;flex:1}
.acts{display:flex;gap:14px;margin-top:8px;opacity:0;transition:.15s;font-size:12.5px;color:var(--dim)}
.msg.ai:hover .acts{opacity:1}
.acts span{cursor:pointer;padding:2px 6px;border-radius:6px}
.acts span:hover{background:#f2f4f8;color:#3b3e45}

.md{word-wrap:break-word;overflow-wrap:anywhere}
.md>*:first-child{margin-top:0}.md>*:last-child{margin-bottom:0}
.md p{margin:.6em 0}
.md h1,.md h2,.md h3{margin:1.15em 0 .55em;line-height:1.4;font-weight:600}
.md h1{font-size:1.4em}.md h2{font-size:1.24em}.md h3{font-size:1.1em}
.md ul,.md ol{margin:.5em 0;padding-left:1.5em}
.md li{margin:.25em 0}
.md li input[type=checkbox]{margin-right:6px}
.md blockquote{margin:.75em 0;padding:.15em 0 .15em 14px;border-left:3px solid #dfe2e8;color:#5f636b}
.md code{background:#f3f4f7;border:1px solid #ececf0;padding:.12em .4em;border-radius:5px;
  font-size:.88em;font-family:"JetBrains Mono",Consolas,Menlo,monospace;color:#c0392b}
.md pre{position:relative;background:#f8f9fb;border:1px solid var(--line2);border-radius:12px;
  padding:14px 16px;overflow-x:auto;margin:.85em 0}
.md pre code{background:none;border:0;padding:0;font-size:13px;line-height:1.65;color:#24292f;display:block}
.md table{border-collapse:collapse;margin:.85em 0;font-size:.94em;display:block;overflow-x:auto}
.md th,.md td{border:1px solid var(--line2);padding:7px 12px;text-align:left}
.md th{background:#f6f7f9;font-weight:600}
.md hr{border:0;border-top:1px solid var(--line);margin:1.3em 0}
.md a{color:#3355e8;text-decoration:none}
.md a:hover{text-decoration:underline}
.md img{max-width:100%;border-radius:10px}
.md .katex-display{overflow-x:auto;overflow-y:hidden;padding:4px 0}
.copy{position:absolute;top:8px;right:8px;background:#fff;color:var(--dim);border:1px solid var(--line2);
  border-radius:7px;padding:3px 9px;font-size:11.5px;cursor:pointer;opacity:0;transition:.15s}
.md pre:hover .copy{opacity:1}
.copy:hover{color:var(--txt);background:#f6f7f9}
.dots{display:inline-flex;gap:5px;align-items:center;height:24px}
.dots i{width:6px;height:6px;border-radius:50%;background:#a9b1c6;animation:blink 1.2s infinite}
.dots i:nth-child(2){animation-delay:.2s}.dots i:nth-child(3){animation-delay:.4s}
@keyframes blink{0%,80%,100%{opacity:.3;transform:translateY(0)}40%{opacity:1;transform:translateY(-3px)}}

.composer{flex:0 0 auto;padding:8px 24px 18px}
.card{max-width:760px;margin:0 auto;background:#fff;border:1px solid var(--line2);border-radius:22px;
  padding:14px 14px 12px 18px;transition:.18s;box-shadow:0 2px 10px rgba(16,24,40,.05)}
.card:focus-within{border-color:#c9d3f8;box-shadow:0 4px 18px rgba(77,107,254,.10)}
textarea{width:100%;resize:none;height:26px;max-height:180px;background:none;border:0;outline:none;
  color:var(--txt);font:inherit;padding:2px 0;overflow-y:auto}
textarea::placeholder{color:#a3a8b3}
.cardbar{display:flex;align-items:center;gap:8px;margin-top:10px}
.pill{display:flex;align-items:center;gap:5px;font-size:12.5px;color:#5b606b;background:#f6f7f9;
  border:1px solid var(--line2);border-radius:999px;padding:5px 11px}
.pill b{font-weight:500;color:#3b3e45}
.sendwrap{margin-left:auto}
#send{width:34px;height:34px;border-radius:50%;border:0;background:var(--accent);color:#fff;
  cursor:pointer;display:flex;align-items:center;justify-content:center;transition:.15s}
#send:hover{background:#3f5bea}
#send:disabled{background:#c9cfe0;cursor:default}
#send svg{width:17px;height:17px}
.tip{max-width:760px;margin:9px auto 0;text-align:center;font-size:11.5px;color:#a3a8b3}
</style></head><body>

<!-- 登录 -->
<div id="loginView">
  <div class="auth">
    <img class="logo" src="/static/mark-ink.svg" alt="">
    <h1 id="authTitle">登录 CogniDome</h1>
    <p class="sub" id="authSub">本地运行，账号只保存在这台机器上</p>
    <div class="field"><label>用户名</label><input id="au" autocomplete="username" placeholder="3–20 个字符"></div>
    <div class="field"><label>密码</label><input id="ap" type="password" autocomplete="current-password" placeholder="至少 6 位"></div>
    <div class="field hidden" id="ap2wrap"><label>确认密码</label><input id="ap2" type="password" placeholder="再输一次"></div>
    <button class="primary" id="authBtn">登录</button>
    <div class="msg" id="authMsg"></div>
    <div class="switch"><span id="switchText">还没有账号？</span> <a id="switchLink">注册一个</a></div>
  </div>
</div>

<!-- 主界面 -->
<div class="app hidden" id="appView">
  <aside class="side">
    <div class="brand"><img class="badge" src="/static/mark-ink.svg" alt=""><span>CogniDome</span></div>
    <button class="newbtn" id="newBtn">＋ 开启新对话</button>
    <div class="list" id="list"></div>
    <div class="usercard">
      <div class="usebtn" id="usebtn">
        <div class="uava" id="uava">U</div>
        <div><div class="n" id="uname">用户</div><div class="s">本地账号</div></div>
      </div>
      <div class="menu hidden" id="menu"><div id="logoutBtn">退出登录</div></div>
    </div>
  </aside>

  <div class="main empty" id="main">
    <div class="topbar"><div class="title" id="title">新对话</div><div class="chip">cognidome-safe</div></div>
    <div class="welcome"><img class="big" src="/static/mark-ink.svg" alt=""><h1>你好，让我们开始聊天吧</h1></div>
    <div class="scroll" id="scroll"><div class="thread" id="thread"></div></div>
    <div class="composer">
      <div class="card">
        <textarea id="inp" rows="1" placeholder="给 CogniDome 发送消息"></textarea>
        <div class="cardbar">
          <div class="pill">CPU 推理</div>
          <div class="pill">上下文 <b>4096</b></div>
          <div class="sendwrap">
            <button id="send" title="发送"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg></button>
          </div>
        </div>
      </div>
      <div class="tip">本地运行，不会上传 · 首次回复需加载模型约 10–30 秒</div>
    </div>
  </div>
</div>

<script src="/static/marked.min.js"></script>
<script src="/static/purify.min.js"></script>
<script src="/static/hljs.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.10/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.10/dist/contrib/auto-render.min.js"></script>
<script>
var NL = String.fromCharCode(10);
marked.setOptions({gfm:true, breaks:true});

/* ---------- 登录 ---------- */
var mode = 'login';
var loginView = document.getElementById('loginView'), appView = document.getElementById('appView');
var au = document.getElementById('au'), ap = document.getElementById('ap'), ap2 = document.getElementById('ap2');
var ap2wrap = document.getElementById('ap2wrap'), authBtn = document.getElementById('authBtn'),
    authMsg = document.getElementById('authMsg'), authTitle = document.getElementById('authTitle'),
    authSub = document.getElementById('authSub'), switchLink = document.getElementById('switchLink'),
    switchText = document.getElementById('switchText');

function setMode(m){
  mode = m;
  if(m === 'login'){
    authTitle.textContent = '登录 CogniDome';
    authSub.textContent = '本地运行，账号只保存在这台机器上';
    authBtn.textContent = '登录';
    ap2wrap.classList.add('hidden');
    switchText.textContent = '还没有账号？';
    switchLink.textContent = '注册一个';
  } else {
    authTitle.textContent = '创建账号';
    authSub.textContent = '数据全部存在本机，不会上传';
    authBtn.textContent = '注册并登录';
    ap2wrap.classList.remove('hidden');
    switchText.textContent = '已经有账号？';
    switchLink.textContent = '去登录';
  }
  authMsg.textContent = '';
}
switchLink.onclick = function(){ setMode(mode === 'login' ? 'register' : 'login'); au.focus(); };

async function doAuth(){
  var u = au.value.trim(), p = ap.value;
  authMsg.textContent = '';
  if(u.length < 3){ authMsg.textContent = '用户名至少 3 个字符'; return; }
  if(p.length < 6){ authMsg.textContent = '密码至少 6 位'; return; }
  if(mode === 'register' && p !== ap2.value){ authMsg.textContent = '两次密码不一致'; return; }
  authBtn.disabled = true;
  try{
    var r = await fetch('/api/' + (mode === 'login' ? 'login' : 'register'), {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({username:u, password:p})
    });
    var d = await r.json();
    if(!r.ok) throw new Error(d.error || '请求失败');
    await boot(true);
  }catch(e){
    authMsg.textContent = e.message;
  }
  authBtn.disabled = false;
}
authBtn.onclick = doAuth;
[au, ap, ap2].forEach(function(el){
  el.addEventListener('keydown', function(e){ if(e.key === 'Enter') doAuth(); });
});
document.getElementById('logoutBtn').onclick = async function(){
  await fetch('/api/logout', {method:'POST'});
  location.reload();
};
document.getElementById('usebtn').onclick = function(){
  document.getElementById('menu').classList.toggle('hidden');
};

/* ---------- 主应用 ---------- */
var ME = null, CONVS = [], CUR = null, MSGS = [];
var listEl = document.getElementById('list'), threadEl = document.getElementById('thread'),
    scrollEl = document.getElementById('scroll'), mainEl = document.getElementById('main'),
    inp = document.getElementById('inp'), sendBtn = document.getElementById('send'),
    titleEl = document.getElementById('title'), ctrl = null, busy = false;

function esc(s){ return String(s).replace(/[&<>"]/g, function(c){
  return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c]; }); }
function groupOf(ts){
  var d = new Date(ts), n = new Date();
  var sd = function(x){ return new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); };
  var diff = Math.floor((sd(n) - sd(d)) / 86400000);
  if(diff <= 0) return '今天';
  if(diff === 1) return '昨天';
  if(diff <= 7) return '7 天内';
  if(diff <= 30) return '30 天内';
  return '更早';
}
async function api(path, opt){
  var r = await fetch(path, opt || {});
  if(r.status === 401){ showLogin(); throw new Error('未登录'); }
  var d = await r.json();
  if(!r.ok) throw new Error(d.error || '请求失败');
  return d;
}
function showLogin(){
  appView.classList.add('hidden'); loginView.classList.remove('hidden');
  ME = null; setMode('login'); au.focus();
}

function renderMD(text){
  var d = document.createElement('div');
  d.className = 'md';
  try{ d.innerHTML = DOMPurify.sanitize(marked.parse(text || '')); }
  catch(e){ d.textContent = text || ''; return d; }
  d.querySelectorAll('pre code').forEach(function(el){ try{ hljs.highlightElement(el); }catch(e){} });
  d.querySelectorAll('pre').forEach(function(pre){
    var b = document.createElement('button');
    b.className = 'copy'; b.textContent = '复制';
    b.onclick = function(){
      var t = pre.querySelector('code');
      navigator.clipboard.writeText(t ? t.innerText : pre.innerText);
      b.textContent = '已复制'; setTimeout(function(){ b.textContent = '复制'; }, 1200);
    };
    pre.appendChild(b);
  });
  if(window.renderMathInElement){
    try{
      renderMathInElement(d, {delimiters:[
        {left:'$$', right:'$$', display:true},
        {left:'$', right:'$', display:false},
        {left:'\\(', right:'\\)', display:false},
        {left:'\\[', right:'\\]', display:true}
      ], throwOnError:false});
    }catch(e){}
  }
  return d;
}

function addBubble(role, text){
  var row = document.createElement('div');
  row.className = 'msg ' + (role === 'user' ? 'me' : 'ai');
  if(role === 'user'){
    var b = document.createElement('div'); b.className = 'bub'; b.textContent = text;
    row.appendChild(b);
  } else {
    var av = document.createElement('div'); av.className = 'ava';
    av.innerHTML = '<img src="/static/mark-ink.svg" alt="">';
    var body = document.createElement('div'); body.className = 'ai-body';
    body.appendChild(renderMD(text));
    var acts = document.createElement('div'); acts.className = 'acts';
    var cp = document.createElement('span'); cp.textContent = '复制';
    cp.onclick = function(){
      navigator.clipboard.writeText(text);
      cp.textContent = '已复制'; setTimeout(function(){ cp.textContent = '复制'; }, 1200);
    };
    acts.appendChild(cp); body.appendChild(acts);
    row.appendChild(av); row.appendChild(body);
  }
  threadEl.appendChild(row);
  return row;
}
function scrollBottom(){ scrollEl.scrollTop = scrollEl.scrollHeight; }

function renderList(){
  var arr = CONVS.slice().sort(function(a,b){ return b.updated - a.updated; });
  listEl.innerHTML = '';
  var last = '';
  arr.forEach(function(c){
    var g = groupOf(c.updated);
    if(g !== last){
      var gl = document.createElement('div'); gl.className = 'glabel'; gl.textContent = g;
      listEl.appendChild(gl); last = g;
    }
    var it = document.createElement('div');
    it.className = 'item' + (c.id === CUR ? ' on' : '');
    it.innerHTML = '<span class="t">' + esc(c.title || '新对话') + '</span><span class="del">×</span>';
    it.onclick = function(e){
      if(e.target.className === 'del'){ delConv(c.id); return; }
      openConv(c.id);
    };
    listEl.appendChild(it);
  });
}

function paintThread(){
  threadEl.innerHTML = '';
  if(!MSGS.length){ mainEl.classList.add('empty'); titleEl.textContent = '新对话'; return; }
  mainEl.classList.remove('empty');
  var c = CONVS.filter(function(x){ return x.id === CUR; })[0];
  titleEl.textContent = (c && c.title) || '新对话';
  MSGS.forEach(function(m){ addBubble(m.role, m.content); });
  scrollBottom();
}

async function loadConvs(){
  var d = await api('/api/convs');
  CONVS = d.convs || [];
  renderList();
}
async function openConv(id){
  var d = await api('/api/convs/' + id);
  CUR = id; MSGS = d.messages || [];
  if(d.conv){ CONVS = CONVS.map(function(c){ return c.id === id ? d.conv : c; }); }
  renderList(); paintThread(); inp.focus();
}
async function newConv(){
  var d = await api('/api/convs', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
  CONVS.unshift(d.conv); CUR = d.conv.id; MSGS = [];
  renderList(); paintThread(); inp.focus();
}
async function delConv(id){
  try{ await api('/api/convs/' + id, {method:'DELETE'}); }catch(e){ return; }
  CONVS = CONVS.filter(function(c){ return c.id !== id; });
  if(CUR === id){ CUR = null; MSGS = []; }
  renderList(); paintThread();
}

function setBusy(v){
  busy = v; sendBtn.disabled = v;
  sendBtn.innerHTML = v
    ? '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="8" y="8" width="8" height="8" rx="1.5"/></svg>'
    : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
}

async function send(){
  if(busy){ if(ctrl) ctrl.abort(); return; }
  var text = inp.value.trim();
  if(!text) return;
  if(!CUR){ await newConv(); }
  inp.value = ''; inp.style.height = '26px';
  MSGS.push({role:'user', content:text});
  mainEl.classList.remove('empty');
  addBubble('user', text); scrollBottom();

  var c = CONVS.filter(function(x){ return x.id === CUR; })[0];
  if(c && (c.title === '新对话' || !c.title)) c.title = text.slice(0, 18);
  if(c) c.updated = Date.now();
  titleEl.textContent = (c && c.title) || '新对话';
  renderList();

  var row = addBubble('ai', ''), body = row.querySelector('.ai-body');
  var dots = document.createElement('span');
  dots.className = 'dots'; dots.innerHTML = '<i></i><i></i><i></i>';
  body.innerHTML = ''; body.appendChild(dots); scrollBottom();

  setBusy(true); ctrl = new AbortController();
  var full = '', last = 0;
  function paint(force){
    var t = Date.now();
    if(!force && t - last < 90) return;
    last = t; body.innerHTML = ''; body.appendChild(renderMD(full)); scrollBottom();
  }
  try{
    var r = await fetch('/chat', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({convId: CUR, text: text}), signal: ctrl.signal
    });
    if(!r.ok){
      var t = '';
      try{ var j = await r.json(); t = j.error || ''; }catch(e){}
      throw new Error(t || ('HTTP ' + r.status));
    }
    var reader = r.body.getReader(), dec = new TextDecoder(), buf = '';
    while(true){
      var d = await reader.read(); if(d.done) break;
      buf += dec.decode(d.value, {stream:true});
      var lines = buf.split(NL); buf = lines.pop();
      for(var i=0;i<lines.length;i++){
        var l = lines[i].trim(); if(!l) continue;
        var o; try{ o = JSON.parse(l); }catch(e){ continue; }
        if(o.error) throw new Error(o.error);
        if(o.message && o.message.content){ full += o.message.content; paint(false); }
        if(o.done) break;
      }
    }
    paint(true);
  }catch(e){
    body.innerHTML = '';
    if(e.name === 'AbortError'){ body.appendChild(renderMD(full || '_(已停止)_')); }
    else { body.textContent = '[出错] ' + e.message; }
  }
  if(full){
    MSGS.push({role:'assistant', content: full});
    await loadConvs();
    body.innerHTML = ''; body.appendChild(renderMD(full));
    var acts = document.createElement('div'); acts.className = 'acts';
    var cp = document.createElement('span'); cp.textContent = '复制';
    cp.onclick = function(){
      navigator.clipboard.writeText(full);
      cp.textContent = '已复制'; setTimeout(function(){ cp.textContent = '复制'; }, 1200);
    };
    acts.appendChild(cp); body.appendChild(acts);
  }
  setBusy(false); ctrl = null; inp.focus();
}

sendBtn.onclick = send;
inp.addEventListener('input', function(){
  inp.style.height = '26px';
  inp.style.height = Math.min(inp.scrollHeight, 180) + 'px';
});
inp.addEventListener('keydown', function(e){
  if(e.key === 'Enter' && !e.shiftKey && !e.isComposing){ e.preventDefault(); send(); }
});
document.getElementById('newBtn').onclick = newConv;

async function boot(skipLogin){
  try{
    var r = await fetch('/api/me');
    if(!r.ok){ showLogin(); return; }
    ME = await r.json();
  }catch(e){ showLogin(); return; }
  loginView.classList.add('hidden');
  appView.classList.remove('hidden');
  document.getElementById('uname').textContent = ME.username;
  document.getElementById('uava').textContent = ME.username.slice(0,1).toUpperCase();
  await loadConvs();
  if(CONVS.length){ await openConv(CONVS[0].id); }
  else { CUR = null; MSGS = []; paintThread(); }
  inp.focus();
}
boot();
</script></body></html>"""


def cookie_of(handler, name):
    raw = handler.headers.get('Cookie') or ''
    for part in raw.split(';'):
        k, _, v = part.strip().partition('=')
        if k == name:
            return v
    return None


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, fmt, *args):
        try:
            with open(os.path.join(BASE, 'access.log'), 'a') as f:
                f.write('%s %s\n' % (time.strftime('%m-%d %H:%M:%S'), fmt % args))
        except Exception:
            pass

    # 兜底：任何未显式实现的方法都返回 405，而不是 501
    def __getattr__(self, name):
        if name.startswith('do_'):
            return self._unsupported
        raise AttributeError(name)

    def _unsupported(self):
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if n:
                self.rfile.read(n)
        except Exception:
            pass
        self._json(405, {'error': '不支持的方法 %s' % self.command})

    # ---------- helpers ----------
    def _send(self, code, body, ctype='application/json; charset=utf-8', extra=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code, obj, extra=None):
        self._send(code, json.dumps(obj, ensure_ascii=False), extra=extra)

    def _read_raw(self):
        te = (self.headers.get('Transfer-Encoding') or '').lower()
        if 'chunked' in te:
            parts = []
            while True:
                line = self.rfile.readline().strip()
                if not line:
                    break
                try:
                    size = int(line.split(b';')[0], 16)
                except Exception:
                    break
                if size == 0:
                    self.rfile.readline()
                    break
                parts.append(self.rfile.read(size))
                self.rfile.read(2)
            return b''.join(parts)
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    def _body(self):
        try:
            return json.loads(getattr(self, '_raw', b'') or b'{}')
        except Exception:
            return {}

    def _user(self):
        tok = cookie_of(self, 'sid')
        if not tok:
            return None
        c = db()
        row = c.execute('SELECT u.id, u.username FROM sessions s JOIN users u ON u.id = s.user_id '
                        'WHERE s.token = ? AND s.expires > ?', (tok, int(time.time()))).fetchone()
        c.close()
        return dict(row) if row else None

    # ---------- routes ----------
    def do_GET(self):
        if self.path in ('/', '/index.html'):
            return self._send(200, HTML, 'text/html; charset=utf-8',
                              extra=[('Cache-Control', 'no-store, must-revalidate')])
        if self.path.startswith('/static/'):
            name = os.path.basename(self.path)
            p = os.path.join(STATIC, name)
            if os.path.isfile(p):
                with open(p, 'rb') as f:
                    return self._send(200, f.read(), MIME.get(os.path.splitext(name)[1], 'application/octet-stream'))
            return self._json(404, {'error': 'not found'})

        if self.path == '/api/me':
            u = self._user()
            if not u:
                return self._json(401, {'error': '未登录'})
            return self._json(200, u)

        if self.path == '/api/convs':
            u = self._user()
            if not u:
                return self._json(401, {'error': '未登录'})
            c = db()
            rows = c.execute('SELECT id, title, updated FROM convs WHERE user_id = ? ORDER BY updated DESC',
                             (u['id'],)).fetchall()
            c.close()
            return self._json(200, {'convs': [dict(r) for r in rows]})

        m = re.match(r'^/api/convs/([A-Za-z0-9_-]+)$', self.path)
        if m:
            u = self._user()
            if not u:
                return self._json(401, {'error': '未登录'})
            cid = m.group(1)
            c = db()
            conv = c.execute('SELECT id, title, updated FROM convs WHERE id = ? AND user_id = ?',
                             (cid, u['id'])).fetchone()
            if not conv:
                c.close()
                return self._json(404, {'error': '会话不存在'})
            msgs = c.execute('SELECT role, content FROM msgs WHERE conv_id = ? ORDER BY id',
                             (cid,)).fetchall()
            c.close()
            return self._json(200, {'conv': dict(conv), 'messages': [dict(x) for x in msgs]})

        self._json(404, {'error': 'not found'})

    def do_POST(self):
        self._gen_acquired = False
        try:
            return self._do_post_inner()
        finally:
            if getattr(self, '_gen_acquired', False):
                gen_release()
                self._gen_acquired = False

    def _do_post_inner(self):
        # 先把请求体读干净。否则提前返回（401/403/404）会让长连接错位，
        # 下一个请求被解析成 "<body>POST /chat" 这种畸形请求行。
        self._raw = self._read_raw()
        # ---- 注册 ----
        if self.path == '/api/register':
            if not ALLOW_REGISTER:
                return self._json(403, {'error': '本站已关闭注册'})
            d = self._body()
            name = (d.get('username') or '').strip()
            pw = d.get('password') or ''
            if not re.match(r'^[A-Za-z0-9_一-龥]{3,20}$', name):
                return self._json(400, {'error': '用户名需 3–20 位字母、数字、下划线或中文'})
            if len(pw) < 6:
                return self._json(400, {'error': '密码至少 6 位'})
            salt, h = hash_pw(pw)
            c = db()
            try:
                cur = c.execute('INSERT INTO users(username, salt, hash, created) VALUES(?,?,?,?)',
                                (name, salt, h, int(time.time())))
                c.commit()
                uid = cur.lastrowid
            except sqlite3.IntegrityError:
                c.close()
                return self._json(400, {'error': '这个用户名已经存在'})
            tok = secrets.token_urlsafe(32)
            c.execute('INSERT INTO sessions(token, user_id, expires) VALUES(?,?,?)',
                      (tok, uid, int(time.time()) + SESSION_DAYS * 86400))
            c.commit(); c.close()
            return self._json(200, {'username': name}, extra=[
                ('Set-Cookie', 'sid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d' % (tok, SESSION_DAYS * 86400))])

        # ---- 登录 ----
        if self.path == '/api/login':
            ip = self.client_address[0]
            nowt = time.time()
            with LOGIN_LOCK:
                fails = [t for t in LOGIN_FAILS.get(ip, []) if nowt - t < LOGIN_WINDOW]
                LOGIN_FAILS[ip] = fails
                if len(fails) >= LOGIN_MAX_FAILS:
                    return self._json(429, {'error': '尝试次数过多，请 5 分钟后再试'})
            d = self._body()
            name = (d.get('username') or '').strip()
            pw = d.get('password') or ''
            c = db()
            row = c.execute('SELECT id, username, salt, hash FROM users WHERE username = ?', (name,)).fetchone()
            if not row:
                c.close()
                with LOGIN_LOCK:
                    LOGIN_FAILS.setdefault(ip, []).append(time.time())
                return self._json(400, {'error': '用户名或密码不对'})
            _, h = hash_pw(pw, row['salt'])
            if not secrets.compare_digest(h, row['hash']):
                c.close()
                with LOGIN_LOCK:
                    LOGIN_FAILS.setdefault(ip, []).append(time.time())
                return self._json(400, {'error': '用户名或密码不对'})
            with LOGIN_LOCK:
                LOGIN_FAILS.pop(ip, None)
            tok = secrets.token_urlsafe(32)
            c.execute('INSERT INTO sessions(token, user_id, expires) VALUES(?,?,?)',
                      (tok, row['id'], int(time.time()) + SESSION_DAYS * 86400))
            c.commit(); c.close()
            return self._json(200, {'username': row['username']}, extra=[
                ('Set-Cookie', 'sid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d' % (tok, SESSION_DAYS * 86400))])

        # ---- 退出 ----
        if self.path == '/api/logout':
            tok = cookie_of(self, 'sid')
            if tok:
                c = db()
                c.execute('DELETE FROM sessions WHERE token = ?', (tok,))
                c.commit(); c.close()
            return self._json(200, {'ok': True}, extra=[('Set-Cookie', 'sid=; Path=/; HttpOnly; Max-Age=0')])

        # ---- 新建会话 ----
        if self.path == '/api/convs':
            u = self._user()
            if not u:
                return self._json(401, {'error': '未登录'})
            cid = secrets.token_urlsafe(12).replace('-', '').replace('_', '')
            now = int(time.time() * 1000)
            c = db()
            c.execute('INSERT INTO convs(id, user_id, title, updated) VALUES(?,?,?,?)',
                      (cid, u['id'], '新对话', now))
            c.commit(); c.close()
            return self._json(200, {'conv': {'id': cid, 'title': '新对话', 'updated': now}})

        # ---- 对话流式接口 ----
        if self.path == '/chat':
            u = self._user()
            if not u:
                return self._json(401, {'error': '未登录'})
            d = self._body()
            cid = d.get('convId')
            text = (d.get('text') or '').strip()
            if not cid or not text:
                return self._json(400, {'error': '参数不完整'})
            c = db()
            conv = c.execute('SELECT id, title FROM convs WHERE id = ? AND user_id = ?',
                             (cid, u['id'])).fetchone()
            if not conv:
                c.close()
                return self._json(404, {'error': '会话不存在'})
            c.execute('INSERT INTO msgs(conv_id, role, content, created) VALUES(?,?,?,?)',
                      (cid, 'user', text, int(time.time())))
            if conv['title'] == '新对话':
                c.execute('UPDATE convs SET title = ? WHERE id = ?', (text[:18], cid))
            c.execute('UPDATE convs SET updated = ? WHERE id = ?', (int(time.time() * 1000), cid))
            c.commit()
            hist = c.execute('SELECT role, content FROM msgs WHERE conv_id = ? ORDER BY id', (cid,)).fetchall()
            c.close()

            if not gen_try_acquire():
                return self._json(429, {'error': '模型正在回答上一个问题，稍等几秒再发'})
            self._gen_acquired = True
            payload = {
                'model': MODEL,
                'messages': [{'role': r['role'], 'content': r['content']} for r in hist][-12:],
                'stream': True,
                'options': {'num_ctx': NUM_CTX, 'num_thread': NUM_THREAD,
                            'temperature': 0.7, 'num_predict': NUM_PREDICT},
                'keep_alive': KEEP_ALIVE,
            }
            # 先把响应头发给客户端，再连 Ollama。
            # 否则长提示词预填充期间（CPU 上可能超过 100 秒）一个字节都不回，
            # Cloudflare 会因为等不到响应头直接 524 掐断连接。
            self.send_response(200)
            self.send_header('Content-Type', 'application/x-ndjson; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('X-Accel-Buffering', 'no')
            self.send_header('Transfer-Encoding', 'chunked')
            self.end_headers()

            def _chunk(data):
                self.wfile.write(hex(len(data))[2:].encode() + b'\r\n' + data + b'\r\n')
                self.wfile.flush()

            box = {}

            def _upstream():
                try:
                    c2 = http.client.HTTPConnection(*OLLAMA, timeout=900)
                    c2.request('POST', '/api/chat', body=json.dumps(payload),
                               headers={'Content-Type': 'application/json'})
                    box['conn'] = c2
                    box['resp'] = c2.getresponse()
                except Exception as exc:
                    box['err'] = exc

            th = threading.Thread(target=_upstream, daemon=True)
            th.start()
            while th.is_alive():
                th.join(timeout=10)
                if th.is_alive():
                    try:
                        _chunk(b'{"heartbeat":true}\n')      # 心跳，客户端忽略
                    except Exception:
                        break

            if 'err' in box:
                try:
                    _chunk(json.dumps({'error': str(box['err'])}).encode() + b'\n')
                    self.wfile.write(b'0\r\n\r\n')
                    self.wfile.flush()
                except Exception:
                    pass
                gen_release()
                self._gen_acquired = False
                return

            resp = box['resp']
            conn = box['conn']
            acc = []
            try:
                while True:
                    chunk = resp.read1(4096)
                    if not chunk:
                        break
                    for line in chunk.split(b'\n'):
                        if not line.strip():
                            continue
                        try:
                            o = json.loads(line)
                        except Exception:
                            continue
                        if o.get('message', {}).get('content'):
                            acc.append(o['message']['content'])
                    self.wfile.write(hex(len(chunk))[2:].encode() + b'\r\n' + chunk + b'\r\n')
                    self.wfile.flush()
                self.wfile.write(b'0\r\n\r\n'); self.wfile.flush()
            except Exception:
                pass
            finally:
                try: conn.close()
                except Exception: pass
            gen_release()
            self._gen_acquired = False
            answer = ''.join(acc).strip()
            if answer:
                c = db()
                c.execute('INSERT INTO msgs(conv_id, role, content, created) VALUES(?,?,?,?)',
                          (cid, 'assistant', answer, int(time.time())))
                c.execute('UPDATE convs SET updated = ? WHERE id = ?', (int(time.time() * 1000), cid))
                c.commit(); c.close()
            return

        self._json(404, {'error': 'not found'})

    def do_PUT(self):
        self._json(405, {'error': '不支持的方法 PUT'})

    def do_PATCH(self):
        self._json(405, {'error': '不支持的方法 PATCH'})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Allow', 'GET, POST, DELETE, OPTIONS, HEAD')
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_HEAD(self):
        if self.path in ('/', '/index.html'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(HTML.encode())))
            self.end_headers()
            return
        self.send_response(404)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_DELETE(self):
        m = re.match(r'^/api/convs/([A-Za-z0-9_-]+)$', self.path)
        if not m:
            return self._json(404, {'error': 'not found'})
        u = self._user()
        if not u:
            return self._json(401, {'error': '未登录'})
        cid = m.group(1)
        c = db()
        c.execute('DELETE FROM msgs WHERE conv_id IN (SELECT id FROM convs WHERE id = ? AND user_id = ?)',
                  (cid, u['id']))
        c.execute('DELETE FROM convs WHERE id = ? AND user_id = ?', (cid, u['id']))
        c.commit(); c.close()
        return self._json(200, {'ok': True})


http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
