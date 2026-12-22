# -*- coding: utf-8 -*-
"""
网址批量采集工具（原型）
FastAPI 后端：提供关键词检索接口，托管前端单页。
检索层可插拔：默认头条网页解析，可选 360 / 必应网页解析 / 百度 / Bing 官方 API / DuckDuckGo。
"""
import asyncio
import re
from typing import List, Dict, Any
from urllib.parse import urlparse, parse_qs

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# ----------------------------------------------------------------------------
# 检索层：可替换为其它数据源（Bing / 百度官方 API / 本地网址库等）
# ----------------------------------------------------------------------------

def _search_baidu(keyword: str, max_results: int) -> List[Dict[str, Any]]:
    """
    百度网页解析源（预热会话模式）。
    容器 IP 直连搜索页常被验证码墙拦截；先 GET 首页拿到 Cookie、带上完整浏览器头，
    再进入搜索页，可显著降低被风控概率。结果链接为 baidu.com/link?url= 跳转地址，
    复用同一会话跟随重定向解析真实 URL。
    """
    import requests
    from lxml import html as lxml_html

    desktop_ua = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    headers = {
        "User-Agent": desktop_ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": "https://www.baidu.com/",
        "sec-fetch-dest": "document",
        "sec-fetch-mode": "navigate",
        "sec-fetch-site": "same-origin",
        "upgrade-insecure-requests": "1",
    }
    sess = requests.Session()
    # 预热：先访问首页写入 Cookie，再请求搜索结果页
    sess.get("https://www.baidu.com/", headers=headers, timeout=12)
    resp = sess.get(
        "https://www.baidu.com/s",
        params={"wd": keyword, "rn": max_results},
        headers=headers,
        timeout=12,
    )
    resp.raise_for_status()
    tree = lxml_html.fromstring(resp.text)

    results: List[Dict[str, Any]] = []
    for h3 in tree.xpath('//h3/a'):
        title = "".join(h3.xpath('.//text()')).strip()
        href = "".join(h3.xpath('./@href')).strip()
        if not href:
            continue
        if href.startswith("/"):
            href = "https://www.baidu.com" + href

        container = h3.xpath(
            './ancestor::div[contains(@class,"result") or '
            'contains(@class,"c-container")][1]'
        )
        desc = ""
        if container:
            desc = "".join(container[0].xpath(
                './/div[contains(@class,"c-abstract")]//text() | '
                './/span[contains(@class,"content-right")]//text() | '
                './/span[contains(@class,"general")]//text()'
            )).strip()

        # 解析跳转链接的真实地址（复用预热会话，失败则保留跳转链接）
        real_url = href
        if "baidu.com/link" in href:
            try:
                redir = sess.get(href, headers=headers, timeout=8, allow_redirects=True)
                real_url = redir.url
            except Exception:
                pass

        # 过滤百度站内图片/视频/笔记等特殊跳转页，只保留外部文章链接
        if re.search(
            r"(image\.baidu\.com|baidu\.com/sf/|baidu\.com/s\?[^\"']*pd=)",
            real_url,
        ):
            continue

        results.append({
            "title": title,
            "url": real_url,
            "description": desc,
            "source": "baidu",
        })
        if len(results) >= max_results:
            break
    return results


def _search_toutiao(keyword: str, max_results: int) -> List[Dict[str, Any]]:
    """
    头条搜索网页解析源（容器内中文检索可用，免密钥）。
    结果链接为站内 /search/jump 跳转，其 url= 参数编码了目标地址，解码后使用。
    """
    import requests
    from lxml import html as lxml_html

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    resp = requests.get(
        "https://so.toutiao.com/search/",
        params={"keyword": keyword},
        headers=headers,
        timeout=12,
    )
    resp.raise_for_status()
    tree = lxml_html.fromstring(resp.text)

    results: List[Dict[str, Any]] = []
    for a in tree.xpath('//a[contains(@class,"title")]'):
        title = "".join(a.xpath('.//text()')).strip()
        href = "".join(a.xpath('./@href')).strip()
        if not href:
            continue

        target = href
        jump_qs = parse_qs(urlparse(href).query)
        if jump_qs.get("url"):
            target = jump_qs["url"][0]
        elif not href.startswith("http"):
            target = "https://so.toutiao.com" + href

        # zlink 包装内的 h5_url 即每条对应的真实文章/外链地址，二次解析取出
        inner_qs = parse_qs(urlparse(target).query)
        if inner_qs.get("h5_url"):
            target = inner_qs["h5_url"][0]

        card = a.xpath('./ancestor::div[1]')
        desc = ""
        if card:
            desc = "".join(
                card[0].xpath('.//p//text() | .//*[contains(@class,"abstract")]//text()')
            ).strip()

        results.append({
            "title": title,
            "url": target,
            "description": desc,
            "source": "toutiao",
        })
        if len(results) >= max_results:
            break
    return results


