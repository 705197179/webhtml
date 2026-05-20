# WeChat to Obsidian AI Agent

把微信公众号文章抓取成 Obsidian Markdown，并让 AI agent 参与整理：自动摘要、判断阅读价值、提取关键点、生成待办事项、补充主题标签。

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

## AI Agent 能做什么

启用 AI 后，脚本不只是搬运正文，而是会在 Markdown 顶部生成一段结构化整理结果：

- `AI 摘要`：用 2-3 句话概括文章
- `Agent 判断`：说明文章为什么值得保存，以及适合谁读
- `关键要点`：提取 3-6 条核心信息
- `可执行事项`：把文章里的建议、线索或下一步转成 Obsidian checklist
- `AI 标签`：补充到 YAML frontmatter 的 `tags`，方便后续检索和 Dataview 过滤

示例输出片段：

```markdown
## AI 摘要

这篇文章介绍了...

## Agent 判断

- 阅读价值: 适合跟踪某个技术方向或招聘线索。
- 适合人群: 适合正在做知识管理、求职或技术调研的人。

## 关键要点

- ...
- ...

## 可执行事项

- [ ] 跟进文章里提到的链接或岗位
- [ ] 把相关主题加入 Obsidian 标签体系
```

## 配置正式 Obsidian 库

复制：

```text
config.local.json.example -> config.local.json
```

然后把 `vault_path` 改成你的 Obsidian Vault 路径。

## 配置 AI

`config.json` 默认开启 AI 逻辑，但没有内置密钥。正式使用时在 `config.local.json` 里配置：

```json
{
  "ai": {
    "enabled": true,
    "api_key": "sk-xxx",
    "base_url": "https://api.openai.com/v1",
    "model": "gpt-4o-mini"
  }
}
```

如果只想离线抓取和转 Markdown，可以加参数跳过 AI：

```powershell
python .\bin\wechat_to_obsidian.py "微信文章链接" --no-ai
```

注意：启用 AI 后，文章标题和正文会发送到配置的 `base_url`。处理内部资料或敏感内容时，建议使用私有兼容端点，或关闭 AI。

## 逻辑概览

1. 校验 URL 只允许 `mp.weixin.qq.com` / `weixin.qq.com`
2. requests 抓 HTML
3. BeautifulSoup 解析标题、公众号、发布时间、正文 `#js_content`
4. 修复微信懒加载图片 `data-src -> src`
5. markdownify 转 Markdown
6. 按 `noise_patterns` 清理噪音行
7. 用 `tags_keyword_map.json` 自动打标签
8. AI agent 生成摘要、阅读价值、关键要点、待办事项和补充标签
9. 生成并更新 YAML frontmatter
10. 正文过短则降级保存链接存根
11. 写入 `0-INBOX/YYYY-MM-DD_标题.md`
