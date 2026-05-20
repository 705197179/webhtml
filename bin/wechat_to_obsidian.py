#!/usr/bin/env python3
"""
WeChat Article to Obsidian Converter Demo
微信公众号文章 → Markdown → Obsidian 0-INBOX

Demo 目录结构：
- bin/wechat_to_obsidian.py
- config.json
- config.local.json.example
- tags_keyword_map.json
- 0-INBOX/
"""

from __future__ import annotations

import sys
import os
import re
import json
import argparse
from datetime import datetime

# Windows 控制台默认 GBK 时，emoji/中文输出可能报 UnicodeEncodeError。
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify

from ai_agent import is_ai_enabled, analyze_article

# ==================== 路径 ====================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(SCRIPT_DIR)


# ==================== 内置默认配置（仅作结构性兜底）====================

DEFAULT_CONFIG: dict = {
    "obsidian": {
        "vault_path": SKILL_DIR,
        "inbox_dir": "0-INBOX",
    },
    "fetching": {
        "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 MicroMessenger/8.0",
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "accept_language": "zh-CN,zh;q=0.9,en;q=0.8",
        "timeout": 30,
    },
    "failure": {
        "min_content_chars": 2000,
        "warn_content_chars": 5000,
        "on_failure": "save_link_stub",
    },
    "tags": {
        "default": ["inbox", "article"],
        "preserve_case": [],
        "auto_tag": True,
    },
    "noise_patterns": [],
}


# ==================== JSON 配置加载 ====================


def deep_merge(base: dict, override: dict) -> dict:
    """深度合并，override 覆盖 base 中的同名键。"""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_json_config() -> dict:
    """加载 config.json，config.local.json 深度覆盖。"""
    config = DEFAULT_CONFIG.copy()

    config_path = os.path.join(SKILL_DIR, "config.json")
    local_path = os.path.join(SKILL_DIR, "config.local.json")

    for path in [config_path, local_path]:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    override = json.load(f)
                # 移除 _说明 等元数据键
                override = {k: v for k, v in override.items() if not k.startswith("_")}
                config = deep_merge(config, override)
            except (json.JSONDecodeError, OSError) as e:
                print(f"⚠️ 配置文件解析失败: {path} — {e}", file=sys.stderr)

    return config


def load_keyword_map() -> dict:
    """加载 tags_keyword_map.json，.local.json 追加合并。"""
    keyword_map = {"keyword_tags": {}}

    base_path = os.path.join(SKILL_DIR, "tags_keyword_map.json")
    local_path = os.path.join(SKILL_DIR, "tags_keyword_map.local.json")

    for path in [base_path, local_path]:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                keyword_map["keyword_tags"].update(data.get("keyword_tags", {}))
            except (json.JSONDecodeError, OSError) as e:
                print(f"⚠️ 关键词映射解析失败: {path} — {e}", file=sys.stderr)

    return keyword_map


# ==================== 标签处理 ====================


def normalize_tag(tag: str, preserve_case: list[str]) -> str:
    """按规范格式化单个标签。"""
    if tag in preserve_case:
        return tag
    # 含中文 → 原样保留
    if re.search(r"[\u4e00-\u9fff]", tag):
        return tag
    # 英文 → 全小写 + 空格替换为连字符
    return tag.lower().replace(" ", "-")


def _keyword_matches(keyword: str, content: str) -> bool:
    """ASCII 关键词用词边界匹配；含非 ASCII（如中文）用子串匹配。"""
    if re.search(r"[^\x00-\x7f]", keyword):
        return keyword in content
    pattern = r"(?<![A-Za-z0-9])" + re.escape(keyword) + r"(?![A-Za-z0-9])"
    return bool(re.search(pattern, content, re.IGNORECASE))


def auto_tag(content: str, keyword_map: dict, preserve_case: list[str]) -> list[str]:
    """基于关键词匹配，自动推荐标签（已规范化）。"""
    tags = set()
    for keyword, keyword_tags in keyword_map.get("keyword_tags", {}).items():
        if _keyword_matches(keyword, content):
            for t in keyword_tags:
                tags.add(normalize_tag(t, preserve_case))
    return sorted(tags)


