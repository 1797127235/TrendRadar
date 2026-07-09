# TrendRadar Web UI —— 可视化配置中心

通过浏览器图形化管理 TrendRadar 的配置（RSS 订阅源、热榜平台、关键词），
改完**下次定时任务自动生效**，无需重启容器，也无需手改 YAML 文件。

## 它解决什么问题

原来增删一个 RSS 订阅源或关键词，需要：

1. SSH 登录服务器
2. `nano config/config.yaml`，手动编辑 YAML
3. 注意缩进、引号、注释别删错

现在：浏览器打开 Web UI → 表单操作 → 保存。完成。

## 快速部署

Web UI 是独立的第三个容器 `trendradar-web`，与 `trendradar`（推送）、`trendradar-mcp`（AI 分析）并列。

### 1. 设置密码

编辑 `docker/.env`，填入访问密码（**必填**，配置含敏感信息，不裸奔）：

```ini
WEB_UI_PASSWORD=your-strong-password-here
```

可选：

```ini
# 远程访问需改 0.0.0.0（强烈建议配合 nginx 反代 + HTTPS）
# WEB_UI_HOST=127.0.0.1
# WEB_UI_PORT=8088
# JWT 密钥（留空则每次重启随机生成，重启后需重新登录；建议固定）
# WEB_UI_JWT_SECRET=
```

### 2. 启动

```bash
cd docker

# 方式 A：本地构建（首次或改了代码）
docker compose -f docker-compose-build.yml up -d trendradar-web

# 方式 B：拉取镜像
docker compose up -d trendradar-web
```

### 3. 访问

```bash
# 本机访问（默认绑定 127.0.0.1）
http://localhost:8088
```

远程访问推荐用 SSH 隧道：

```bash
ssh -L 8088:localhost:8088 user@你的服务器IP
# 然后本地浏览器开 http://localhost:8088
```

## 功能

| 页面 | 能做什么 |
|:---|:---|
| **概览** | 版本信息、数据统计、环境变量覆盖清单 |
| **RSS 订阅** | 增删改订阅源、启停、排序、测试 URL 可达性、全局新鲜度设置 |
| **热榜平台** | 增删改平台、启停、排序、API 地址配置 |
| **关键词** | 分组化管理：增删词组/词条，支持普通/必须(+)/排除(!)、正则、别名、限数 |
| **推送渠道** | 9 个渠道（飞书/钉钉/企微/Telegram/邮件/ntfy/Bark/Slack/通用Webhook）配置；敏感字段掩码显示；环境变量覆盖徽标 |
| **AI 配置** | 模型（model/api_key/api_base）、分析、翻译、智能筛选参数；ai_interests.txt 兴趣描述编辑 |
| **报告与调度** | 报告模式、筛选方式（关键词/AI）、调度预设、显示区域排序与开关、独立展示区配置、手动触发抓取 |

## 设计要点

- **保注释写入**：用 `ruamel.yaml` round-trip 模式，config.yaml 的注释、空行、键顺序完整保留。
- **关键词保结构**：frequency_words.txt 自写解析器，文件顶部的语法教学注释和组间横幅纹丝不动。
- **原子写入**：所有写操作先写临时文件再 `os.replace`，杜绝半写文件损坏。
- **环境变量感知**：概览页显示哪些字段被 `.env` 环境变量覆盖（这些字段在 Web UI 改不生效）。
- **无需重启**：trendradar 容器每次 cron 都重新读配置，Web UI 改完自动生效。

## 开发

### 本地开发（前后端热重载）

```bash
# 终端 1：启动后端
WEB_UI_PASSWORD=devpass WEB_UI_PORT=8088 python -m web_ui.server --reload

# 终端 2：启动前端（Vite 代理 /api 到 8088）
cd web_frontend
npm install
npm run dev
# 访问 http://localhost:5173
```

### 构建前端

```bash
cd web_frontend
npm run build
# 产物自动输出到 web_ui/static/dist/
```

## 架构

```
浏览器 ──HTTP──> trendradar-web (FastAPI + Vue3 静态前端)
                     │
                     ├──读写──> config/ (可写挂载)
                     │           ↓ 下次 cron 自动读取
                     │      trendradar 容器 (config 只读)
                     └──只读──> output/
```

- **后端**：`web_ui/`（FastAPI + ruamel.yaml + JWT 鉴权）
- **前端**：`web_frontend/`（Vue3 + Vite + Element Plus + Pinia），构建产物在 `web_ui/static/dist/`
- **配置读取**：直接读写 config.yaml / frequency_words.txt，与主程序共享同一份文件
