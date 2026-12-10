# 项目一：用 Redis 开发一个聊天室网站

> 课程：《酒店卡口基于NoSQL数据库检索技术项目实践》
> 技术组合：MySQL 8.0（权威持久层）+ Redis 5.0（实时缓存与状态层）
> 架构：分层单体 + 旁路缓存（Cache-Aside）+ 热冷分层存储（Hot-Cold Tiering）

## 一、项目简介

50 人以内的内部聊天室。用户输入昵称即可进入，页面显示最近消息与在线人数；同一昵称短时间内不能重复发送相同内容；内存中的数据量可控（热窗口 ≤200 条），更早消息仍可从 MySQL 翻查；服务或缓存重启后历史消息不丢。

## 二、采用的架构类型

分层单体（Layered Monolith）+ 旁路缓存（Cache-Aside）+ 热冷分层存储（Hot-Cold Tiering）。
请求先到 Flask，服务层把实时状态交给 Redis（内存级），把持久事实交给 MySQL（磁盘级）；Redis 是可从 MySQL 重建的加速层，MySQL 是不可替代的持久层。详见 [`docs/架构与数据架构说明.md`](docs/架构与数据架构说明.md)。

## 三、数据架构说明

- **MySQL 冷区**：`accounts`（账号，昵称唯一）、`messages`（历史消息，幂等键唯一）、`audit_log`（登录审计）。
- **Redis 热区**：昵称永久登记表、活跃会话占位（TTL，决定能否登录）、会话令牌（TTL）、热消息窗口（200 条）、在线集合、活跃时间映射、刷屏标记（120s）、待归档队列。昵称登记永久保留用于对账，**是否可登录由带 TTL 的会话占位决定**——退出或超时后同名可重新进入。
- **关联**：昵称做逻辑关联，无外键、无跨库 JOIN；消息表冗余存 nickname。
- **一致性**：读旁路缓存（只回填 200 条）；写后异步落库（批量幂等归档）；幂等键两库共用。

## 四、目录结构

```
chatroom/
├── README.md                      本文件
├── .gitignore                     忽略虚拟环境/密钥/导出数据
├── .env.example                   配置模板（无真实口令）
├── requirements.txt               依赖
├── sql/
│   └── init.sql                   建库建表脚本（可直接执行）
├── docs/
│   └── 架构与数据架构说明.md       架构图/数据流向/表与key/一致性/恢复
├── src/
│   ├── config.py                  配置（读环境变量）
│   ├── extensions.py              Redis/MySQL 连接池与探活
│   ├── app.py                     Flask 应用入口（工厂）
│   ├── repositories/              Redis/MySQL 仓储层
│   ├── services/                  实时服务/持久服务/归档Worker
│   ├── routes/                    视图层（登录/聊天）
│   ├── templates/                 login.html / chat.html
│   ├── static/                    css / js
│   └── scripts/                   测试、重建、对账、造数脚本
```

## 五、运行步骤

### 1. 环境准备

```bash
# Python 3.8+，创建并激活虚拟环境
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 准备 MySQL 8.0 与 Redis 5.0+，确认已启动
mysql -u root -p < sql/init.sql  # 建库建表（按 .env 调整用户/库名）

# 复制配置模板并填写本机口令（不要提交 .env）
cp .env.example .env
```

### 2. 启动服务

```bash
# 方式一：直接运行（自动启动归档 Worker）
python -m src.app

# 方式二：Flask CLI
flask --app src.app run
```

浏览器打开 `http://127.0.0.1:5000`，输入昵称进入。

> 多用户演示可在**同一浏览器的多个标签页**分别登录不同昵称：令牌随页面地址参数传递并保存在各自标签页的 sessionStorage 中，请求头优先于共享 Cookie，互不覆盖。（旧版本需要不同浏览器配置文件，现已不需要。）
>
> 关闭页面视为退出：先挂起登出，3 秒内若无任何请求（不是刷新、也没有其他页面仍开着），则撤销令牌、释放昵称并下线；刷新或同会话其他页面有请求时会自动取消。实际宽限期可用 `CLOSE_LOGOUT_GRACE_SECONDS` 调整。

### 3. 常用验证脚本

```bash
python -m src.scripts.seed_data 30        # 造 30 条数据（验证 F3/F6）
python -m src.scripts.concurrent_test     # 并发唯一/限流/归档（N1/F1/F4）
python -m src.scripts.perf_test           # P95 与落地时延（N2/N3）
python -m src.scripts.reconcile           # 对账快照
python -m src.scripts.rebuild_redis       # 模拟清空 Redis 后重建（N4）
```

## 六、Trae 使用说明

1. 在 Trae 中打开项目根目录，内置终端创建 venv、安装依赖、执行所有命令。
2. 所有源文件在 Trae 编辑器编写；可用 AI 对话辅助，但生成代码须能自行解释（答辩抽查）。
3. 运行报错交 AI 分析的过程截图留痕，保存至 `docs/evidence/`（提交时按需纳入）。
4. 用源代码管理面板暂存、提交、推送；提交信息带 `feat:` / `fix:` / `docs:` / `refactor:` 前缀，不少于 6 次有效提交。
5. HTTPS 推送使用 GitHub 个人访问令牌（PAT），令牌不得写入仓库。

## 七、验收对照表

| 编号 | 需求/交付 | 状态 | 位置 |
|---|---|---|---|
| F1 | 昵称登录 1-32 位，重复拒绝；退出后同名可重登 | ✅ | `realtime_service.login`（会话占位 SET NX EX，登出释放） |
| F2 | 30 分钟无操作重登 | ✅ | 令牌 TTL + 会话占位 TTL + `validate_token` 同步续期 |
| F3 | 首屏最近 20 条 | ✅ | `read_hot_messages` |
| F4 | ≤500 字，120s 重复内容拒绝提示秒数 | ✅ | `check_spam` + `api_send` |
| F5 | 在线人数/列表，10min 离线 | ✅ | `online_users` 仅列 30 秒内活跃者；`sweep_offline` 10min 清理 |
| F6 | 每页 20 条游标分页，最早页提示 | ✅ | `get_history_page` |
| F7 | 热窗口 ≤200，更早从 MySQL 查 | ✅ | `push_hot_message` LTRIM |
| N1 | 并发正确 | ✅ | `scripts/concurrent_test.py` |
| N2 | P95 ≤100ms 不随历史增长 | ✅ | `scripts/perf_test.py` |
| N3 | 落地 ≤3s | ✅ | 0.5s 归档 + 时延脚本 |
| N4 | 清空 Redis 可重建，差异 0 | ✅ | `scripts/rebuild_redis.py` |
| D1 | GitHub 仓库含 README/.gitignore/≥6 提交 | 📌 | 交付时创建仓库并推送 |
| D2 | 建库建表脚本可直接执行 | ✅ | `sql/init.sql` |
| D3 | 架构与数据架构说明 | ✅ | `docs/架构与数据架构说明.md` |
| D4 | Trae 过程证据 | 📌 | 交付时截图存 `docs/evidence/` |

> ✅ 代码/文档已就绪；📌 需在 Trae 与 GitHub 中完成的交付动作（创建仓库、推送、截图）。