def build_tags(default_tags: list[str], auto_tags: list[str]) -> list[str]:
    """合并默认标签 + 自动标签，去重，默认标签在前。"""
    result = list(default_tags)
    for t in auto_tags:
        if t not in result:
            result.append(t)
    return result


# ==================== 工具函数 ====================


def sanitize_filename(name: str, max_length: int = 80) -> str:
    """清理文件名中的非法字符。"""
    name = re.sub(r'[<>:"/\\|?*]', "_", name)
    name = re.sub(r"_+", "_", name)
    name = name.strip().strip(".").strip("_")
    return name[:max_length] if len(name) > max_length else name


def fetch_page(url: str, config: dict) -> str:
    """抓取页面 HTML。"""
    fc = config["fetching"]
    resp = requests.get(
        url,
        headers={
            "User-Agent": fc["user_agent"],
            "Accept": fc["accept"],
            "Accept-Language": fc["accept_language"],
        },
        timeout=fc["timeout"],
    )
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text


def html_to_md(html_content: str) -> str:
    """HTML → Markdown（仅移除 script/style 标签和行内 style 属性）。"""
    soup = BeautifulSoup(html_content, "html.parser")
    for tag in soup.find_all(["script", "style"]):
        tag.decompose()
    for tag in soup.find_all(style=True):
        del tag["style"]
    return markdownify(str(soup), heading_style="ATX", bullets="-")


def clean_noise(text: str, patterns: list[str]) -> str:
    """清理微信文章噪音。"""
    compiled = [re.compile(p) for p in patterns]
    lines = text.split("\n")
    cleaned = []
    for line in lines:
        stripped = line.strip()
        if any(p.search(stripped) for p in compiled):
            continue
        if stripped == "" and cleaned and cleaned[-1] == "":
            continue
        cleaned.append(line)
    return "\n".join(cleaned)


_YAML_SPECIAL = re.compile(r'[,\[\]\{\}:&*#?|<>=!%@`\n\r\t]')


def _yaml_quoted(s: str) -> str:
    """JSON-encode for use as a YAML double-quoted scalar (safe escaping)."""
    return json.dumps(s, ensure_ascii=False)


def _yaml_tag(tag: str) -> str:
    """Quote a flow-array element only when it contains YAML-special chars."""
    if not tag or _YAML_SPECIAL.search(tag) or tag != tag.strip():
        return _yaml_quoted(tag)
    return tag


def build_frontmatter(
    title: str,
    source_url: str,
    author: str = "",
    publish_date: str = "",
    tags: list[str] | None = None,
) -> str:
    """构建 YAML frontmatter。"""
    today = datetime.now().strftime("%Y-%m-%d")
    if tags is None:
        tags = ["inbox", "article"]
    fm = [
        "---",
        f"title: {_yaml_quoted(title)}",
        f"source_url: {_yaml_quoted(source_url)}",
        "platform: wechat",
    ]
    if author:
        fm.append(f"author: {_yaml_quoted(author)}")
    fm.append(f"publish_date: {_yaml_quoted(publish_date or today)}")
    fm.extend(
        [
            f"saved_date: {today}",
            "tags: [" + ", ".join(_yaml_tag(t) for t in tags) + "]",
            "---",
            "",
        ]
    )
    return "\n".join(fm)


def replace_frontmatter_tags(markdown: str, tags: list[str]) -> str:
    """Replace the frontmatter tags line after AI adds more tags."""
    new_tags_line = "tags: [" + ", ".join(_yaml_tag(t) for t in tags) + "]"
    return re.sub(r"(?m)^tags:\s*\[.*\]$", new_tags_line, markdown, count=1)


# ==================== 微信文章解析 ====================


def _extract_js_string(html: str, var_names: list[str]) -> str:
    """从微信页面脚本变量里提取字符串，兼容单双引号。"""
    for var in var_names:
        pattern = rf"var\s+{re.escape(var)}\s*=\s*(['\"])(.*?)\1"
        m = re.search(pattern, html, re.S)
        if m:
            return m.group(2).strip().replace("\\x26", "&")
    return ""


