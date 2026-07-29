# 讯飞晓医 B 端 API Playground

面向开发与测试人员的内部调试台。它根据《讯飞晓医 B 端 API 接口文档 V3.1》构造请求，通过本地 Python 服务连接晓医 WebSocket，并实时展示累计回答、深度思考和原始响应帧。

## 技术结构

- 自定义前端：HTML、CSS、JavaScript
- 本地服务：Gradio Server（FastAPI）
- 上游请求：HTTPX + WebSocket
- 配置：python-dotenv

浏览器只连接本地服务。`secret` 和完整 accessToken 始终保留在 Python 进程中，不会进入前端代码。

可以通过两种方式配置：

1. 点击页面顶部“API 尚未配置”，填写 API 域名、appId 和 secret。后端会立即 POST 鉴权接口，Token 只保存在当前 Python 进程内存中。
2. 在 `.env` 中填写配置，适合需要长期保留的本地环境。

页面填写的凭据不会写入浏览器存储或项目文件，重启 Python 服务后需要重新填写。

## 本地运行

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

编辑 `.env`：

```dotenv
XUNFEI_BASE_URL=https://your-api-domain
XUNFEI_APP_ID=your-app-id
XUNFEI_SECRET=your-secret
```

启动：

```powershell
python app.py
```

访问 <http://127.0.0.1:7860>。

## 支持范围

- 普通对话
- 症状自查（`zzzc`）
- 用药建议（`yyjy`）
- 报告解读（`bgjd`）
- 拍皮肤（`pf`）
- `domain=x1` 深度思考
- 公网图片/PDF URL
- 请求 JSON 自动生成、格式化、复制及手动编辑
- accessToken 获取与进程内缓存
- 流式回答、深度思考、原始帧与请求状态
- 主动停止请求

文档要求文件必须使用晓医服务器能够访问的公网 URL。本地文件路径不能直接发送。

## 测试

```powershell
python -m unittest discover -s tests -v
```
