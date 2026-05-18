# WeChat → Obsidian Demo

位置：桌面 `wechat-obsidian-demo`

## 安装依赖

```powershell
cd "$env:USERPROFILE\Desktop\wechat-obsidian-demo"
python -m pip install -r requirements.txt
```

## 试跑，不保存

```powershell
python .\bin\wechat_to_obsidian.py "微信文章链接" --dry-run
```

## 保存到 demo 的 0-INBOX

```powershell
python .\bin\wechat_to_obsidian.py "微信文章链接"
```

输出目录：

```text
wechat-obsidian-demo\0-INBOX
```

## 打印 Markdown 到 stdout

```powershell
python .\bin\wechat_to_obsidian.py "微信文章链接" --print
```

## 配置正式 Obsidian 库

复制：

```text
config.local.json.example → config.local.json
```

然后把 `vault_path` 改成你的 Obsidian Vault 路径。

## 逻辑概览

1. 校验 URL 只允许 `mp.weixin.qq.com` / `weixin.qq.com`
2. requests 抓 HTML
3. BeautifulSoup 解析标题、公众号、发布时间、正文 `#js_content`
4. 修复微信懒加载图片 `data-src → src`
5. markdownify 转 Markdown
6. 按 `noise_patterns` 清理噪音行
7. 用 `tags_keyword_map.json` 自动打标签
8. 生成 YAML frontmatter
9. 正文过短则降级保存链接存根
10. 写入 `0-INBOX/YYYY-MM-DD_标题.md`
