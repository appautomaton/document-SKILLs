# Document skills for Claude Code and Codex

[简体中文](README.zh-CN.md) · [Install](#install) · [Dependencies](#dependencies) · [Tests](AGENTS.md#tests)

Use Claude Code or Codex to read, create and edit Word documents, Excel workbooks, PowerPoint slides and PDFs. The scripts run on your machine.

![A correction from 7,900 to 8,400 in a contract, with the same total in a worksheet, a slide and a PDF form](.github/assets/documents.svg)

The quarterly fees add up to **8,400**, but the draft contract still says **7,900**.

| Skill | What to ask your agent |
|---|---|
| [Word](docx/SKILL.md#redlining-workflow) | “Change 7,900 to 8,400 in section 4.2. Track the change and keep the comments.” |
| [Excel](xlsx/SKILL.md#checking-the-output) | “Does B5 match the sum of B1 through B4? Check without saving the workbook.” |
| [PowerPoint](pptx/SKILL.md#inventory-and-replacements) | “Change the annual total on slide 3 to 8,400. Leave the chart and speaker notes alone.” |
| [PDF](pdf/forms.md#fillable-forms) | “Fill in 8,400 on both pages. Leave the signature line blank.” |

All four skills can render WebP previews for the agent to inspect. The original files keep their embedded images.

Starting from scratch? See how to [create a Word document](docx/docx-js.md), [embed fonts in a PDF](pdf/reference.md#fonts-for-new-pdfs), [build a financial model](xlsx/SKILL.md#financial-models) or [turn HTML into editable slides](pptx/html2pptx.md).

## Install

Choose one route per agent. Both use the [local tools](#dependencies) listed below.

### Claude Code plugin

Run these commands in Claude Code.

```text
/plugin marketplace add appautomaton/document-SKILLs
/plugin install document-skills@appautomaton-skills
```

The plugin registers `document-skills:docx`, `document-skills:pdf`, `document-skills:xlsx` and `document-skills:pptx`. For Word and PowerPoint, the agent can install the Node packages in the corresponding skill directory on first use.

### Local checkout for Codex or Claude Code

Clone the repository once. Both agents can share the same copy.

```bash
git clone https://github.com/appautomaton/document-SKILLs.git "$HOME/skills/documents"
cd "$HOME/skills/documents"
```

Run this block from the repository root. For Claude Code, set `skills_dir` to `"$HOME/.claude/skills"`. To install just one skill, keep only its name in the loop.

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

## Dependencies

**Python.** All four skills use [uv](https://docs.astral.sh/uv/) and Python 3.12 or later. Each command-line script declares its own dependencies with [PEP 723](https://peps.python.org/pep-0723/). `uv run` prepares a cached environment for that script. [requirements.txt](requirements.txt) lists the packages for reference.

**Node.js.** Only Word and PowerPoint use npm packages. We test with [Node.js 24](https://nodejs.org/). From a fresh checkout, run the commands for the skills you use.

```bash
(cd docx && npm ci)
(cd pptx && npm ci)
```

The packages stay inside the skill directories, even when you run a script from a client’s folder.

- `docx/node_modules/` holds the `docx` package for creating Word documents.
- `pptx/node_modules/` holds `pptxgenjs` for building slides, `jszip` for editing the PPTX archive, `playwright-core` for measuring HTML in Chrome and `sharp` for preparing graphics.

**System tools.** Install the tools for the tasks you plan to run.

| Task | Local tools |
|---|---|
| Read Word text and comments | Pandoc |
| Extract PDF text and render pages | Poppler |
| Preview Word pages, Excel print layouts and PowerPoint slides | LibreOffice and Poppler |
| Recalculate or audit Excel formulas | LibreOffice |
| Build a deck from HTML | Google Chrome or [Chromium](pptx/html2pptx.md#setup) |
| Recognize text in scans | [Tesseract and the relevant language data](pdf/ocr.md), plus Poppler |

On **macOS**, run `brew bundle --no-upgrade` from the checkout to install the tools in the [Brewfile](Brewfile). It uses an existing Node.js or uv installation when available. Chrome and OCR are separate.

On **Debian or Ubuntu**, install uv and Node.js as needed, then install the document tools.

```bash
sudo apt-get install -y pandoc poppler-utils libreoffice-writer libreoffice-calc libreoffice-impress
```

## Development

The [test suite](tests/) builds example files, runs the same commands an agent would use and opens the results to check them. See [AGENTS.md](AGENTS.md#tests) for the test command and contribution notes.

[MIT license](LICENSE) · [LINUX DO community](https://linux.do/)
