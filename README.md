# 将云端助手（Gemini 网页端与 App）接入本地执行与 Colab 工作流（最小可复现仓库）

这是一套精简、已脱敏、可复现的最小示例仓库，用于演示如何将云端助手（如 Gemini 网页端与手机 App）通过受控 MCP 入口连接到本地文件读写与命令执行能力，并以 Colab 算力任务调度与闭环回收为例。仓库不包含任何视频制作流水线、私有域名/端口、密钥或第三方私有项目依赖。

---

## 一、最小可复现路线

1. **本地启动 MCP 服务并暴露公网 HTTPS 入口**
   - 在本机启动 MCP 服务端，监听本地端口并提供工作区文件读写、目录检索与受控命令执行工具；
   - 使用 HTTPS 隧道将本地 MCP 入口映射为公网可访问地址，独立分配端口避免与已有服务冲突，并开启鉴权校验。
2. **Gemini 网页端连接、App 同步与安全边界**
   - 在 Gemini 网页端连接器中填入公网 HTTPS MCP 地址并完成授权绑定；同一账号下，网页端配置完成后手机 Gemini App 也可同步调用；
   - 在服务端侧限定允许访问的工作区目录（拒绝越权路径）、维护命令白名单，并对高危写改或命令执行保留确认门禁。
3. **命令传输与 Colab 无头闭环调用**
   - 云端模型发起 `Tool Call` → 经加密通道传至本地 MCP 服务 → 本地执行读写或命令并返回输出；
   - 涉及 Colab 远端计算时，本地先准备好脚本与参数，无头触发运行（避免脚本中写交互式挂载），结合错误日志定向修复与限次重跑，结束后及时释放算力并将结果回写本地或云盘。

---

## 二、仓库文件说明

* `mcp_local_bridge.py` — 最小化工作区边界校验、文件读写工具示例与限次重试闭环骨架脚本。
* `mcp.example.json` — 已脱敏的 MCP 服务端与安全边界示例配置。
* `README.md` — 仓库中文说明文档。

---

## 三、本地自检与推送公开仓库

1. **本机快速自检边界与示例工具**：

```bash
python mcp_local_bridge.py --config mcp.example.json --check-boundary
```

2. **首次提交并推送到 GitHub 公开仓库（Public）**：

```powershell
git config user.name "你的名字或GitHub用户名"
git config user.email "你的邮箱或GitHub提供的noreply邮箱"
git add .
git commit -m "feat: minimal MCP local execution and Colab workflow"
gh repo create gemini-mcp-local-colab-starter --public --source=. --remote=origin --push
```