def _search_360(keyword: str, max_results: int) -> List[Dict[str, Any]]:
    """
    360 搜索移动端解析源。
    桌面端 www.so.com 在容器 IP 下常被「访问异常」反爬墙拦截；移动端 m.so.com 风控较松，
    结果块为 div/li.res-list，标题锚点走 m.so.com/jump?u=<编码真实地址>，解码 u= 即得外链。
    排除推荐、相关搜索、问答、反馈等非结果块。
    """
    import requests
    from lxml import html as lxml_html

    mobile_ua = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
    )
    headers = {
        "User-Agent": mobile_ua,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://m.so.com/",
        "sec-fetch-dest": "document",
        "sec-fetch-mode": "navigate",
        "sec-fetch-site": "same-origin",
    }
    resp = requests.get(
        "https://m.so.com/s",
        params={"q": keyword},
        headers=headers,
        timeout=12,
    )
    resp.raise_for_status()
    tree = lxml_html.fromstring(resp.text)

    # 非结果块特征：推荐 / 相关搜索 / 反馈 / 问答更多等
    exclude_marks = (
        "recommend", "rel-rec", "related", "guide-rel", "feedback", "out-rel",
        "waterflow", "rel-search", "mso-rec", "mso-guide", "rec-nlp",
    )

    results: List[Dict[str, Any]] = []
    blocks = tree.xpath(
        '//div[contains(@class,"res-list")] | //li[contains(@class,"res-list")]'
    )
    for block in blocks:
        cls = " ".join(block.xpath('./@class'))
        if any(mark in cls for mark in exclude_marks):
            continue

        anchor = block.xpath('.//a[contains(@href,"/jump?u=")] | .//a[@href]')
        if not anchor:
            continue
        a = anchor[0]
        href = a.get("href", "").strip()
        title = "".join(a.xpath('.//text()')).strip()
        if not title or not href:
            continue

        real_url = href
        qs = parse_qs(urlparse(href).query)
        if qs.get("u"):
            real_url = qs["u"][0]
        elif not href.startswith("http"):
            real_url = "https://m.so.com" + href

        desc = "".join(block.xpath(
            './/div[contains(@class,"summary")]//text() | '
            './/p[contains(@class,"summary")]//text() | '
            './/p[contains(@class,"g-ellipsis2")]//text()'
        )).strip()

        results.append({
            "title": title,
            "url": real_url,
            "description": desc,
            "source": "360",
        })
        if len(results) >= max_results:
            break
    return results


def _search_bing_web(keyword: str, max_results: int) -> List[Dict[str, Any]]:
    """
    必应网页解析源（备选，英文查询效果好；中文可能被拆词）。
    解析搜索结果页的 b_algo 条目；受必应页面结构/反爬影响，结构变动时需调整 XPath。
    """
    import requests
    from lxml import html as lxml_html

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    resp = requests.get(
        "https://www.bing.com/search",
        params={"q": keyword, "count": max_results, "setlang": "zh-CN"},
        headers=headers,
        timeout=12,
    )
    resp.raise_for_status()
    tree = lxml_html.fromstring(resp.text)

    results: List[Dict[str, Any]] = []
    for item in tree.xpath('//li[@class="b_algo"]'):
        title = "".join(item.xpath('.//h2/a//text()')).strip()
        url = "".join(item.xpath('.//h2/a/@href')).strip()
        desc = "".join(item.xpath('.//p//text()')).strip()
        if not url:
            continue
        results.append({
            "title": title,
            "url": url,
            "description": desc,
            "source": "bing-web",
        })
        if len(results) >= max_results:
            break
    return results


def _search_ddg(keyword: str, max_results: int) -> List[Dict[str, Any]]:
    """DuckDuckGo 免费聚合检索（ddgs 库）。部分网络环境下不可达，仅作可选源。"""
    from ddgs import DDGS  # 延迟导入，未安装时后端仍可启动

    results: List[Dict[str, Any]] = []
    with DDGS() as ddgs:
        for item in ddgs.text(keyword, max_results=max_results):
            results.append({
                "title": (item.get("title") or "").strip(),
                "url": (item.get("href") or "").strip(),
                "description": (item.get("body") or "").strip(),
                "source": "duckduckgo",
            })
    return results


