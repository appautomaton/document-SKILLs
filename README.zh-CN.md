# Claude Code 和 Codex 的文档处理技能

[English](README.md) · [安装](#安装) · [依赖](#依赖) · [测试](AGENTS.md#tests)

你可以让 Claude Code 或 Codex 读取、创建和修改 Word 文档、Excel 工作簿、PowerPoint 幻灯片和 PDF 文件。脚本在本机运行。

![合同里的 7,900 改成了 8,400，工作表、幻灯片和 PDF 表单上也能看到同一个金额](.github/assets/documents.svg)

四个季度的费用加起来是 **8,400**，合同草稿上却还写着 **7,900**。

| 技能 | 可以这样跟 Agent 说 |
|---|---|
| [Word](docx/SKILL.md#redlining-workflow) | “用修订模式把第 4.2 条里的 7,900 改成 8,400，保留原来的批注。” |
| [Excel](xlsx/SKILL.md#checking-the-output) | “帮我看看 B1 到 B4 加起来跟 B5 对不对得上。先别改文件。” |
| [PowerPoint](pptx/SKILL.md#inventory-and-replacements) | “把第 3 页的全年总额改成 8,400，图表和演讲者备注都别动。” |
| [PDF](pdf/forms.md#fillable-forms) | “两页的合计栏都填 8,400，签名栏留空。” |

四个技能都能生成 WebP 预览图，方便 Agent 检查排版。原文件中嵌入的图片会保留原来的格式。

如果要从头做一份文件，可以看看怎么[创建 Word 文档](docx/docx-js.md)、[在 PDF 里嵌入字体](pdf/reference.md#fonts-for-new-pdfs)、[建立财务模型](xlsx/SKILL.md#financial-models)和[把 HTML 转成可编辑的幻灯片](pptx/html2pptx.md)。

## 安装

每个 Agent 选一种安装方式即可。两种方式都会用到下面列出的[本机工具](#依赖)。

### 在 Claude Code 里安装插件

在 Claude Code 中依次运行这两条命令。

```text
/plugin marketplace add appautomaton/document-SKILLs
/plugin install document-skills@appautomaton-skills
```

安装后可以调用 `document-skills:docx`、`document-skills:pdf`、`document-skills:xlsx` 和 `document-skills:pptx`。第一次用到 Word 或 PowerPoint 的 Node.js 脚本时，Agent 可以在对应的技能目录里安装所需的包。

### 让 Codex 或 Claude Code 使用本地仓库

仓库只需克隆一次。两个 Agent 可以共用同一份文件。

```bash
git clone https://github.com/appautomaton/document-SKILLs.git "$HOME/skills/documents"
cd "$HOME/skills/documents"
```

在仓库根目录运行下面的命令，就能给 Codex 装上这四个技能。要给 Claude Code 安装，把第一行的路径改成 `"$HOME/.claude/skills"`。如果只想装一个技能，在循环里保留它的名字就行。

```bash
skills_dir="$HOME/.codex/skills"
mkdir -p "$skills_dir"
for skill in docx pdf xlsx pptx; do
  target="$skills_dir/$skill"
  if [ -e "$target" ] || [ -L "$target" ]; then
    printf 'Skipping existing entry %s\n' "$target"
    continue
  fi
  ln -s "$PWD/$skill" "$target"
done
```

## 依赖

**Python**　四个技能都使用 [uv](https://docs.astral.sh/uv/) 和 Python 3.12 或更高版本。每个可以直接运行的脚本都按 [PEP 723](https://peps.python.org/pep-0723/) 在文件开头列出需要的包。`uv run` 会准备好运行环境并缓存起来。[requirements.txt](requirements.txt) 只是清单，无需照着手动安装。

**Node.js**　只有 Word 和 PowerPoint 用到 npm 包。我们用 [Node.js 24](https://nodejs.org/) 做测试。刚克隆好仓库时，在根目录按需运行下面的命令。

```bash
(cd docx && npm ci)
(cd pptx && npm ci)
```

这些包都装在各自的技能目录里。即使你在存放客户资料的文件夹里运行脚本，那里也不会多出一个 `node_modules` 目录。

- `docx/node_modules/` 里的 `docx` 用来生成 Word 文档。
- `pptx/node_modules/` 里的 `pptxgenjs` 用来生成幻灯片，`jszip` 读写 PPTX 压缩包，`playwright-core` 调用 Chrome 测量 HTML 排版，`sharp` 处理图片。

**本机工具**　根据平时要做的事来装。

| 要做的事 | 需要的工具 |
|---|---|
| 读取 Word 正文和批注 | Pandoc |
| 提取 PDF 文字、把页面转成图片 | Poppler |
| 预览 Word 页面、Excel 打印版面和 PowerPoint 幻灯片 | LibreOffice 和 Poppler |
| 重算或检查 Excel 公式 | LibreOffice |
| 用 HTML 制作幻灯片 | Google Chrome 或 [Chromium](pptx/html2pptx.md#setup) |
| 识别扫描件中的文字 | [Tesseract 和对应的语言包](pdf/ocr.md)，另需 Poppler |

**macOS**　如果装了 Homebrew，可以在仓库根目录运行 `brew bundle --no-upgrade`，安装 [Brewfile](Brewfile) 列出的工具。电脑上已有的 Node.js 和 uv 会继续沿用。Chrome 和文字识别工具需要另装。

**Debian 或 Ubuntu**　按需安装 uv 和 Node.js，再运行下面的命令。

```bash
sudo apt-get install -y pandoc poppler-utils libreoffice-writer libreoffice-calc libreoffice-impress
```

## 开发与测试

[测试](tests/)会生成样本文件，按 Agent 实际使用的方式运行脚本，再打开生成的文件核对结果。测试命令和维护说明见 [AGENTS.md](AGENTS.md#tests)。

[MIT 许可证](LICENSE) · [LINUX DO 社区](https://linux.do/)