def parse_wechat(html: str) -> dict:
    """解析微信公众号文章 HTML。"""
    soup = BeautifulSoup(html, "html.parser")

    title = _extract_js_string(html, ["msg_title", "title"])
    if not title:
        og = soup.find("meta", property="og:title")
        if og and og.get("content"):
            title = og["content"].strip()
    if not title:
        t = soup.find("title")
        if t:
            title = t.text.strip()

    author = _extract_js_string(html, ["nickname", "msg_source"])
    if not author:
        ma = soup.find("meta", attrs={"name": "author"})
        if ma and ma.get("content"):
            author = ma["content"].strip()

    publish_date = ""
    publish_iso_date = ""
    ts = _extract_js_string(html, ["publish_time", "ct", "create_time"])
    if ts:
        try:
            if ts.isdigit() and int(ts) > 1000000000:
                dt = datetime.fromtimestamp(int(ts))
                publish_date = dt.strftime("%Y-%m-%d %H:%M")
                publish_iso_date = dt.strftime("%Y-%m-%d")
            else:
                publish_date = ts
                iso_match = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", ts)
                if iso_match:
                    y, mo, d = iso_match.groups()
                    publish_iso_date = f"{y}-{int(mo):02d}-{int(d):02d}"
        except (ValueError, OSError):
            publish_date = ts

    content_html = ""
    js_content = soup.find("div", id="js_content")
    if js_content:
        # 修复懒加载图片
        for img in js_content.find_all("img"):
            if img.get("data-src"):
                img["src"] = img["data-src"]
        content_html = str(js_content)
    else:
        rich = soup.find("div", class_="rich_media_content")
        if rich:
            content_html = str(rich)
    if not content_html:
        body = soup.find("body")
        if body:
            content_html = str(body)

    return {
        "title": title or "未命名文章",
        "author": author,
        "publish_date": publish_date,
        "publish_iso_date": publish_iso_date,
        "content_html": content_html,
    }


# ==================== 主流程 ====================


_WECHAT_HOSTS = ("mp.weixin.qq.com", "weixin.qq.com")


def is_wechat_url(url: str) -> bool:
    """判断是否为微信公众号文章链接（精确域名匹配，防止子串绕过）。"""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    return any(host == h or host.endswith("." + h) for h in _WECHAT_HOSTS)


def build_markdown_doc(
    url: str,
    config: dict,
    keyword_map: dict,
    no_auto_tag: bool = False,
) -> dict:
    """抓取并转换文章为完整 Markdown 文档（含 frontmatter）。"""
    html = fetch_page(url, config)
    article = parse_wechat(html)

    body = html_to_md(article["content_html"])
    body = clean_noise(body, config["noise_patterns"])

    tags = [normalize_tag(t, config["tags"]["preserve_case"]) for t in config["tags"]["default"]]
    auto_tags: list[str] = []
    if config["tags"].get("auto_tag", True) and not no_auto_tag:
        auto_tags = auto_tag(body, keyword_map, config["tags"]["preserve_case"])
    tags = build_tags(tags, auto_tags)

    title = article["title"]
    frontmatter = build_frontmatter(
        title=title,
        source_url=url,
        author=article["author"],
        publish_date=article["publish_date"],
        tags=tags,
    )
    full_md = frontmatter + f"# {title}\n\n> 原文链接: {url}\n\n" + body

    content_length = len(full_md)

    # 微信部分长链接会被服务端重定向到安全验证页；requests 抓到的是验证页，
    # 这时不要误保存为“未命名文章”存根，直接提示用浏览器打开/通过验证。
    html_lc = html.lower()
    is_wechat_verify_page = (
        "wappoc_appmsgcaptcha" in html_lc
        or "poc_token" in html_lc
        or "verify" in html_lc and "target_url" in html_lc and "mp.weixin.qq.com" in html_lc
    )
    is_stub = content_length < config["failure"]["min_content_chars"]
    if is_wechat_verify_page:
        full_md = frontmatter + (
            f"# {title}\n\n"
            f"⚠️ 微信返回了安全验证/继续访问页面，requests 未拿到正文。\n\n"
            f"可以用浏览器打开该链接，完成验证后再抓取；或用浏览器 fallback 提取正文。\n\n"
            f"原文链接: {url}\n"
        )
        is_stub = True
    elif is_stub:
        full_md = frontmatter + (
            f"# {title}\n\n"
            f"⚠️ 无法抓取正文或正文过短（仅 {content_length} 字符）\n\n"
            f"原文链接: {url}\n"
        )

    return {
        "article": article,
        "tags": tags,
        "auto_tags": auto_tags,
        "frontmatter": frontmatter,
        "body": body,
        "full_md": full_md,
        "is_stub": is_stub,
        "content_length": content_length,
    }


