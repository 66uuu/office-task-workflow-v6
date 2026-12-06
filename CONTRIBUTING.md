# 贡献指南

## 提交前自检

```powershell
python "09_工具脚本/verify_workflow.py" --check
python "09_工具脚本/selftest.py"
```

两项必须全绿（当前基线：33/33、52/52）。

## 改文档的规则

1. 先改 `workflow.spec.json` 或对应主文档，再同步引用处，避免多处口径不一致。
2. 新增工序必须同时给出：触发条件、产物、判定、缺陷码。
3. 不要引入个人路径、账号、业务数据；示例一律脱敏。

## 改脚本的规则

1. 保持零第三方依赖优先；确需依赖时写进说明并在 CI 安装。
2. 新增检查要能在 Windows PowerShell 5 下运行。
3. 改动后更新 `CHANGELOG.md`，并按语义化版本调整 `VERSION`。

## 提交信息

```text
<type>: <一句话>
例：feat: 增加 1GB 下载闸门
    fix: 修正 gh 字段名
    docs: 补充 L1 快车道
```

## 许可

贡献即表示同意以 MIT License 授权你的贡献。请勿提交你无权授权的内容。
