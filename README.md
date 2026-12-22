# 网址批量采集工具（URL Collector）

输入关键词，批量采集相关网站的**标题、网址、摘要**，在网页表格中展示并可导出 CSV。Python（FastAPI）后端 + 单页前端，支持本地运行与群晖 Docker 部署。

## 功能

- 单个 / 批量关键词（换行、逗号、空格、顿号分隔均可）
- 每个关键词可设置返回条数、词间限速间隔
- 结果按规范化网址自动去重
- 一键导出 CSV（带 BOM，Excel 打开中文不乱码）
- 多数据源可切换：头条搜索（默认，容器内中文可用）、360 搜索（移动端入口）、必应网页解析（英文/备选）、百度网页解析（预热会话绕验证码）、Bing 官方 API（可选）、DuckDuckGo（可选）

## 目录结构

```
url-collector/
├── app.py              # FastAPI 后端：检索接口 + 页面托管
├── requirements.txt
├── Dockerfile          # 容器镜像构建
├── docker-compose.yml  # 群晖 Container Manager 项目编排
├── .env.example        # 环境变量模板（Bing API 密钥等）
├── static/
│   ├── index.html
│   ├── app.css
│   └── app.js
└── README.md
```

## 一、本地运行

### 1. 安装依赖

```powershell
cd url-collector
python -m pip install -r requirements.txt
```

### 2. 启动服务

```powershell
python app.py
```

浏览器打开：<http://127.0.0.1:8000>

## 二、部署到群晖（Container Manager / Docker）

### 方式 A：docker-compose（推荐）

1. 把整个 `url-collector` 文件夹上传到群晖，例如 `/volume1/docker/url-collector`。
2. 在 **Container Manager → 项目** 中新建项目，选择该文件夹，使用 `docker-compose.yml`；
   或 SSH 到群晖执行：

```bash
cd /volume1/docker/url-collector
docker compose up -d --build
```

3. 端口映射默认为 `8000:8000`，如被占用可在 `docker-compose.yml` 左侧改端口。
4. 访问：`http://群晖IP:8000`（外网访问需在路由器/反代中另行配置）。

### 方式 B：手动构建镜像

```bash
cd /volume1/docker/url-collector
docker build -t url-collector:latest .
docker run -d --name url-collector --restart unless-stopped -p 8000:8000 url-collector:latest
```

### 可选：Bing 官方 API

1. 复制 `.env.example` 为 `.env`，填入 `BING_API_KEY`。
2. 页面「数据源」选择 **Bing Web Search API**。

## 三、接口说明

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 前端页面 |
| POST | `/api/collect` | 批量采集，请求体见下 |
| GET | `/api/health` | 健康检查与可用数据源 |

`POST /api/collect` 请求体示例：

```json
{
  "keywords": ["群晖 Docker", "Home Assistant 摄像头"],
  "max_results": 20,
  "provider": "toutiao",
  "delay": 0.8
}
```

`provider` 可选：`toutiao` / `360` / `bing-web` / `baidu` / `bing` / `duckduckgo`。

## 四、上传 GitHub

```bash
git init
git add .
git commit -m "feat: 网址批量采集工具原型（FastAPI + 单页前端，多数据源）"
# 在 GitHub 新建空仓库后，关联并推送：
git remote add origin https://github.com/<你的账号>/url-collector.git
git branch -M main
git push -u origin main
```

## 说明与限制

- 网页解析源（头条/360/必应/百度）用于个人原型与小批量使用，**可能受反爬、页面结构变动、频率限制影响**；服务器/容器 IP 更容易触发验证码或空结果墙。百度采用「先访问首页拿 Cookie 再搜索」的预热会话，360 走移动端 `m.so.com` 入口以降低风控；如某数据源结果为空或字段错位，需检查对应页面结构或切换数据源。
- 不同数据源在不同网络下可用性不同：容器内默认头条；百度预热会话、360 移动端在容器内可尝试；英文检索可改用必应。追求稳定中文结果建议接入 Bing 等官方搜索 API。
- 浏览器前端受 CORS 限制不能直接爬取搜索引擎，因此由后端代为检索，属于正常设计。
- 采集请遵守目标站点的 robots 协议与相关法律法规；商用或大规模采集请使用官方授权接口。
