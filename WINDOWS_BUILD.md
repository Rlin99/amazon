# Windows 打包说明

不要把 macOS 的 `.venv` 一起复制到 Windows。它包含 macOS 专用的 Python/Qt 文件，目录很深且不能直接复用。

1. 将项目解压到较短的位置，例如 `C:\amazon-tool`。
2. 确认已安装 Python 3.11 或更高版本，并在安装时勾选加入 PATH。
3. 双击 `build_windows.bat`，或在命令提示符中运行它。
4. 打包结果位于 `dist\AmazonStockTool\AmazonStockTool.exe`。

脚本会在 Windows 本地创建 `.venv`、安装 `requirements.txt` 和 PyInstaller，再生成 Windows 版本；这些目录和文件已加入忽略规则，不应再次压缩发送。
