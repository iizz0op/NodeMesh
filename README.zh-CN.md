# NodeMesh

**面向 AI 项目和 Agent 的自托管 GPU 算力管理入口。**

[English](README.md) · [部署指南](docs/QUICKSTART.md) · [工作盘与模型同步](docs/WORKSPACE.md) · [运维与验收](docs/OPERATIONS.md)

NodeMesh 使用 dstack 管理已有 Linux GPU 服务器。它为不同业务项目提供统一的任务提交、节点健康检查、环境管理和模型数据分发入口。

## 核心能力

- 根据本地 JSON 清单管理任意数量的 SSH GPU 节点，生成 dstack Fleet 配置。
- 通过 NVML 查询 GPU UUID 和实际计算进程，同时检查磁盘 UUID、挂载和调度状态。
- 在各节点使用统一的工作盘结构，把模型、数据、缓存和业务输出放在明确的数据盘上。
- 指定一台模型数据源节点，使用经过认证的 rsync 进行按需传输、断点续传和 SHA256 校验。
- 支持统一的 Python 3.12 Conda 基础环境，以及离线 dstack 组件下载和管理端自动恢复。
- 提供单卡 CUDA、工作盘和多机 NCCL 调度验收示例，供业务项目及 AI Agent 复用。

## 快速开始

在 Linux 或 WSL2 中执行：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dstack.txt
cp cluster/machines.example.json cluster/machines.json
# 编辑 machines.json，填入自己的节点、SSH、公网或内网地址及真实工作盘信息。
python mesh.py validate
python mesh.py fleet-config --output cluster/fleet.generated.dstack.yml
```

配置 SSH、公钥、GPU 容器运行时及工作盘后，启动 dstack 管理端并注册 Fleet。完整步骤见 [部署指南](docs/QUICKSTART.md)。

```bash
python mesh.py health
python mesh.py status
python mesh.py storage
```

Windows 用户也可以通过 PowerShell 使用 WSL 内的 NodeMesh：

```powershell
.\mesh.ps1 health
.\mesh.ps1 status
.\mesh.ps1 submit -ProjectDir 'C:\MyProject' -Config 'C:\MyProject\task.dstack.yml'
```

其他业务项目可阅读 [AGENTS.md](AGENTS.md) 后直接调用 NodeMesh。模型及数据同步采用显式的版本目录，业务输出位于各节点指定的工作盘，由业务项目负责汇总。

## 当前版本

0.1.0 公开发行候选版源于一个已投入实际使用的三机六卡部署。原环境完成了 dstack、NCCL、工作盘、文件同步及管理端恢复验收。公开版本采用通用节点配置，各部署仍需遵循 [运维与验收指南](docs/OPERATIONS.md) 进行真实环境测试。

开源许可证为 [MIT](LICENSE)。
