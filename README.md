# 论文划词翻译

一个面向英文科研文献阅读的 Windows 桌面工具。鼠标拖选句子或双击单词后，译文与阅读分析会显示在鼠标附近；程序常驻系统托盘，不依赖浏览器插件。

## 功能

- 鼠标拖选、双击选词后自动翻译
- `Ctrl+Shift+T` 手动翻译当前选区
- 跟随鼠标的浮窗，可复制译文和拖动位置
- 论文术语优先释义、词性用法与阅读提示
- 长难句自然翻译、主干、从句层级、逻辑关系和阅读顺序
- Ollama 本地深度分析，默认模型为 `qwen3:14b`
- 本地模型不可用时自动回退，不阻塞普通翻译
- 最近 100 条本地历史记录
- 自动恢复原来的文本剪贴板
- 支持 11 种目标语言

## 论文精读模式

默认的“论文精读”是为阅读理解设计的混合模式：

- 单词和短语显示核心义、词性与科研语境提示。
- 完整长句优先交给本地 Ollama 模型，保留证据强度、否定范围以及因果与相关的区别。
- 本地模型不可用时，回退到在线译文、基础句法提示和关键表达解释。
- 已完成的本地长句分析会写入本机历史，相同句子可直接读取缓存。

它不会把原文过度改写成投稿语言，目标是帮助读者回到英文原句并看清结构。

## 安装与启动

要求 Windows 10/11 和 Python 3.11 或更高版本。

1. 双击 `setup.bat` 创建虚拟环境并安装依赖。
2. 双击 `run.bat` 启动程序。
3. 程序启动后会出现在系统托盘。

也可以用 `build.bat` 生成单文件版本：`dist\SelectionTranslator.exe`。

## 配置 Ollama

先安装 Ollama，然后拉取本地模型：

```powershell
ollama pull qwen3:14b
```

也可以运行项目内的安装检查脚本。它会启动 Ollama、拉取模型并执行一条结构化论文句测试：

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\finish_local_model_setup.ps1
```

程序默认使用 Ollama 的标准安装位置和模型目录。需要把模型放到其他磁盘时，可设置：

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_MODELS", "D:\OllamaModels", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_EXECUTABLE", "D:\Programs\Ollama\ollama.exe", "User")
```

重新启动本程序后配置生效。首次加载大模型会比后续翻译慢。

## 数据与隐私

- Ollama 深度分析在本机完成。
- “快速翻译”、单词释义以及本地模型失败后的基础回退会访问 Google Translate 或 Free Dictionary API。
- 翻译历史保存在 `%APPDATA%\SelectionTranslator`，不会提交到本仓库。
- 阅读未公开或敏感材料时，请切换到“Ollama 本地模型”，并确认所需模型已经就绪。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试覆盖在线翻译解析、科研术语修复、因果语气保护、长句结构化输出以及 Ollama 路径配置。

## 已知限制

- 扫描版 PDF、图片文字和没有系统文本选区的自绘界面无法直接划词。
- 管理员权限应用中的选区可能要求本程序以相同权限运行。
- Windows 纯文本剪贴板接口不能完整恢复原剪贴板中的图片或文件。
- 在线翻译依赖第三方服务的可用性；需要完全离线时请使用 Ollama 本地模型。
