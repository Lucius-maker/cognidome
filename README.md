# CogniDome

一个跑在自己机器上的大模型聊天界面。Python 标准库写就，零第三方依赖，单文件服务端 + 单页前端。

界面参考 DeepSeek 网页版：左侧会话列表按时间分组，右侧流式对话，支持完整 Markdown。

> ### 关于本仓库
>
> **本仓库只包含网页源码**——服务端与前端界面。
>
> 模型权重、训练数据、模型授权均不在本仓库内，也不随本仓库分发。
>
> **想直接使用 CogniDome，请访问：<https://cognidome.282844.xyz>**

---

## 特性

**对话**
- 流式输出，逐字呈现
- 完整 Markdown：标题、列表、表格、引用、任务列表、分割线
- 代码块语法高亮，悬停复制
- 数学公式（KaTeX）：`$行内$` 与 `$$块级$$`
- XSS 防护（DOMPurify）

**账号**
- 注册 / 登录 / 退出
- 密码 PBKDF2-SHA256（20 万次迭代 + 随机盐），数据库不存明文
- 会话 Cookie：`HttpOnly` + `SameSite=Lax`
- 对话历史存服务端 SQLite，换浏览器不丢

**防护**
- 登录失败限流（同 IP 5 分钟 10 次）
- 生成互斥：同时只跑一个回答，其余返回 429
- 可一键关闭注册（`COGNI_ALLOW_REGISTER=0`）

**依赖**
- 服务端：Python 3.9+ 标准库
- 前端：`marked` / `DOMPurify` / `highlight.js` 已内置在 `static/`，KaTeX 走 CDN

---

## 快速开始

### 1. 准备模型

本仓库不含模型，用你本地已有的任意 Ollama 模型即可：

```bash
ollama pull qwen2.5:7b           # 或你本地已有的任意模型
```

如果机器 CPU 较弱，建议限制线程和上下文（见 `Modelfile.example`）：

```bash
ollama create my-model -f Modelfile.example
```

### 2. 启动

```bash
python3 server.py
```

打开 <http://127.0.0.1:7860>，注册一个账号即可使用。

### 3. 反向代理（可选）

想让公网访问，推荐 Cloudflare Tunnel，不需要公网 IP 和端口映射：

```bash
cloudflared tunnel create cognidome
cloudflared tunnel route dns cognidome chat.example.com
cloudflared tunnel run cognidome
```

`ingress` 指向 `http://127.0.0.1:7860` 即可。

---

## 配置

全部通过环境变量，都带默认值，不配也能跑。

| 变量 | 默认值 | 说明 |
|---|---|---|
| `COGNI_PORT` | `7860` | 监听端口（只绑 `127.0.0.1`） |
| `COGNI_DB` | `./data.db` | SQLite 路径 |
| `COGNI_OLLAMA_HOST` | `127.0.0.1` | Ollama 地址 |
| `COGNI_OLLAMA_PORT` | `11434` | Ollama 端口 |
| `COGNI_MODEL` | `cognidome-safe` | 模型名 |
| `COGNI_NUM_CTX` | `4096` | 上下文长度 |
| `COGNI_NUM_THREAD` | `8` | 推理线程数 |
| `COGNI_NUM_PREDICT` | `512` | 单次最大输出 token |
| `COGNI_KEEP_ALIVE` | `30m` | 模型驻留内存时长 |
| `COGNI_ALLOW_REGISTER` | `1` | 设为 `0` 关闭注册 |

示例：

```bash
COGNI_PORT=8080 COGNI_MODEL=qwen2.5:7b COGNI_ALLOW_REGISTER=0 python3 server.py
```

---

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/` | 前端页面 |
| `POST` | `/api/register` | 注册 |
| `POST` | `/api/login` | 登录 |
| `POST` | `/api/logout` | 退出 |
| `GET` | `/api/me` | 当前用户 |
| `GET` | `/api/convs` | 会话列表 |
| `POST` | `/api/convs` | 新建会话 |
| `GET` | `/api/convs/<id>` | 会话详情 |
| `DELETE` | `/api/convs/<id>` | 删除会话 |
| `POST` | `/chat` | 流式对话（NDJSON） |

除 `/`、`/api/register`、`/api/login` 外均需登录。

---

## 安全说明

- 默认只监听 `127.0.0.1`，**没有**做公网加固之外的任何事。暴露到公网前请确认：
  - 已设置强密码
  - 视情况关闭注册
  - 通过 HTTPS 访问（Cloudflare Tunnel 自带）
- 没有找回密码功能（本地无邮件服务）。忘了密码只能直接改库。
- 没有 CSRF token。当前依赖 `SameSite=Lax`，如果你的使用场景敏感，请自行补充。

---

## 已知限制

- 单机单进程，SQLite 直连，不适合高并发
- 推理速度取决于硬件；CPU 上是「能用」级别，不是「好用」
- KaTeX 从 CDN 加载，纯离线环境公式不渲染
- 没有多语言界面

---

## 目录

```
server.py            服务端（HTTP + 鉴权 + 流式转发 + SQLite）
static/              前端静态资源与图标
Modelfile.example    Ollama 模型配置示例
```

---

## 许可证

MIT

## 贡献者说明

Claude（Anthropic）不是本仓库的贡献者。GitHub 贡献者列表中可能出现的 Claude 条目，来自早期提交里的 `Co-Authored-By` 元数据（该提交已在后续提交中重写移除），是 GitHub 按旧提交信息生成的显示，并非实际代码贡献。本仓库代码均由 Lucius-maker 编写。