def _search_bing_api(keyword: str, max_results: int) -> List[Dict[str, Any]]:
    """
    预留：Bing Web Search API 接入位。
    申请密钥后填入 BING_API_KEY，并在 .env / 环境变量中配置 BING_ENDPOINT。
    """
    import os
    import requests

    api_key = os.environ.get("BING_API_KEY", "").strip()
    endpoint = os.environ.get(
        "BING_ENDPOINT", "https://api.bing.microsoft.com/v7.0/search"
    ).strip()
    if not api_key:
        raise RuntimeError("未配置 BING_API_KEY，无法使用 Bing 数据源")

    headers = {"Ocp-Apim-Subscription-Key": api_key}
    params = {"q": keyword, "count": max_results, "setlang": "zh-CN"}
    resp = requests.get(endpoint, headers=headers, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()

    results: List[Dict[str, Any]] = []
    for item in data.get("webPages", {}).get("value", []):
        results.append({
            "title": (item.get("name") or "").strip(),
            "url": (item.get("url") or "").strip(),
            "description": (item.get("snippet") or "").strip(),
            "source": "bing",
        })
    return results


SEARCH_PROVIDERS = {
    "toutiao": _search_toutiao,
    "360": _search_360,
    "bing-web": _search_bing_web,
    "baidu": _search_baidu,
    "bing": _search_bing_api,
    "duckduckgo": _search_ddg,
}


def _normalize_url(url: str) -> str:
    """去掉跟踪参数与末尾斜杠，便于去重。"""
    if not url:
        return ""
    url = re.sub(r"#.*$", "", url)
    url = re.sub(r"[?&](utm_[^&]+|spm=[^&]+|from=[^&]+)", "", url)
    return url.rstrip("/")


def search_one(
    keyword: str,
    max_results: int = 20,
    provider: str = "toutiao",
) -> Dict[str, Any]:
    """检索单个关键词，返回去重后的结果。"""
    provider_fn = SEARCH_PROVIDERS.get(provider, _search_toutiao)
    try:
        raw = provider_fn(keyword, max_results)
    except Exception as exc:  # 数据源异常不中断整批，单条记录错误
        return {"keyword": keyword, "ok": False, "error": str(exc), "results": []}

    seen: set[str] = set()
    deduped: List[Dict[str, Any]] = []
    for item in raw:
        norm = _normalize_url(item["url"])
        if not norm or norm in seen:
            continue
        seen.add(norm)
        item["normalized_url"] = norm
        deduped.append(item)
    return {"keyword": keyword, "ok": True, "error": "", "results": deduped}


# ----------------------------------------------------------------------------
# FastAPI 应用
# ----------------------------------------------------------------------------

app = FastAPI(title="网址批量采集工具", version="0.1.0")

STATIC_DIR = "static"


class CollectRequest(BaseModel):
    keywords: List[str]
    max_results: int = 20
    provider: str = "toutiao"
    delay: float = 0.8  # 每个关键词之间的间隔（秒），避免触发限流


@app.get("/", response_class=HTMLResponse)
async def index():
    with open(f"{STATIC_DIR}/index.html", encoding="utf-8") as f:
        return HTMLResponse(f.read())


@app.post("/api/collect")
async def collect(req: CollectRequest):
    """批量关键词采集。关键词去空、去重后串行检索，附带限速。"""
    keywords = []
    seen_kw = set()
    for kw in req.keywords:
        kw = (kw or "").strip()
        if kw and kw not in seen_kw:
            seen_kw.add(kw)
            keywords.append(kw)

    if not keywords:
        raise HTTPException(status_code=400, detail="请至少输入一个关键词")
    if len(keywords) > 50:
        raise HTTPException(status_code=400, detail="单次最多 50 个关键词（原型限制）")

    outputs: List[Dict[str, Any]] = []
    loop = asyncio.get_event_loop()
    for idx, kw in enumerate(keywords):
        # 同步检索函数放到线程池，避免阻塞事件循环
        result = await loop.run_in_executor(
            None, search_one, kw, req.max_results, req.provider
        )
        outputs.append(result)
        # 批量场景下的限速间隔（最后一个不等待）
        if idx < len(keywords) - 1 and req.delay > 0:
            await asyncio.sleep(req.delay)

    total = sum(len(r["results"]) for r in outputs)
    return {"total": total, "items": outputs}


@app.get("/api/health")
async def health():
    return {"status": "ok", "providers": list(SEARCH_PROVIDERS.keys())}


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