def build_ai_section(ai_result: dict) -> str:
    """将 AI 分析结果转为 Markdown 片段。"""
    lines = []
    summary = ai_result.get("summary", "")
    if summary:
        lines.append("## AI 摘要")
        lines.append("")
        lines.append(summary)
        lines.append("")
    why_it_matters = ai_result.get("why_it_matters", "")
    audience = ai_result.get("audience", "")
    if why_it_matters or audience:
        lines.append("## Agent 判断")
        lines.append("")
        if why_it_matters:
            lines.append(f"- 阅读价值: {why_it_matters}")
        if audience:
            lines.append(f"- 适合人群: {audience}")
        lines.append("")
    key_points = ai_result.get("key_points", [])
    if key_points:
        lines.append("## 关键要点")
        lines.append("")
        for kp in key_points:
            lines.append(f"- {kp}")
        lines.append("")
    action_items = ai_result.get("action_items", [])
    if action_items:
        lines.append("## 可执行事项")
        lines.append("")
        for item in action_items:
            lines.append(f"- [ ] {item}")
        lines.append("")
    lines.append("---")
    lines.append("")
    return "\n".join(lines)


def apply_ai_result_to_doc(doc: dict, ai_result: dict, config: dict) -> list[str]:
    """Merge AI tags into the document and insert the agent section."""
    ai_tags = [
        normalize_tag(t, config["tags"]["preserve_case"])
        for t in ai_result.get("tags", [])
    ]
    doc["tags"] = build_tags(doc["tags"], ai_tags)
    doc["full_md"] = replace_frontmatter_tags(doc["full_md"], doc["tags"])

    ai_section = build_ai_section(ai_result)
    marker = f"# {doc['article']['title']}\n"
    idx = doc["full_md"].find(marker)
    if idx != -1:
        insert_pos = idx + len(marker)
        doc["full_md"] = doc["full_md"][:insert_pos] + "\n" + ai_section + doc["full_md"][insert_pos:]
    return ai_tags


