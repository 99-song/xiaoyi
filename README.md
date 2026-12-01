# AI 心灵引航员

面向父母与子女的本地情感陪伴系统。父母进行自然的语音交流，子女查看家人近况、对话印象和心情回顾，管理员统一管理账号、家庭、角色、音色与提示词。

语音链路：**ASR → emotion2vec → 本地 LLM → CosyVoice TTS**。FastAPI 与 SQLite 承载业务，Redis 管理登录会话，Elasticsearch 提供情绪统计，Milvus 配合本地 Embedding 检索历史记忆。前端使用 HTML、CSS 和原生 JavaScript，无需构建。

## 核心界面

### 账号登录

![登录：10位数字账号与头像](sample/login.png)

### 陪伴用户

![陪伴对话：会话记录、语音交流与陪伴偏好](sample/companion.png)

### 家属账户

![家人近况：近期生活、最近心情和报告入口](sample/family.png)


### 管理员账户

![用户管理：家庭筛选、用户资料与陪伴配置](sample/admin.png)

## 1. Linux 部署

模型与镜像

- 模型资源：[Songsongme/xiaoyi](https://www.modelscope.cn/datasets/Songsongme/xiaoyi)。
- 镜像资源：[Songsongme/xiaoxi_images](https://www.modelscope.cn/datasets/Songsongme/xiaoxi_images)。

ModelScope 下载：

```bash
pip install modelscope
mkdir -p ../xiaoyi/models ../xiaoyi/images
modelscope download --dataset Songsongme/xiaoyi --local_dir ../xiaoyi/models
modelscope download --dataset Songsongme/xiaoxi_images --local_dir ../xiaoyi/images
```

检查下载：

```text
model/
├── Qwen3-ASR/
├── Qwen3-ForcedAligner-0.6B/
├── Qwen3-Embedding-4B/
├── CosyVoice3/
├── emotion2vec_plus_large/
└── Qwen3.8-27B-Q4_K_M-GGUF/
    └── Qwen3.8-27B-Q4_K_M.gguf
```

导入镜像：

```bash
docker load -i ../xiaoyi/images/xiaoyi_images_v1.tar
```

11个镜像：

```bash
docker image inspect frontend:v1 backend:v1 asr:v1 llm:v1 tts:v1 emotion:v1 \
  redis:v1 elasticsearch:v1 milvus:v1 etcd:v1 minio:v1 >/dev/null
```

### llama.cpp 运行库

迁移时需复制 `llm/runtime/` 中的 `llama-server` 和配套动态库。缺少时准备兼容的 llama.cpp 源码、CMake、C++ 编译器和 CUDA Toolkit，再执行：

```bash
bash llm/build_gguf_runtime.sh /实际路径/llama.cpp
```

构建脚本按 CUDA 架构86配置，其他显卡需调整；构建信息见 `llm/runtime/BUILD_INFO.txt`。

## 2. 配置

### 可调参数


| 配置位置     | 参数                                                                                |
| ------------ | ----------------------------------------------------------------------------------- |
| Compose 后端 | `AUTH_TOKEN_EXPIRE_MINUTES`：登录超时；`MEMORY_ENABLED`：长期记忆开关               |
| Compose 后端 | `MEMORY_TOP_K`、`MEMORY_MIN_SCORE`：语义检索数量及阈值；`MILVUS_COLLECTION`：集合名 |
| Compose LLM  | `LLM_CONTEXT_SIZE`、`LLM_GPU_LAYERS`：上下文长度与 GPU 加载层数                     |
| 管理员页面   | 陪伴角色、情绪规则、参考音色、六类场景提示词、自动分析间隔                          |

## 3. 启动与首次登录

```bash
mkdir -p backend/db_data/wavs ../dataset/my_custom_temp/asr ../dataset/my_custom_temp/tts
docker compose config --quiet
docker compose up -d
docker compose ps -a
docker compose logs -f --tail=100 backend asr llm tts emotion embedding
```

首次启动等待模型加载；数据卷、业务表与情绪索引自动初始化。`Ctrl+C` 仅退出日志查看。


| 服务        | 访问地址或主要接口                     |
| ----------- | -------------------------------------- |
| 前端        | `http://服务器IP:8009/`                |
| 后端        | `http://服务器IP:8004/health`、`/docs` |
| ASR         | 8000，`/health`、`/transcribe`         |
| LLM         | 8001，`/health`、`/chat`               |
| TTS         | 8002，`/zero_shot`、`/instruct`        |
| emotion2vec | 8003，`/analyze`                       |

Embedding、Redis、Elasticsearch、Milvus、etcd 和 MinIO 仅通过内部网络访问，不发布宿主机端口。

全新数据库会创建管理员，分配10位数字账号和随机初始密码。仅首次创建时可从后端日志查看：

```bash
docker compose logs backend | rg '已初始化系统管理员'
```

未安装 `rg` 时可改用 `grep`。初始凭据日志不要公开；已有数据库沿用原账号，不会重新创建管理员。

1. 登录管理员，在右上角头像入口修改初始密码。
2. 在“陪伴配置”检查角色、规则，添加参考音色及对应文本。
3. 在“用户管理”创建陪伴账号和家属账号，分配陪伴配置并建立家庭分组。
4. 使用陪伴账号开始语音交流；家属账号查看近况和报告。

登录使用固定10位数字账号，昵称可修改。管理员没有查看用户聊天记录的入口。浏览器录音需要 **HTTPS 或 localhost** 安全上下文，并授权麦克风。

## 4. 运行检查与常见问题

```bash
docker compose ps -a
curl -fsS http://127.0.0.1:8004/health
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8001/health
docker compose logs --tail=100 backend asr llm tts emotion embedding
```

健康检查通过后，完成一次录音与回复播放，确认整条链路可用。接口文档见后端 `/docs`。


| 现象               | 检查项                                                 |
| ------------------ | ------------------------------------------------------ |
| 页面打开但登录失败 | 前端后端地址、端口映射、Redis 和后端日志               |
| 返回401或登录过期  | 重新登录；默认无操作5分钟过期                          |
| 无法录音           | HTTPS、麦克风权限、浏览器安全上下文                    |
| 语音识别或合成失败 | `api.host`、对应服务端口、模型日志                     |
| 显存不足           | `nvidia-smi`、各服务 `device_ids`、其他 GPU 进程       |
| 模型或运行库不存在 | 挂载源路径、软链接目标、GGUF 文件、`llm/runtime/`      |
| 近况或检索暂未更新 | 新聊天是否完成、自动分析间隔、Embedding/Milvus/ES 状态 |

需要单独核对基础服务时执行：

```bash
docker compose exec backend python -m tools.init_infrastructure
```

该命令检查 Redis、情绪索引和 Milvus 连接，不删除数据。

## 5. 更新、备份与迁移

修改前端后刷新浏览器。后端依赖统一放在 `backend/requirements.txt`；按实际修改执行：

```bash
# 仅修改后端代码
docker compose restart backend

# 修改后端依赖时，先构建镜像
docker compose build backend

# 修改挂载、环境变量、GPU 或更新镜像后，更新对应服务
docker compose up -d --no-deps --pull never backend
```

按需更新对应服务，避免无关的模型重载。完整备份需要包含：

- `backend/db_data/`：SQLite、聊天音频、参考音色及头像；复制前先停止后端，或使用 SQLite 在线备份。
- `xiaoyi_redis_data`、`xiaoyi_elasticsearch_data`、`xiaoyi_etcd_data`、`xiaoyi_minio_data`、`xiaoyi_milvus_data` 五个数据卷。卷名前缀随 Compose 项目名变化，Milvus 相关三个卷应一致地备份恢复。
- 项目代码、模型文件或软链接目标，以及 `llm/runtime/`。

迁移镜像：

```bash
mkdir -p ../xiaoyi_migration/images
docker save frontend:v1 backend:v1 emotion:v1 llm:v1 asr:v1 tts:v1 \
  redis:v1 elasticsearch:v1 milvus:v1 etcd:v1 minio:v1 \
  -o ../xiaoyi_migration/images/xiaoyi_images_v1.tar
```

新设备导入镜像、恢复目录与数据卷，重新检查挂载、GPU 和访问地址后启动。`docker compose down` 保留命名卷；**不要执行 `docker compose down -v`，它会删除数据卷。**

## 引用与致谢

本项目的模型与推理实现基于以下上游项目，使用和分发时请遵循各自许可证及模型使用条款：

- [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR)：语音识别与强制对齐。
- [emotion2vec](https://github.com/ddlBoJack/emotion2vec)：语音情绪识别。
- [CosyVoice](https://github.com/QwenAudio/CosyVoice)：语音合成。
- [Qwen3-Embedding](https://github.com/QwenLM/Qwen3-Embedding)：本地语义向量。
- [Qwen3.8-27B](https://www.modelscope.cn/models/Qwen/Qwen3.8-27B)：原始模型，Qwen 团队开发。
- [Qwen3.8-27B-Q4_K_M-GGUF](https://www.modelscope.cn/models/Abiray/Qwen3.8-27B-Q4_K_M-GGUF)：使用的 GGUF 量化模型，Abiray 发布。