def convert_article(
    url: str,
    output_dir: str | None = None,
    dry_run: bool = False,
    no_auto_tag: bool = False,
    no_ai: bool = False,
) -> dict:
    """转换微信文章并保存到 Obsidian。返回结果字典供 LLM 报告使用。"""
    config = load_json_config()
    keyword_map = load_keyword_map()

    if not is_wechat_url(url):
        return {
            "success": False,
            "error": "不支持该链接，目前仅支持微信公众号文章 (mp.weixin.qq.com)",
            "error_type": "unsupported_url",
        }

    if output_dir is None:
        obsidian_cfg = config["obsidian"]
        vault = os.path.expanduser(obsidian_cfg["vault_path"])
        output_dir = os.path.join(vault, obsidian_cfg["inbox_dir"])

    print(f"📡 抓取并转换: {url}")
    try:
        doc = build_markdown_doc(url, config, keyword_map, no_auto_tag=no_auto_tag)
    except requests.exceptions.RequestException as e:
        return {
            "success": False,
            "error": f"抓取失败: {e}",
            "error_type": "fetch_failed",
        }

    article = doc["article"]
    title = article["title"]
    print(f"📝 标题: {title}")
    if article["author"]:
        print(f"👤 公众号: {article['author']}")
    if article["publish_date"]:
        print(f"📅 发布时间: {article['publish_date']}")
    if doc["auto_tags"]:
        print(f"🏷️ 自动标签: {doc['auto_tags']}")

    failure_cfg = config["failure"]
    if doc["is_stub"]:
        print(
            f"⚠️ 内容过短 ({doc['content_length']} 字符，"
            f"阈值 {failure_cfg['min_content_chars']})"
        )
    elif doc["content_length"] < failure_cfg["warn_content_chars"]:
        print(f"⚠️ 内容偏少 ({doc['content_length']} 字符)，请人工审核")

    # ---- AI 分析 ----
    ai_result = None
    ai_skipped = no_ai or not is_ai_enabled(config)
    if not ai_skipped:
        print("🤖 AI 分析中...")
        ai_result = analyze_article(title, doc["body"], config)
        if ai_result:
            ai_tags = apply_ai_result_to_doc(doc, ai_result, config)
            print(f"✅ AI 摘要已生成，推荐标签: {ai_tags}")

    if dry_run:
        print("\n─── 预览（前 2000 字符）───")
        if doc["is_stub"]:
            print("（已触发降级，以下为存根内容）")
        print(doc["full_md"][:2000])
        return {
            "success": True,
            "dry_run": True,
            "is_stub": doc["is_stub"],
            "content_length": doc["content_length"],
            "tags": doc["tags"],
            "auto_tags": doc["auto_tags"],
            "ai_result": ai_result,
        }

    date_str = article.get("publish_iso_date") or datetime.now().strftime("%Y-%m-%d")
    filename = f"{date_str}_{sanitize_filename(title)}.md"
    os.makedirs(output_dir, exist_ok=True)
    filepath = os.path.join(output_dir, filename)
    with open(filepath, "w", encoding="utf-8-sig") as f:
        f.write(doc["full_md"])

    print(f"\n{'⚠️ 已保存链接存根' if doc['is_stub'] else '✅ 已保存'}: {filepath}")
    print(f"📊 字符数: {doc['content_length']}")
    print(f"🏷️ 最终标签: {doc['tags']}")

    return {
        "success": True,
        "is_stub": doc["is_stub"],
        "title": title,
        "author": article["author"],
        "publish_date": article["publish_date"],
        "filepath": filepath,
        "content_length": doc["content_length"],
        "tags": doc["tags"],
        "auto_tags": doc["auto_tags"],
        "ai_result": ai_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="微信公众号文章 → Markdown → Obsidian 0-INBOX")
    parser.add_argument("url", help="微信公众号文章链接")
    parser.add_argument("-o", "--output-dir", default=None, help="输出目录（覆盖 config.json）")
    parser.add_argument("--dry-run", action="store_true", help="仅预览，不保存")
    parser.add_argument("--print", action="store_true", help="打印到 stdout（含自动标签）")
    parser.add_argument("--no-auto-tag", action="store_true", help="禁用关键词自动标签")
    parser.add_argument("--no-ai", action="store_true", help="禁用 AI 摘要/标签分析")
    args = parser.parse_args()

    if args.print:
        if not is_wechat_url(args.url):
            print("❌ 不支持该链接，目前仅支持微信公众号文章 (mp.weixin.qq.com)", file=sys.stderr)
            sys.exit(1)
        config = load_json_config()
        keyword_map = load_keyword_map()
        try:
            doc = build_markdown_doc(args.url, config, keyword_map, no_auto_tag=args.no_auto_tag)
        except requests.exceptions.RequestException as e:
            print(f"❌ 抓取失败: {e}", file=sys.stderr)
            sys.exit(1)
        # AI 分析
        if not args.no_ai and is_ai_enabled(config):
            ai_result = analyze_article(doc["article"]["title"], doc["body"], config)
            if ai_result:
                apply_ai_result_to_doc(doc, ai_result, config)
        print(doc["full_md"])
    else:
        result = convert_article(
            args.url,
            output_dir=args.output_dir,
            dry_run=args.dry_run,
            no_auto_tag=args.no_auto_tag,
            no_ai=args.no_ai,
        )
        if not result["success"]:
            print(f"❌ {result['error']}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()

